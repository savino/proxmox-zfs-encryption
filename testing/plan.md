# Piano di test — cifratura root (`rpool/ROOT`) su PVE in VM locale (GNOME Boxes / libvirt)

Data: 2026-12-31 (rev. 3 — installazione PVE pulita da ISO, niente migrazione)
Stato: piano pronto, esecuzione non iniziata; attende il **gate A** del runbook.

## Obiettivo

Creare una VM locale in sessione utente (`qemu:///session`, visibile in GNOME
Boxes), **installare Proxmox VE 9.3 da ISO** in modo automatico (answer file),
preparare il guest (2 CT + 1 VM piccola, chiave USB emulata) e lì eseguire il
ciclo completo di cifratura root:

- `prepare-root-encryption.sh` (validazione, prepare reale con `--yes`,
  `--restore` di prova, `--undo-encryption`, `--restore` finale);
- conversione all'avvio fatta dall'initramfs (`pve-encrypt-apply`, hook +
  script applicato da `/root/pve-encrypt/apply-root-encryption-initramfs.sh`);
- unlock automatico al boot successivo con la chiave su pendrive emulata;
- test negativo (chiave mancante → prompt di fallback).

Nessun sistema esterno: tutto accade sulla workstation, in locale. Tutto il
ciclo è eseguito dall'agente; i gate del runbook sono brevi approvazioni
dell'utente. Dettaglio operativo e criteri di accettazione: `testing/runbook.md`.

Perché reinstallare invece di migrare una VM PVE esistente: ripetibilità
(ISO fissata + answer file + hook versionati), stato pulito senza residui di
test precedenti, e si collauda il default dell'installer (systemd-boot su
UEFI+ZFS, cmdline generata) che è il caso reale da validare.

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
| Answer file (template) | `testing/answer.toml.example` (quello reso con la password va in `/tmp/opencode/`, mai nel repo) |
| Hook first-boot (embeddato nell'ISO) | `testing/first-boot.sh` |
| Driver console seriale | `testing/tools/vm-console.py` |
| ISO e dischi della VM | `$EXT/pve-iso/` e `$EXT/` (disco esterno, fuori dal repo) |
| Evidenze del test | `testing/artifacts/<run>/` (locale, non versionato) |
| Regole home-lab | `~/src/home-lab/AGENTS.md` |

Vincoli home-lab applicati: runbook prima di ogni scrittura, conferma esplicita
dell'utente a ogni gate, snapshot prima degli interventi invasivi, nessun
segreto o dato host-specifico nel repo, voce finale in `~/src/home-lab/WORKLOG.md`.

## Stato verificato (in sola lettura)

### Workstation (CachyOS)

- gnome-boxes 50.2-1.1, libvirt 12.10.0, QEMU 11.2.0, qemu-img 11.2
  (`/usr/bin/qemu-img`; in `PATH` c'è anche un qemu-img dell'SDK Android: usare
  il percorso assoluto), edk2-ovmf 202611, swtpm 0.10.2.
- `/dev/kvm` rw; AMD SVM con `nested=1`; 16 CPU; 23 GiB RAM (~11 liberi).
- `/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72` = btrfs rw (LUKS),
  116 GB liberi; `Boxes/` esiste, di xavier, vuota.
- `virsh -c qemu:///session` funziona; nessun dominio di sessione; nessuna rete
  di sessione definita.
- OVMF: `domcapabilities` danno `firmware=efi`, `secureBoot=no`; loader
  `/usr/share/edk2/x64/OVMF_CODE.4m.fd`, template NVRAM `OVMF_VARS.4m.fd`.
- Presenti: `socat`, `qemu-nbd`, `zstd`, `pv`, `mkisofs`/`xorriso`, `7z` 26.06,
  `mtools` 4.0.50 (`@@offset`), `sfdisk`, `python3` stdlib, `/usr/lib/virtiofsd`,
  `paru`/`yay` (AUR), `perl` 5.44, `xorriso` (richiesto dall'assistant).
- Assenti: `expect`, `pexpect`, `tmux`, `screen`, libguestfs, `nbdkit`,
  `sshpass`, `passt`; `sudo` chiede password; `/dev/nbd0` non esiste.
- `proxmox-auto-install-assistant` **non installato**, ma verificato: il
  binario 9.0.6 estratto dal .deb ufficiale PVE trixie
  (`/tmp/opencode/ais/extracted/usr/bin/proxmox-auto-install-assistant`) gira
  su CachyOS (`--help`, `--version`, `validate-answer` con esito positivo
  sull'answer template di questo repo). Alternativa: pacchetto AUR
  `proxmox-auto-install-assistant` 9.2.8-1 (build da sorgenti).
- MCP: nessun MCP maturo per libvirt/QEMU (progetti 0–4 stelle, senza release);
  nessuna dipendenza MCP.

### Fatti PVE 9.3 verificati sulle fonti

- ISO corrente: `proxmox-ve_9.3-1.iso` (1,8 GB, 25-11-2026), SHA256
  `cc4fc97b9ac3a5712ad5b665195753571923a18e11f5c2ebb113fdc29a50bd36` (da
  `download.proxmox.com/iso/SHA256SUMS`). Da scaricare in Fase 1.
- Installazione automatica (da PVE 8.2-1): answer file TOML; sezioni `[global]`
  (`keyboard`, `country`, `fqdn`, `mailto`, `timezone`, `root-password` **o**
  `root-password-hashed`, `root-ssh-keys`, `subscription-key`),
  `[network] source = "from-dhcp"`, `[disk-setup] filesystem = "zfs"`,
  `zfs.raid = "raid0"`, `disk-list = ["sda"]`, `[first-boot] source =
  "from-iso"` (`ordering` opzionale: `before-network`/`network-online`/`fully-up`).
  Nessuna chiave per cmdline kernel o bootloader.
- Preparazione ISO: `proxmox-auto-install-assistant prepare-iso <iso>
  --fetch-from iso|partition|http --answer-file <toml> --on-first-boot <file.sh>
  --output <out.iso>`; l'ISO preparata aggiunge la voce di boot "Automated
  Installation", auto-selezionata dopo 10 s. `--fetch-from partition` cerca una
  partizione con etichetta `proxmox-ais`/`PROXMOX-AIS`.
- Default post-install su UEFI + ZFS (disco singolo): **systemd-boot** con
  `proxmox-boot-tool` (non GRUB), ESP 512 MB, partizione ZFS + 1 MB BIOS boot;
  l'installer scrive `/etc/kernel/cmdline` =
  `root=ZFS=rpool/ROOT/pve-1 boot=zfs $target_cmdline` dove `target_cmdline`
  deriva dalla cmdline dell'installer (senza `quiet`/`console=tty0` di default)
  → **niente console seriale di default**; variante GRUB: cmdline in
  `/etc/default/grub.d/zfs.cfg`.
- Menu dell'ISO: "Terminal UI, Serial Console" (imposta la prima seriale per
  I/O) per il percorso manuale di riserva.
- `sshd` di PVE consente login root con password; `qemu-guest-agent` **non** è
  installato di default; i repo apt di default hanno `pve-enterprise` attivo
  (senza subscription `apt update` fallisce → per `apt` serve abilitare
  `pve-no-subscription`).
- La `[first-boot]` hook installa `proxmox-first-boot` e lancia lo script
  fornito con `--on-first-boot` al primo avvio del sistema installato.

## Architettura target

- Dominio libvirt di sessione `pve-test`, definito con
  `virsh -c qemu:///session define` (dominio "foreign" per Boxes: Boxes lo
  elenca e non ne riscrive l'XML).
- Disco: `pve-test.qcow2` **nuovo** (32 GiB qcow2 sparso) su virtio-scsi con
  `<serial>drive-scsi0</serial>`.
- CD-ROM: `proxmox-ve_9.3-1-auto.iso` (ISO preparata con answer file + hook),
  staccata dopo l'installazione.
- Chiavetta emulata: `pve-key.qcow2` 64 MiB, `bus='usb'` su controller
  `qemu-xhci`; dentro MBR + partizione ext4 (supporta `chmod 600`, UUID/PARTUUID).
- Firmware: q35 + OVMF pflash senza Secure Boot; NVRAM persistente in
  `Boxes/pve-test_VARS.fd` (contiene le voci di boot create dall'installer).
- Console: `<serial type='unix'>` su `/run/user/1000/pve-test.sock` +
  `<log file='.../Boxes/console-pve-test.log' append='on'/>`; abilitata
  dall'hook `first-boot.sh` che aggiunge `console=tty0 console=ttyS0,115200n8`
  a `/etc/kernel/cmdline` e fa `proxmox-boot-tool refresh` (poi reboot).
- Grafica SPICE + `spicevmc` + tablet, video qxl (per la UI Boxes); in più
  `virsh qemu-monitor-command --hmp 'screendump'` come via di emergenza.
- Rete: `<interface type='user'>` (SLIRP): la VM esce in internet (DHCP
  10.0.2.15, gw 10.0.2.2), l'host non raggiunge il guest (nessun port-forward:
  non serve, si usa seriale + guest agent).
- Canale guest agent: virtio-serial `org.qemu.guest_agent.0` (il pacchetto nel
  guest si installa in Fase 3).
- CT/VM di prova creati in modo deterministico con `pveam`+`pct create` e
  `qm create` (niente helper script interattivi).
- Snapshot: interni libvirt su qcow2, sempre a VM ferma, con
  `virsh snapshot-create-as` (la UI Boxes crea solo nomi timestamp e consente il
  revert solo dello snapshot *current*; li elenca comunque).

## Catena di snapshot

`install-clean` (dopo install + hook, ISO staccata, prima prep guest) →
`baseline-root-20261231` (dopo prep guest: CT/VM, ISO script, chiave, fstab) →
`pre-convert` → `pre-undo`

## Fasi e gate

| Fase | Contenuto | Gate |
|---|---|---|
| 0 | Piano + runbook + tool (answer template, hook, vm-console) | — |
| 1 | **Preparazione ISO**: download `proxmox-ve_9.3-1.iso` + checksum, render answer file, `validate-answer`, `prepare-iso` con hook → `pve-iso/proxmox-ve_9.3-1-auto.iso` | **A** |
| 2 | **VM + installazione automatica**: `qemu-img create` dischi qcow2, `virsh define` + validate, `virsh start` (boot da CD), attesa install (+ hook first-boot) fino a `login:` sulla seriale, verifiche PVE pulita, `shutdown`, eject ISO, snapshot `install-clean` | **B** |
| 3 | **Preparazione guest**: repo apt `pve-no-subscription`, `qemu-guest-agent`, ISO script → `/root/encryption-v2`, `MODULES=most`, 2 CT (`pveam`+`pct create`) + 1 VM piccola (`qm create`), chiave USB (MBR+ext4, passfile, fstab, reboot di prova), snapshot `baseline-root-20261231` | **C** (modifiche guest), **D** (snapshot/revert) |
| 4 | **Ciclo cifratura**: validazione interattiva (risposta "no") → `--yes` → verifica artefatti → `--restore` di prova → ri-armo → snapshot `pre-convert` → reboot conversione con Enter automatico su `APPLY COMPLETED` → verifiche → secondo boot (unlock) → test negativo chiave mancante → snapshot `pre-undo` → `--undo-encryption` → `--restore` finale → reboot normale | **E1** prepare, **E2** reboot conversione, **E3** undo, **E4** restore finale |
| 5 | Evidenze in `testing/artifacts/`, runbook aggiornato, voce `WORKLOG.md` | — |

## Toolchain di automazione (verificata 2026-12-31)

1. **Controllo VM** — `virsh -c qemu:///session`: `snapshot-create-as`,
   `snapshot-revert`, `start`/`shutdown`, `change-media` (ISO),
   `qemu-monitor-command --hmp` (`sendkey`, `screendump`, `change`,
   `hostfwd_add`), `qemu-agent-command` (`--timeout`, `--async`), `guestinfo`.
2. **Console seriale** — socket unix + `<log>` del chardev (schema libvirt
   12.10: `log` è nel chardev `qemucdev`); driver Python stdlib
   `testing/tools/vm-console.py` (offset persistente, `--wait REGEX`, `--send`).
3. **Comandi e file nel guest** — qemu-guest-agent su canale virtio-serial
   `org.qemu.guest_agent.0` → `guest-exec`/`guest-exec-status` (stdout/stderr
   fino a **16 MiB**, flag `out-truncated`), `guest-file-open/read/write`,
   `guest-ssh-add-authorized-keys`, `guest-network-get-interfaces`. Installato
   in Fase 3 (non c'è di default); fino ad allora si usa la seriale.
4. **Trasferimento file host→guest** — ISO `pve-scripts.iso` (mkisofs) e
   `virsh change-media`; virtiofs disponibile come alternativa in sessione
   (`memoryBacking memfd + shared`, `accessmode='passthrough'`,
   `/usr/lib/virtiofsd`).
5. **Rete** — SLIRP + DHCP. Niente port-forward (per SSH servirebbe passt o
   `qemu:commandline` hmp `hostfwd_add`, non necessari).
6. **Disco offline** — `7z x disk.qcow2` legge qcow2 → GPT → FAT32 ed estrae
   `/EFI/...` senza root; scrittura offline con `/usr/bin/qemu-img convert -O raw`
   + `mcopy -i disk.raw@@<offset>` + riconversione a qcow2. `qemu-nbd /dev/nbd0`
   richiede root; libguestfs non installato.

## Rischi e punti aperti

- **Versione assistant vs ISO**: assistant 9.0.6 (deb trixie) contro ISO 9.3-1;
  se `prepare-iso` rifiuta/modifica male l'ISO → AUR 9.2.8 o `--fetch-from
  partition` (seconda partizione `proxmox-ais` con `answer.toml`).
- **Loop di reinstallazione da CD**: se OVMF dopo l'installazione riparte dal
  CD (answer file auto-selezionato), l'installer reinstalla. Sorvegliare la
  seriale; se dopo il primo reboot non compare `login:`, fermare la VM,
  `virsh change-media pve-test sdc --eject --config` e riavviare.
- **Hook first-boot**: se fallisce non si vede nulla sulla seriale (cmdline non
  ancora patchata). Rimedio: `virsh qemu-monitor-command --hmp 'screendump ...'`
  per una foto VGA, ispezione offline ESP con 7z, oppure installazione manuale
  dalla voce "Terminal UI, Serial Console".
- **Parametri installer**: `disk-list = ["sda"]` presuppone il singolo disco
  virtio-scsi; verificare che il disco vuoto sia l'unico `sda` al momento
  dell'installazione (CD = `sr0`, chiavetta USB = `sdX` attaccata dopo).
  La chiave USB va attaccata **dopo** l'installazione (in Fase 2 non è nel
  dominio; si aggiunge in Fase 3) per non confondere `disk-list`.
- **Spazio su 32 GiB**: PVE su ZFS crea anche uno zvol di swap; due CT + una VM
  piccola e i backup del ciclo di cifratura devono starci. Monitorare
  `zpool list`, `zfs list -o space`; in alternativa disco da 40–48 GiB (qcow2
  sparso, costo reale solo quello usato).
- **Repo apt**: di default è attivo `pve-enterprise`; senza subscription va
  disabilitato e abilitato `pve-no-subscription` per installare il guest agent.
- **systemd-boot invece di GRUB**: è il default UEFI+ZFS e il percorso
  `proxmox-boot-tool-systemd-boot` degli script va verificato qui (il test
  precedente era su GRUB).
- **SLIRP**: il guest è 10.0.2.15; l'host non ci arriva. Serial + guest agent
  coprono tutto; niente SSH.
- Snapshot interni con tre dischi qcow2 (dati, chiave, ISO? no ISO è su file
  raw): crescita file, monitorare `df -h $EXT` e `qemu-img check`.
- Serial dopo l'hook: il log resta vuoto fino al reboot con `console=ttyS0`;
  during install l'output è su VGA (SPICE).

## Decisioni registrate

- **D1 — Installazione pulita da ISO (nessuna migrazione).** Si va di
  auto-install con answer file e ISO preparata; nessun sistema esterno, nessun
  export di dischi esistenti.
- **D2 — ISO fissata 9.3-1** con verifica SHA256; answer file da template
  versionato, reso a runtime fuori dal repo.
- **D3 — Primo avvio:** hook `first-boot.sh` per `console=ttyS0` + reboot;
  guest agent installato dopo, in Fase 3.
- **D4 — Dominio creato con `virsh define`**, non con l'assistente Boxes
  (dominio "foreign", Boxes lo mostra ma non lo modifica).
- **D5 — Chiave USB in qcow2** (entra negli snapshot interni), MBR+ext4,
  attaccata in Fase 3 (dopo l'installazione).
- **D6 — Seriale su socket unix + log file**, non `virsh console`, per
  automazione deterministica e cattura completa.
- **D7 — CT/VM di prova con `pveam`/`pct create`/`qm create`** deterministici
  (niente helper script interattivi; eventuale uso separato solo se richiesto).
- **D8 — Nessuna dipendenza MCP**: script locali + `virsh` + guest agent.
- **D9 — Evidenze in `testing/artifacts/`, non versionate** (dati
  host-specifici); nel repo solo piano, runbook, template e tool.
