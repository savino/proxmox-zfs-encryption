#!/usr/bin/env python3
"""Serial console driver for a libvirt domain with a unix <serial> chardev.

The domain is expected to define a serial port like:

    <serial type='unix'>
      <source mode='bind' path='/run/user/1000/pve-test.sock'/>
      <log file='/path/to/console-pve-test.log' append='on'/>
    </serial>

Reads come from the QEMU chardev log file: it records everything, survives
disconnects and works while no client is attached.  Writes go to the unix
socket (QEMU accepts a new client after the previous one closes; send, close).

A byte offset is kept in a state file (default: <log>.offset) so consecutive
calls only look at new output.  --from-start ignores the offset; --reset
deletes it.

Examples:
  vm-console.py --log L --wait 'login:' --timeout 300
  vm-console.py --log L --socket S --send 'root\\n' --wait 'Password:'
  vm-console.py --log L --send '\\n'
  vm-console.py --log L --tail 4000

Exit codes: 0 = wait matched (or nothing to wait for), 1 = timeout,
2 = usage / missing file / socket error.
"""

import argparse
import os
import re
import socket
import sys
import time

DEFAULT_TIMEOUT = 120


def decode_escapes(text: str) -> bytes:
    """Turn \\n \\r \\t \\e \\\\ \\xNN into bytes (ASCII oriented)."""
    out = bytearray()
    i = 0
    simple = {"n": 10, "r": 13, "t": 9, "e": 27, "\\": 92, "0": 0}
    while i < len(text):
        ch = text[i]
        if ch != "\\":
            out.extend(ch.encode())
            i += 1
            continue
        if i + 1 >= len(text):
            out.extend(b"\\")
            break
        nxt = text[i + 1]
        if nxt in simple:
            out.append(simple[nxt])
            i += 2
        elif nxt == "x" and i + 3 < len(text) + 1:
            try:
                out.append(int(text[i + 2 : i + 4], 16))
                i += 4
            except ValueError:
                out.extend(b"\\x")
                i += 2
        else:
            out.extend(ch.encode())
            i += 1
    return bytes(out)


def load_offset(state_path: str, log_path: str, from_start: bool, reset: bool) -> int:
    if reset:
        try:
            os.unlink(state_path)
        except FileNotFoundError:
            pass
    if not from_start and os.path.exists(state_path):
        try:
            with open(state_path, "r", encoding="ascii") as fh:
                return int(fh.read().strip() or "0")
        except (OSError, ValueError):
            pass
    if from_start:
        return 0
    try:
        return os.path.getsize(log_path)
    except OSError:
        return 0


def save_offset(state_path: str, offset: int) -> None:
    try:
        with open(state_path, "w", encoding="ascii") as fh:
            fh.write(f"{offset}\n")
    except OSError as exc:  # pragma: no cover
        print(f"warning: cannot write state file {state_path}: {exc}", file=sys.stderr)


def read_new(log_path: str, offset: int):
    try:
        with open(log_path, "rb") as fh:
            fh.seek(offset)
            data = fh.read()
            return fh.tell(), data
    except FileNotFoundError:
        return offset, b""
    except OSError as exc:
        print(f"error: cannot read log {log_path}: {exc}", file=sys.stderr)
        sys.exit(2)


def send_to_socket(sock_path: str, payload: bytes) -> None:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(10)
            s.connect(sock_path)
            s.sendall(payload)
            time.sleep(0.05)
    except OSError as exc:
        print(f"error: cannot write to serial socket {sock_path}: {exc}", file=sys.stderr)
        sys.exit(2)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Serial console driver for a libvirt unix-serial domain",
    )
    ap.add_argument("--log", required=True, help="chardev log file written by QEMU")
    ap.add_argument("--socket", help="unix socket of the <serial> chardev (needed for --send)")
    ap.add_argument("--state", help="offset state file (default: <log>.offset)")
    ap.add_argument("--send", action="append", default=[], metavar="TEXT",
                    help=r"text to write to the socket; escapes \n \r \t \e \xNN; repeatable")
    ap.add_argument("--wait", metavar="REGEX", help="wait until REGEX matches new output")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                    help=f"seconds to wait for --wait (default {DEFAULT_TIMEOUT})")
    ap.add_argument("--from-start", action="store_true",
                    help="read from the beginning of the log, ignoring the state file")
    ap.add_argument("--reset", action="store_true",
                    help="delete the state file and start at the current end of the log")
    ap.add_argument("--tail", type=int, metavar="CHARS",
                    help="print the last CHARS characters of the log and exit")
    args = ap.parse_args()

    state_path = args.state or (args.log + ".offset")

    if args.tail is not None:
        try:
            size = os.path.getsize(args.log)
            with open(args.log, "rb") as fh:
                fh.seek(max(0, size - args.tail))
                sys.stdout.write(fh.read().decode("utf-8", errors="replace"))
        except OSError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        return 0

    offset = load_offset(state_path, args.log, args.from_start, args.reset)

    if args.send:
        if not args.socket:
            print("error: --send requires --socket", file=sys.stderr)
            return 2
        for text in args.send:
            payload = decode_escapes(text)
            send_to_socket(args.socket, payload)
            time.sleep(0.2)

    if not args.wait:
        return 0

    try:
        pattern = re.compile(args.wait)
    except re.error as exc:
        print(f"error: invalid regex {args.wait!r}: {exc}", file=sys.stderr)
        return 2

    deadline = time.monotonic() + args.timeout
    chunk = b""
    new_offset = offset
    while True:
        new_offset, data = read_new(args.log, offset)
        if data:
            chunk += data
            offset = new_offset
        text = chunk.decode("utf-8", errors="replace")
        match = pattern.search(text)
        if match:
            sys.stdout.write(text)
            sys.stdout.flush()
            save_offset(state_path, new_offset)
            return 0
        if time.monotonic() >= deadline:
            if text:
                sys.stdout.write(text)
                sys.stdout.flush()
            save_offset(state_path, new_offset)
            print(
                f"\n[vm-console] timeout after {args.timeout:g}s waiting for {args.wait!r}",
                file=sys.stderr,
            )
            return 1
        time.sleep(0.3)


if __name__ == "__main__":
    sys.exit(main())
