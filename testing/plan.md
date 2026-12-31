# Piano di test — cifratura root (`rpool/ROOT`) su PVE in VM locale (GNOME Boxes / libvirt)

Data: 2026-12-31 (rev. 2 — repo spostato in `proxmox-zfs-encryption`)
Stato: piano pronto, esecuzione non iniziata; attende il **gate A** del runbook.

## Obiettivo

Portare il Proxmox VE di test su una VM locale gestita con GNOME Boxes in
sessione utente (`qemu:///session`) e lì eseguire il ciclo completo di
cifratura root. La VM viene trasferita una sola volta nella **Fase 1 —
migrazione** (export in sola lettura del disco dal Proxmox reale); dal termine
della Fase 1 il Proxmox reale non è più coinvolto e il test è interamente
locale.

- `prepare-root-encryption.sh` (validazione, prepare reale con `--yes`,
  `--restore` di prova, `--undo-encryption`, `--restore` finale);
- conversione all'avvio fatta dall'initramfs (`pve-encrypt-apply`, hook +
  script applicato da `/root/pve-encrypt/apply-root-encryption-initramfs.sh`);
- unlock automatico al boot successivo con la chiave su pendrive emulata;
- test negativo (chiave mancante → prompt di fallback).

Tutto il ciclo è eseguito dall'agente (nessun comando digitato a mano); i gate
del runbook sono brevi approvazioni dell'utente. Dettaglio operativo e criteri
di accettazione: `testing/runbook.md`.

## Perimetro

Dentro:

- `prepare-root-encryption.sh`
- `apply-root-encryption-initramfs.sh` (applicato dall'initramfs tramite
  `pve-encrypt-apply`; modalità `--recover-root` opzionale a fine giro)

Fuori (non toccati in questo giro):

- `encrypt-lxc-dataset.sh`, `encrypt-rpool-data-parent.sh`,
  `install-encryption-services.sh`, `zfs-load-*-keys.*`, `lxc-zfs-diagnose.sh`,
  `proxmox-migration-system-report.sh`
- dropbear (intento e vincoli in `docs/dropbear-unlock.md`)

## Dove stanno le cose

| Cosa | Percorso |
|---|---|
| Script | radice di questo repo (`~/src/proxmox-zfs-encryption`) |
| Piano (questo file) | `testing/plan.md` |
| Runbook operativo | `testing/runbook.md` |
| Driver console seriale | `testing/tools/vm-console.py` |
| Evidenze del test | `testing/artifacts/<run>/` (locale, non versionato) |
| Regole home-lab | `~/src/home-lab/AGENTS.md` |

Vincoli home-lab applicati: runbook prima di ogni scrittura su sistemi vivi,
conferma esplicita dell'utente a ogni gate, snapshot prima degli interventi
invasivi, nessun segreto o dato host-specifico nel repo, voce finale in
`~/src/home-lab/WORKLOG.md`.

## Stato verificato (in sola lettura)

### Workstation (CachyOS)

- gnome-boxes 50.2-1.1, libvirt 12.10.0, QEMU 11.2.0, qemu-img 11.2
  (`/usr/bin/qemu-img`; in `PATH` c'è anche un qemu-img dell'SDK Android: usare
  il percorso assoluto), edk2-ovmf 202611, swtpm 0.10.2.
- `/dev/kvm` rw; AMD SVM con `nested=1`; 16 CPU; 23 GiB RAM (~11 liberi).
- `/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72` = btrfs rw (LUKS),
  116 GB liberi; `Boxes/` esiste, di xavier.
- `virsh -c qemu:///session` funziona; nessun dominio di sessione; nessuna rete
  di sessione definita; nessun pool ZFS sull'host.
- OVMF: `domcapabilities` danno `firmware=efi`, `secureBoot=no`; loader
  `/usr/share/edk2/x64/OVMF_CODE.4m.fd` (descriptor
  `60-edk2-ovmf-x86_64-4m.json`); per la NVRAM serve il template
  `OVMF_VARS.4m.fd`.
- Presenti: `socat`, `qemu-nbd`, `zstd`, `pv`, `mkisofs`/`genisoimage`/`xorriso`,
  `7z` 26.06, `mtools` 4.0.50 (sintassi `immagine@@offset`), `sfdisk`,
  `python3` stdlib, `/usr/lib/virtiofsd`.
- Assenti: `expect`, `pexpect`, `tmux`, `screen`, libguestfs
  (`guestfish`/`virt-customize`), `nbdkit`, `sshpass`, `passt`; `sudo` chiede
  password; `/dev/nbd0` non esiste.
- MCP: nessun MCP maturo per libvirt/QEMU (progetti 0–4 stelle, senza release);
  nessuna dipendenza MCP. Il vecchio namespace `vibeconsole` (API PVE) non è
  disponibile in questa sessione e comunque non copre domini libvirt.

### Fase 1 — sorgente della migrazione (Proxmox reale, solo per l'export)

Unico punto di questi documenti che cita il Proxmox reale: serve solo alla
Fase 1, poi non viene più usato né modificato.

- accesso root SSH con `~/.ssh/pve-agent` (chiave privata, non stampare mai).
- VM di test ferma; disco su block device
  `/dev/zvol/rpool/data-enc/vm-119-disk-1`, 32 GiB (`blockdev --getsize64` =
  34359738368); `snapdev=hidden` (nessun device node per gli snapshot);
  `zstream` presente ma **senza** sottocomando `raw`; `zstd` 1.5.7 e `pv`
  presenti.
- L'export legge il block device live in sola lettura; il Proxmox reale non
  viene modificato (vedi Decisioni, D1).
- Contenuto del disco: PVE 9.1.7, `rpool/ROOT/pve-1` + `rpool/data` non
  cifrati, 3 CT (100/101/102), `/etc/fstab` corretta, cmdline
  `console=tty0 console=ttyS0,115200n8`, `proxmox-boot-tool` grub su ESP.

## Architettura target

- Dominio libvirt di sessione `pve-test`, definito con
  `virsh -c qemu:///session define` (dominio "foreign" per Boxes: Boxes lo
  elenca nella collection e non ne riscrive l'XML; per i domini creati da Boxes
  servirebbe il tag `<edited>` nei metadata).
- Disco: `pve-test.qcow2` (prodotto dalla Fase 1 — migrazione) su virtio-scsi
  con `<serial>drive-scsi0</serial>`.
- Chiavetta emulata: `pve-key.qcow2` 64 MiB, `bus='usb'` su controller
  `qemu-xhci`; dentro MBR + una partizione ext4 (supporta `chmod 600`,
  UUID/PARTUUID). Il caso exfat del sistema reale si prova dopo.
- Console: `<serial type='unix'>` su `/run/user/1000/pve-test.sock` +
  `<log file='.../Boxes/console-pve-test.log' append='on'/>`; nel guest ttyS0 è
  già console (`console=tty0 console=ttyS0,115200n8`). Driver:
  `testing/tools/vm-console.py`.
- Firmware: q35 + OVMF pflash senza Secure Boot; NVRAM
  `Boxes/pve-test_VARS.fd` da template `OVMF_VARS.4m.fd`.
- Grafica SPICE + `spicevmc` + tablet, video qxl (per la UI Boxes).
- Rete: `<interface type='user'>` (SLIRP) virtio + DHCP nel guest per apt.
  Niente `passt` (assente e non necessario senza SSH).
- Canale guest agent: virtio-serial `org.qemu.guest_agent.0` (serve per
  `virsh qemu-agent-command`).
- CD-ROM scsi (`sdc`) per l'ISO con gli script (`virsh change-media`).
- Snapshot: interni libvirt su qcow2, sempre a VM ferma, con
  `virsh snapshot-create-as` (la UI Boxes crea solo nomi timestamp e consente il
  revert solo dello snapshot *current*; li elenca comunque).

## Catena di snapshot

`import-clean` → `baseline-root-20261231` → `pre-convert` → `pre-undo`

## Fasi e gate

| Fase | Contenuto | Gate |
|---|---|---|
| 0 | Piano + runbook + tool (questo commit) | — |
| 1 | **Migrazione (una tantum)**: export read-only del disco dal Proxmox reale → qcow2 in `Boxes/`, creazione `pve-key.qcow2`, verifica offline ESP (`BOOTX64.EFI`). Dopo questa fase il Proxmox reale non è più coinvolto | **A** |
| 2 | XML dominio `pve-test`, `define`, snapshot `import-clean`, primo boot UEFI, login seriale, verifica Boxes non tocca l'XML | **B** |
| 3 | Guest: rete DHCP, guest agent, ISO script → `/root/encryption-v2`, `MODULES=most`, chiave USB (MBR+ext4, passfile, fstab, reboot di prova), snapshot `baseline-root-20261231` | **C** (modifiche guest), **D** (snapshot/revert) |
| 4 | Ciclo cifratura: validazione interattiva (risposta "no") → `--yes` → verifica artefatti → `--restore` di prova → ri-armo → snapshot `pre-convert` → reboot conversione con Enter automatico su `APPLY COMPLETED` → verifiche → secondo boot (unlock) → test negativo chiave mancante → snapshot `pre-undo` → `--undo-encryption` → `--restore` finale → reboot normale | **E1** prepare, **E2** reboot conversione, **E3** undo, **E4** restore finale |
| 5 | Evidenze in `testing/artifacts/`, runbook aggiornato, voce `WORKLOG.md` | — |

## Toolchain di automazione (verificata 2026-12-31)

1. **Controllo VM** — `virsh -c qemu:///session`: `snapshot-create-as`,
   `snapshot-revert`, `start`/`shutdown`, `change-media` (ISO),
   `qemu-monitor-command --hmp` (`sendkey`, `screendump`, `change`,
   `hostfwd_add`), `qemu-agent-command` (`--timeout`, `--async`), `guestinfo`.
2. **Console seriale** — socket unix + `<log>` del chardev (schema libvirt
   12.10: `log` è nel chardev `qemucdev`); driver Python stdlib
   `testing/tools/vm-console.py` (offset persistente, `--wait REGEX`, `--send`).
   `virsh console --force` solo per uso umano.
3. **Comandi e file nel guest** — qemu-guest-agent su canale virtio-serial
   `org.qemu.guest_agent.0` → `guest-exec`/`guest-exec-status` (stdout/stderr
   fino a **16 MiB**, flag `out-truncated`), `guest-file-open/read/write`,
   `guest-ssh-add-authorized-keys`, `guest-network-get-interfaces`. Il guest
   agent non è garantito preinstallato nel PVE 9.1.7: verifica al primo boot,
   fallback `apt install qemu-guest-agent` via NAT o `.deb` su ISO.
4. **Trasferimento file host→guest** — ISO `pve-scripts.iso` (mkisofs) e
   `virsh change-media`; virtiofs disponibile come alternativa in sessione
   (`memoryBacking memfd + shared`, `accessmode='passthrough'`,
   `/usr/lib/virtiofsd`) se servirà iterare molto.
5. **Rete** — SLIRP + DHCP basta per apt. Port-forward SSH nativo solo con
   `<backend type='passt'/>` + `<portForward>` (libvirt ≥ 9.0; `passt` non
   installato) oppure HMP `hostfwd_add`; non necessario col guest agent.
6. **Disco offline** — `7z x disk.qcow2` legge qcow2 → GPT → FAT32 ed estrae
   `/EFI/...` senza root; scrittura offline con
   `/usr/bin/qemu-img convert -O raw` + `mcopy -i disk.raw@@<offset>` +
   riconversione a qcow2. `qemu-nbd /dev/nbd0` richiede root; libguestfs non è
   installato e non legge ZFS in modo affidabile.

## Rischi e punti aperti

- `qemu-guest-agent` nel guest: non garantito (PVE lo chiede a parte,
  `pve-manager` non lo dipende). Verificare al primo boot; fallback pronti.
- Boot del disco importato: la ESP deve avere `/EFI/BOOT/BOOTX64.EFI` (NVRAM
  vergine → OVMF usa solo il fallback). Verificare con 7z prima del primo boot;
  se manca, copiare `grubx64.efi` in `/EFI/BOOT/BOOTX64.EFI` offline.
- Il path `by-id` del vdev può cambiare (il disco era già `scsi0` su
  virtio-scsi): controllare `zpool status -P`, `zdb -l`, `journalctl -b | grep -i zfs`.
  In caso di problemi, ISO di rescue.
- Boxes mette in pausa le VM all'uscita (`suspend_at_exit`): spegnere il guest
  prima di chiudere Boxes e prima degli snapshot offline.
- Snapshot interni con due dischi qcow2: controllare `snapshot-list`, crescita
  dei file (`df -h` su `Boxes/`), `qemu-img check` dopo ogni ciclo.
- USB in initramfs: comparsa del device entro `MAX_WAIT=30s`, moduli
  `usb-storage`/`uas`/`sd_mod`/`scsi_mod`.
- Spazio: export temporaneo ~25–30 GB su 116 liberi.
- exfat vs ext4: sul sistema reale la chiavetta è exfat (`chmod 600` non
  significativo); qui si parte da ext4, il caso exfat va provato a parte.

## Decisioni registrate

- **D1 — Export dal block device live, non `zfs send` (solo Fase 1).**
  `zfs send` produce uno stream ZFS (non i byte del disco) e su PVE 9.3.1
  `zstream` non ha `raw`: l'export è `dd if=/dev/zvol/... bs=4M | zstd -T0 -3`
  in sola lettura, con la VM di test ferma. Si esporta lo stato live del disco;
  il Proxmox reale non viene modificato in alcun modo e dopo la Fase 1 non è
  più coinvolto.
- **D2 — Dominio creato con `virsh define`**, non con l'assistente Boxes
  (dominio "foreign", Boxes lo mostra ma non lo modifica).
- **D3 — Chiave USB in qcow2** (così entra negli snapshot interni), MBR+ext4.
- **D4 — Seriale su socket unix + log file**, non `virsh console`, per
  automazione deterministica e cattura completa.
- **D5 — Nessuna dipendenza MCP**: script locali + `virsh` + guest agent.
- **D6 — Evidenze in `testing/artifacts/`, non versionate** (contengono dati
  host-specifici); nel repo solo piano, runbook e tool.
