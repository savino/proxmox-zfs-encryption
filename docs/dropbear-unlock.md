# Root encryption: remote unlock over SSH (dropbear) — design note

**Status:** not implemented. The partial implementation was removed from
`tools/pve/encryption/prepare-root-encryption.sh` on 2026-11-30 and is
documented here instead. Nothing in the tool currently depends on
`dropbear-initramfs`.

**Applies to:** `tools/pve/encryption/prepare-root-encryption.sh`,
`tools/pve/encryption/apply-root-encryption-initramfs.sh`,
`tools/pve/encryption/README.md`.

## Why this exists

`rpool/ROOT` encryption as shipped requires the passphrase file to be reachable
from the initramfs, which in practice means a USB key mounted at `/mnt/...` at
boot. That is fine for a workstation-style node but wrong for:

- remote or colocated hosts where nobody can insert a physical key;
- hosts where the USB stays plugged in permanently (the key is then just a
  world-readable file on an unencrypted device, offering very little);
- any scenario where the key is stored off-box and the operator is expected to
  supply it interactively at boot.

`dropbear-initramfs` provides an SSH daemon inside the initramfs, and the ZFS
initramfs ships `zfsunlock` (installed as `/usr/bin/zfsunlock`) to type the
passphrase over SSH. Combined with `keylocation=prompt`, this removes the key
file from the boot path entirely.

## Functional intent

1. `prepare-root-encryption.sh` accepts an unlock strategy:
   `--unlock-method usb|dropbear|both` (default `usb`), plus an opt-in
   `--install-dropbear` to install a missing `dropbear-initramfs` package.
2. In `dropbear` mode the passphrase file becomes optional: the dataset is
   created with `keylocation=prompt` and unlocked over SSH with `zfsunlock`.
3. In `both` mode the USB key is attempted first; if it is absent, the operator
   can still unlock over SSH.
4. `authorized_keys` in the initramfs must be restricted to the forced command
   `command="/usr/bin/zfsunlock"` with `no-port-forwarding`,
   `no-agent-forwarding`, `no-X11-forwarding`. Keys that already carry options
   are left untouched and reported.
5. The ESP state payload keeps recording the unlock method so that the
   recovery menu can present the right instructions.
6. `--restore` must remove every dropbear-related change (config line, keys,
   state) from the plan backups or the created-paths list.

## Constraints discovered while prototyping

These are the reasons the feature is not a small addition. Any future
implementation must respect them.

**The ZFS initramfs load-key helper is sourced in a subshell.**
`/usr/share/initramfs-tools/scripts/zfs` runs every helper in
`/etc/zfs/initramfs-tools-load-key` and `/etc/zfs/initramfs-tools-load-key.d/*`
as `(. "$f") && { ... }` (verified in OpenZFS 2.2.7, 2.3.4 and master). An
`exit 0` inside the helper only leaves the subshell, so it does not abort the
caller or the root mount. Two consequences for any helper written for this
feature:

- success is judged on the dataset's `keystatus` becoming `available`, not on
  the helper's exit code; a helper that returns non-zero is simply skipped;
- a subshell cannot export variables back to the caller, so a helper must
  perform the `zfs load-key` itself rather than return a path or a variable.

**Dropbear is not available while the auto-apply hook runs.**
`pve-encrypt-apply` lives in `scripts/local-top`. Dropbear starts later in the
initramfs sequence (`init-premount`/`local-premount`). Any prompt issued by the
apply hook therefore lands on `/dev/console` only, which is exactly the case
this feature is supposed to eliminate. Consequences:

- the conversion boot must not depend on SSH input;
- a passphrase prompt must never be the only way forward on an unattended boot;
- the passphrase must be requested and validated **before** `rpool/ROOT` is
  destroyed. Destroying first and prompting afterwards is unrecoverable if the
  operator is not at the console.

**`zfsunlock` refreshes what was already mounted.** It is an unlock mechanism
for subsequent boots (root exists and is encrypted), not a conversion driver.
Mixing the two flows in one hook is what makes the prototype fragile.

**FIDO/U2F and non-standard key types.** The prototype hardened
`ssh-rsa|ssh-ed25519|ssh-dss|ecdsa-sha2-nistp*` but silently ignored
`sk-ssh-ed25519@openssh.com` and `sk-ecdsa-sha2-nistp256@openssh.com`, leaving
those keys unrestricted. Hardening must either cover them or refuse to leave
unrestricted keys in a file that boots a remote host.

**Passphrase file semantics.** For `keyformat=passphrase`, libzfs reads only
the **first line** with `getline` and strips one trailing newline
(`get_key_material_stream`). A stricter "one line, no trailing newline" rule
would reject passphrase files that work with `zfs load-key`. Validate for CR
and for truncation, not for the trailing newline.

## Open design questions

1. Where does the passphrase live between the `prepare` run and the boot? In
   `dropbear`-only mode there is no key file at all: the exported key lives in
   the pool, and the passphrase is supplied at every boot. That is more secure
   but means the host cannot boot unattended — acceptable only if stated
   explicitly in the README.
2. Interaction with auto-apply: either the ESP state gains a `manual` value so
   the hook never applies automatically and the operator boots with
   `break=premount`, or auto-apply is restricted to `usb` mode.
3. Recovery: if SSH unlock is unavailable (network or dropbear failure), what
   is the fallback? Console prompt, boot of the unencrypted copy entry, or a
   documented recovery procedure.
4. Timeout policy: does the boot hang forever, or does it fall back to the
   console menu after N seconds?

## Testing approach (independent of this feature)

Dropbear is **not** needed to test the hardening work. The test VM
(`ProxmoxDEV`, id 119) already exposes `serial0: socket`, which gives a
text-only channel with a full transcript — better than driving the VNC console
through OCR:

1. add `console=tty0 console=ttyS0,115200n8` to `/etc/kernel/cmdline` in the
   guest (last `console=` wins, so prompts land on the serial port);
2. optionally mirror the GRUB menu to serial in `/etc/default/grub`;
3. to run `apply` manually, set `state=completed` in the ESP state file so the
   auto-apply hook exits, reboot with `break=premount`, and run the script from
   the initramfs shell over the serial console.

## Acceptance criteria for a future implementation

- [ ] USB mode behaves exactly as today when `--unlock-method` is omitted.
- [ ] `dropbear` without a passphrase file never prompts after destroying
      `rpool/ROOT`; the conversion either uses a passphrase validated earlier or
      is refused up front.
- [ ] No `exit` inside `/etc/zfs/initramfs-tools-load-key`.
- [ ] `--restore` returns the system to a state where `prepare` can run again.
- [ ] Unattended boot failure is recoverable without a physical console.
- [ ] Tested on the VM with a rollback snapshot before each attempt.

## References

- OpenZFS initramfs: `contrib/initramfs/README.md` (load-key drop-ins are
  sourced; `zfsunlock`), `contrib/initramfs/hooks/zfsunlock`,
  `lib/libzfs/libzfs_crypto.c` (`get_key_material_stream`).
- Debian `dropbear-initramfs` package.
- `PVE::Storage::ZFSPoolPlugin` (path/mount semantics for `subvol-*`).
- `proxmox-boot-tool` (ESP layout used by the state file).
