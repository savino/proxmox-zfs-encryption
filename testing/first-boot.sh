#!/bin/sh
# First-boot hook embedded in the Proxmox VE auto-install ISO
# (answer file: [first-boot] source = "from-iso";
#  prepared with proxmox-auto-install-assistant prepare-iso --on-first-boot).
#
# Purpose: the Proxmox installer writes /etc/kernel/cmdline as
#   root=ZFS=rpool/ROOT/pve-1 boot=zfs
# with no console= parameter (verified in pve-installer Proxmox/Install.pm).
# The initramfs-encryption tests need the serial console on ttyS0, so add it
# here once, refresh the ESP entries, leave a marker and reboot.
#
# Runs once as the proxmox-first-boot service on the installed system
# (ordering fully-up, network already configured by the installer).

set -u

LOG=/root/first-boot-hook.log
exec >>"$LOG" 2>&1
echo "=== first-boot hook $(date -Is) ==="

CMDLINE=/etc/kernel/cmdline
if [ -f "$CMDLINE" ]; then
  if ! grep -q 'console=ttyS0,115200n8' "$CMDLINE"; then
    sed -i '1s/$/ console=tty0 console=ttyS0,115200n8/' "$CMDLINE"
    echo "patched $CMDLINE: $(cat "$CMDLINE")"
  fi
fi

if [ -f /etc/default/grub.d/zfs.cfg ] && [ ! -f "$CMDLINE" ]; then
  # GRUB-based install variant: keep it visible on the serial port as well.
  if ! grep -q 'console=ttyS0' /etc/default/grub.d/zfs.cfg; then
    sed -i 's/GRUB_CMDLINE_LINUX="\(.*\)"/GRUB_CMDLINE_LINUX="\1 console=tty0 console=ttyS0,115200n8"/' \
      /etc/default/grub.d/zfs.cfg
    echo "patched /etc/default/grub.d/zfs.cfg"
  fi
fi

if command -v proxmox-boot-tool >/dev/null 2>&1; then
  proxmox-boot-tool refresh || echo "proxmox-boot-tool refresh failed"
elif command -v update-grub >/dev/null 2>&1; then
  update-grub || echo "update-grub failed"
fi

date -Is > /root/first-boot-hook.done
echo "=== rebooting ==="
reboot
