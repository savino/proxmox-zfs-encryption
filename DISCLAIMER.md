# Disclaimer

These scripts were written for **personal use** by their author and are shared
as-is, in the hope they may be useful. **No warranty of any kind is given.**

- The author accepts **no responsibility or liability** for any damage, loss
  or disruption resulting from the use, misuse, inability to use, or reliance
  on these scripts or on the documentation in this repository.
- This includes, without limitation: loss, corruption or unavailability of
  data; loss of access to guests or storage; a host that fails to boot;
  hardware or software damage; service interruption or downtime; loss of
  revenue or profits; and any direct, indirect, incidental, special,
  consequential or punitive damages, even if advised of the possibility of
  such damages.
- These tools perform **privileged and destructive operations**. They can
  create, destroy or re-encrypt ZFS datasets; replace `rpool/ROOT`; change ZFS
  properties and encryption keys; modify `/etc/pve/storage.cfg`, systemd
  units, initramfs hooks, the boot configuration (GRUB / systemd-boot / ESP)
  and container or virtual-machine disks; and stop or start guests. A mistake,
  an interruption, or an environment the scripts do not expect can make a
  host unbootable and can destroy data.
- The scripts make **assumptions about the system** (Proxmox VE version, ZFS
  layout, pool and storage names, boot layout, USB key and key-file paths,
  encryption properties, available free space, etc.). These assumptions were
  chosen for the author's own setup and are stated in the README and in the
  script headers. **You must read the scripts and verify that they fit your
  scenario before running them.** Do not assume they will work unmodified on
  yours.
- Before using any script: keep verified, tested backups (including an
  off-host copy); use an isolated test machine or VM with snapshots; keep
  physical or remote console access; and confirm the rollback procedure for
  your case.
- Nothing in this repository is guaranteed to be correct, complete, secure,
  fit for any purpose, or maintained. Issues and pull requests may not be
  answered.
- If you do not agree with these terms, **do not use these scripts**.

The MIT License in [`LICENSE`](LICENSE) applies to the code in this repository;
its warranty disclaimer and limitation of liability apply in addition to this
notice.
