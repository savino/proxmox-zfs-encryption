# Runbook — test cifratura root PVE in VM libvirt/Boxes (sessione utente)

Riferimento: `testing/plan.md`. Evidenze: `testing/artifacts/`.
L'agente esegue i comandi; l'utente approva solo i **gate** (non digita comandi).

Ogni gate è un blocco `CONFERMA UTENTE` da approvare prima del blocco di comandi
che segue: non eseguire nulla sotto un gate non approvato.

## 0. Variabili e prerequisiti (sola lettura)

```bash
export LIBVIRT_DEFAULT_URI=qemu:///session
REPO=~/src/proxmox-zfs-encryption
EXT=/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72/Boxes
VM=pve-test
SOCK=/run/user/1000/pve-test.sock
LOG=$EXT/console-pve-test.log
ISO=/tmp/opencode/pve-scripts.iso
QEMU_IMG=/usr/bin/qemu-img          # NON usare quello dell'SDK Android in PATH
CONSOLE="python3 $REPO/testing/tools/vm-console.py --socket $SOCK --log $LOG"
```

La Fase 1 è l'unica che usa il Proxmox reale (`PVE_SSH` è definita lì). Dalla
Fase 2 in poi tutto è locale (libvirt/Boxes).

Controlli preliminari (non scrivono nulla):

```bash
virsh version | head -3
virsh list --all                       # nessun dominio atteso
$QEMU_IMG --version                    # 11.2.0
df -h "$EXT" | tail -1                 # >= 60 GB liberi per i temporanei
ls -l /usr/share/edk2/x64/OVMF_CODE.4m.fd /usr/share/edk2/x64/OVMF_VARS.4m.fd
command -v 7z mcopy mkisofs socat sfdisk
```

Regole: nessun segreto (passphrase, chiavi SSH, `.secrets/`) in repo, log o
commit; `pve-test.qcow2` contiene l'intero PVE interno e resta **solo** in `$EXT`.

---

## Fase 1 — Migrazione (una tantum): export del disco e import in `Boxes/`

Unica fase che tocca il Proxmox reale, e solo in lettura. Al termine il Proxmox
reale non è più coinvolto: tutte le fasi successive sono locali.

**CONFERMA UTENTE — gate A**: autorizza (1) lettura del block device del disco
di test sul Proxmox reale (VM ferma, solo `dd` in lettura), (2) scrittura in
`$EXT` di `pve-test.qcow2`, `pve-key.qcow2`, NVRAM e log della console.

Variabile locale alla fase:

```bash
PVE_SSH="ssh -i $HOME/.ssh/pve-agent -o IdentitiesOnly=yes root@192.168.10.37"
```

Verifiche in sola lettura sul Proxmox reale:

```bash
$PVE_SSH 'qm status 119; blockdev --getsize64 /dev/zvol/rpool/data-enc/vm-119-disk-1'
# atteso: status: stopped e 34359738368
```

Preparazione directory (btrfs, nodatacow):

```bash
lsattr -d "$EXT" || chattr +C "$EXT"
touch "$EXT/.probe" && lsattr "$EXT/.probe" && rm -f "$EXT/.probe"   # atteso: ---------------C
```

Export (compressa in streaming, sola lettura sul PVE):

```bash
$PVE_SSH 'dd if=/dev/zvol/rpool/data-enc/vm-119-disk-1 bs=4M status=none | zstd -T0 -3' \
  > "$EXT/pve-test.raw.zst"
ls -l "$EXT/pve-test.raw.zst"
```

Decompressione (sparsa) e conversione:

```bash
cd "$EXT"
zstd -d --sparse -f -o pve-test.raw pve-test.raw.zst
$QEMU_IMG convert -p -f raw -O qcow2 pve-test.raw pve-test.qcow2
$QEMU_IMG check pve-test.qcow2                 # atteso: No errors were found
rm -f pve-test.raw pve-test.raw.zst
$QEMU_IMG create -f qcow2 pve-key.qcow2 64M
$QEMU_IMG info pve-test.qcow2 | sed -n '1,12p'
```

Verifica offline della ESP (prima di qualunque boot; nessun root richiesto):

```bash
7z l pve-test.qcow2 | sed -n '1,40p'                     # GPT + partizione "EFI System"
ESP_DIR=/tmp/opencode/pve-test-esp; rm -rf "$ESP_DIR"; mkdir -p "$ESP_DIR"
7z x -y -o"$ESP_DIR" pve-test.qcow2 >/dev/null
find "$ESP_DIR" -type f | sort | sed -n '1,40p'
# CRITERIO: esiste .../EFI/BOOT/BOOTX64.EFI (fallback OVMF con NVRAM vergine)
```

Se `BOOTX64.EFI` manca (procedura offline con `mcopy`):

```bash
# 1) offset della ESP in byte: da `7z l pve-test.qcow2` campo "Offset = ..."
OFFSET=<valore>
7z x -y -o"$ESP_DIR" pve-test.qcow2 >/dev/null
SRC=$(find "$ESP_DIR" -type f -iname 'grubx64.efi' | head -1)   # /EFI/proxmox/grubx64.efi
# 2) modificare la ESP in.raw (sparso) e riconvertire
$QEMU_IMG convert -f qcow2 -O raw -S 4k pve-test.qcow2 "$EXT/esp-work.raw"
export MTOOLS_SKIP_CHECK=1
mdir -i "$EXT/esp-work.raw@@$OFFSET" ::/EFI ; mdir -i "$EXT/esp-work.raw@@$OFFSET" ::/EFI/BOOT
mcopy -o -i "$EXT/esp-work.raw@@$OFFSET" "$SRC" ::/EFI/BOOT/BOOTX64.EFI
mdir -i "$EXT/esp-work.raw@@$OFFSET" ::/EFI/BOOT
$QEMU_IMG convert -p -f raw -O qcow2 "$EXT/esp-work.raw" "$EXT/pve-test.fixed.qcow2"
$QEMU_IMG check "$EXT/pve-test.fixed.qcow2" && mv "$EXT/pve-test.fixed.qcow2" "$EXT/pve-test.qcow2"
rm -f "$EXT/esp-work.raw"
```

Evidenza: copiare gli output in `testing/artifacts/2026-12-31-fase1/`
(`qemu-img-info.txt`, `7z-esp-list.txt`, `disk-size.txt`).

---

## Fase 2 — dominio di sessione, snapshot `import-clean`, primo boot (gate B)

**CONFERMA UTENTE — gate B**: autorizza la creazione del dominio `pve-test` in
`qemu:///session`, l'avvio della VM e lo snapshot `import-clean`.

Creare `$EXT/pve-test.xml` (adattare solo `$EXT` se cambia il disco esterno):

```xml
<domain type='kvm'>
  <name>pve-test</name>
  <title>PVE root encryption test (session)</title>
  <memory unit='GiB'>6</memory>
  <currentMemory unit='GiB'>6</currentMemory>
  <vcpu placement='static'>4</vcpu>
  <os>
    <type arch='x86_64' machine='q35'>hvm</type>
    <loader readonly='yes' type='pflash'>/usr/share/edk2/x64/OVMF_CODE.4m.fd</loader>
    <nvram template='/usr/share/edk2/x64/OVMF_VARS.4m.fd'>/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72/Boxes/pve-test_VARS.fd</nvram>
    <boot dev='hd'/>
  </os>
  <features><acpi/><apic/></features>
  <cpu mode='host-passthrough' check='none'/>
  <clock offset='utc'/>
  <devices>
    <emulator>/usr/bin/qemu-system-x86_64</emulator>
    <controller type='scsi' index='0' model='virtio-scsi'/>
    <controller type='usb' index='0' model='qemu-xhci'/>
    <disk type='file' device='disk'>
      <driver name='qemu' type='qcow2' cache='none' io='native'/>
      <source file='/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72/Boxes/pve-test.qcow2'/>
      <target dev='sda' bus='scsi'/>
      <serial>drive-scsi0</serial>
    </disk>
    <disk type='file' device='disk'>
      <driver name='qemu' type='qcow2' cache='none'/>
      <source file='/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72/Boxes/pve-key.qcow2'/>
      <target dev='sdb' bus='usb'/>
    </disk>
    <disk type='file' device='cdrom'>
      <driver name='qemu' type='raw'/>
      <target dev='sdc' bus='scsi'/>
      <readonly/>
    </disk>
    <interface type='user'>
      <model type='virtio'/>
    </interface>
    <serial type='unix'>
      <source mode='bind' path='/run/user/1000/pve-test.sock'/>
      <target type='isa-serial' port='0'/>
      <log file='/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72/Boxes/console-pve-test.log' append='on'/>
    </serial>
    <channel type='unix'>
      <source mode='bind'/>
      <target type='virtio' name='org.qemu.guest_agent.0'/>
    </channel>
    <graphics type='spice' autoport='yes'>
      <listen type='address' address='127.0.0.1'/>
    </graphics>
    <channel type='spicevmc'>
      <target type='virtio' name='com.redhat.spice.0'/>
    </channel>
    <video><model type='qxl'/></video>
    <input type='tablet' bus='usb'/>
  </devices>
</domain>
```

Definire e mettere lo snapshot pre-boot:

```bash
virsh define --validate "$EXT/pve-test.xml"
virsh dumpxml pve-test > "$EXT/pve-test.defined.xml"
virsh snapshot-create-as pve-test import-clean "post-import, before first boot"
virsh snapshot-list pve-test
```

Avvio e monitoraggio (Boxes UI: la VM deve comparire nella collection; non
aprirla dalla UI per ora):

```bash
virsh start pve-test
$CONSOLE --from-start --wait 'login:' --timeout 300
```

Verifiche al primo accesso (login root con password di test, mai nei log del
repo):

```bash
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send '<TEST_ROOT_PASSWORD>\n' --wait '# ' --timeout 30
$CONSOLE --send 'pveversion; zpool status -P; zpool list; pct list; proxmox-boot-tool status; ip -br a; cat /proc/cmdline\n' --wait 'root@[^ ]*#' --timeout 60
```

Criteri: `pveversion` = 9.1.7; `zpool status -P` con `rpool` ONLINE;
`pct list` mostra 100/101/102; cmdline contiene `console=ttyS0`; un solo NIC
con nome diverso da `ens18` (atteso: `enp*`/`ens*`).

Controllo "Boxes non tocca l'XML":

```bash
virsh dumpxml pve-test > "$EXT/pve-test.after-boot.xml"
diff -u "$EXT/pve-test.defined.xml" "$EXT/pve-test.after-boot.xml" | sed -n '1,80p'
```

Evidenze in `testing/artifacts/2026-12-31-fase2/`.

---

## Fase 3 — preparazione guest: rete, guest agent, script, chiave USB, fstab (gate C)

**CONFERMA UTENTE — gate C**: autorizza modifiche dentro il guest (rete,
pacchetti, `/root/encryption-v2`, partizione e mount della chiave, `/etc/fstab`).

### C1. Guest agent e rete

```bash
$CONSOLE --send 'dpkg -l qemu-guest-agent | tail -1; systemctl is-active qemu-guest-agent; true\n' --wait 'root@[^ ]*#' --timeout 30
```

Test lato host:

```bash
virsh qemu-agent-command pve-test '{"execute":"guest-ping"}'     # atteso {"return":{}}
```

Se il pacchetto manca (o `guest-ping` fallisce), dal guest via seriale:

```bash
$CONSOLE --send 'cat /etc/network/interfaces\n' --wait 'root@[^ ]*#'
# NIC reale = quello visto con ip -br a (NON ens18). Mettere DHCP su quel NIC
# mantenendo il bridge vmbr0; esempio minimale:
#   auto <NIC>
#   iface <NIC> inet dhcp
#   (e le porte dei CT restano su vmbr0)
$CONSOLE --send 'sed -i.bak -E "s/^(\s*iface\s+ens18\s+inet\s+)static/\1dhcp/" /etc/network/interfaces 2>/dev/null; true\n' --wait 'root@[^ ]*#'
$CONSOLE --send 'ip a; ip route; ping -c1 -W2 10.0.2.2 || true\n' --wait 'root@[^ ]*#' --timeout 40
$CONSOLE --send 'apt update && apt install -y qemu-guest-agent && systemctl enable --now qemu-guest-agent\n' --wait 'root@[^ ]*#' --timeout 300
```

### C2. Script nel guest via ISO

Lato host:

```bash
cd "$REPO"
mkisofs -R -J -V PVE-SCRIPTS -o "$ISO" \
  prepare-root-encryption.sh apply-root-encryption-initramfs.sh README.md testing/plan.md testing/runbook.md
virsh change-media pve-test sdc "$ISO" --insert --live --config
```

Nel guest (i due script devono restare nella **stessa directory**:
`prepare-root-encryption.sh` cerca `apply-root-encryption-initramfs.sh` accanto a sé):

```bash
$CONSOLE --send 'mkdir -p /root/encryption-v2 && mount /dev/sr0 /mnt && cp -a /mnt/. /root/encryption-v2/ && umount /mnt && ls -l /root/encryption-v2 && for f in /root/encryption-v2/*.sh; do bash -n "$f" || echo "SYNTAX ERROR $f"; done\n' --wait 'root@[^ ]*#' --timeout 60
```

Lato host, espulsione:

```bash
virsh change-media pve-test sdc --eject --live --config
```

### C3. Prerequisito initramfs e chiave USB

```bash
$CONSOLE --send 'grep ^MODULES= /etc/initramfs-tools/initramfs.conf; lsblk -o NAME,SIZE,MODEL,TRAN | head -12\n' --wait 'root@[^ ]*#' --timeout 30
# CRITERIO: MODULES=most (se diverso: correggere e update-initramfs -u)
# Disco USB 64M = pve-key.qcow2 (sdb o simile: identificare per dimensione)
```

Preparazione chiave nel guest (sostituire `sdX` con il device USB da 64M):

```bash
$CONSOLE --send 'sfdisk --wipe always /dev/sdX <<"EOF"
label: dos
,,
EOF
mkfs.ext4 -L PVE-KEY /dev/sdX1
mkdir -p /mnt/_USB_PENDRIVE_KEY
UUID=$(blkid -s UUID -o value /dev/sdX1); echo $UUID
blkid /dev/sdX1\n' --wait 'root@[^ ]*#' --timeout 60
```

Fstab + passfile (la passphrase di test si genera qui, non finisce nel repo):

```bash
$CONSOLE --send 'printf "UUID=%s /mnt/_USB_PENDRIVE_KEY ext4 ro,nofail,x-systemd.before=zfs-mount.service 0 0\n" "$(blkid -s UUID -o value /dev/sdX1)" >> /etc/fstab; tail -2 /etc/fstab\n' --wait 'root@[^ ]*#' --timeout 20
$CONSOLE --send 'mount -o rw /dev/sdX1 /mnt/_USB_PENDRIVE_KEY && printf "%s" "DES_PASS" > /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt && chmod 600 /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt && ls -l /mnt/_USB_PENDRIVE_KEY && stat -c "%a %n" /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt && umount /mnt/_USB_PENDRIVE_KEY\n' --wait 'root@[^ ]*#' --timeout 30
```

Verifica mount automatico al boot + `chmod 600` effettivo (su ext4 deve
restare `600`): spegnere e riavviare una volta, poi controllare
`mount | grep _USB_PENDRIVE_KEY` e `stat -c %a`. Poi:

```bash
virsh shutdown pve-test && while [ "$(virsh domstate pve-test)" != "shut off" ]; do sleep 2; done
```

---

### Gate D — snapshot `baseline-root-20261231` (e ogni snapshot / revert)

**CONFERMA UTENTE — gate D**: autorizza la creazione dello snapshot
`baseline-root-20261231` e, in seguito, ogni `snapshot-revert` (distruttivi).

```bash
virsh snapshot-create-as pve-test baseline-root-20261231 "guest prepared: network, scripts, key disk, fstab"
virsh snapshot-list pve-test
virsh snapshot-info pve-test baseline-root-20261231
ls -lh "$EXT"/pve-test.qcow2 "$EXT"/pve-key.qcow2
```

Ripristino (usare solo dopo approvazione):

```bash
virsh snapshot-revert pve-test baseline-root-20261231
```

---

## Fase 4 — ciclo di cifratura root (gate E)

Ogni sotto-gate è una **CONFERMA UTENTE** distinta. Prima di ogni sotto-gate:
VM ferma, log console in evidenza, `virsh snapshot-list pve-test` controllato.

### E1 — validazione e prepare

Avvio, login, validazione (rispondere **"n"** al prompt di conferma: esegue
solo `validate_environment` e si ferma):

```bash
virsh start pve-test
$CONSOLE --wait 'login:' --timeout 300
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send '<TEST_ROOT_PASSWORD>\n' --wait '# ' --timeout 30
$CONSOLE --send 'cd /root/encryption-v2 && bash ./prepare-root-encryption.sh /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt\n' --wait 'y/N\]' --timeout 120
$CONSOLE --send 'n\n' --wait 'root@[^ ]*#' --timeout 30
# CRITERIO: nessuna modifica applicata; output di validate_environment pulito
```

**CONFERMA UTENTE — gate E1**: autorizza il `prepare` reale (crea snapshot
`rpool/ROOT@pre-root-encrypt-*`, hook initramfs, stato `pending` su ESP,
entry GRUB, modifica initramfs).

```bash
$CONSOLE --send 'bash ./prepare-root-encryption.sh /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt --yes\n' --wait 'root@[^ ]*#' --timeout 300
```

Verifica artefatti (tutto in un comando, poi copiare l'output negli artefatti):

```bash
$CONSOLE --send 'set -x
zfs list -t snapshot -o name | grep -E "pre-root-encrypt"
ls -d /root/root-encrypt-plan-*
ls -l /etc/initramfs-tools/scripts/local-top/pve-encrypt-apply /etc/initramfs-tools/hooks/pve-encrypt-embed /etc/initramfs-tools/scripts/local-top/zfs-root-usb-key-unlock /etc/zfs/initramfs-tools-load-key
ls -l /root/pve-encrypt/apply-root-encryption-initramfs.sh
cat /boot/efi/EFI/proxmox/pve-encrypt/state
lsinitramfs /boot/initrd.img-$(uname -r) | grep -E "pve-encrypt|zfs-root-usb|initramfs-tools-load-key|apply-root-encryption"
set +x\n' --wait 'root@[^ ]*#' --timeout 90
```

Criteri: snapshot presente; plan dir; 4 artefatti hook/helper; `state` =
`pending`; `lsinitramfs` elenca hook, helper e script apply embdded.

Prova di `--restore` a vuoto (armato ma non applicato) e reboot non cifrato:

```bash
$CONSOLE --send 'bash ./prepare-root-encryption.sh --restore --yes\n' --wait 'root@[^ ]*#' --timeout 120
# poi ri-armare il prepare (stesso comando di E1) e verificare state=pending
```

**CONFERMA UTENTE — gate E2**: autorizza lo snapshot `pre-convert` e il reboot
di conversione (operazione distruttiva: `rpool/ROOT` viene ricreato cifrato).

```bash
virsh shutdown pve-test && while [ "$(virsh domstate pve-test)" != "shut off" ]; do sleep 2; done
virsh snapshot-create-as pve-test pre-convert "armed, before conversion reboot"
virsh start pve-test
$CONSOLE --wait 'APPLY COMPLETED' --timeout 900
$CONSOLE --send '\n' --timeout 20          # conferma: l'hook riavvia
$CONSOLE --wait 'login:' --timeout 600
```

Verifiche post-conversione:

```bash
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send '<TEST_ROOT_PASSWORD>\n' --wait '# ' --timeout 30
$CONSOLE --send 'zfs get -H -o name,value encryption,encryptionroot,keystatus,keylocation rpool/ROOT rpool/ROOT/pve-1; zpool get -H bootfs rpool; zfs list -d 1 rpool/ROOT; pct list; proxmox-boot-tool status; journalctl -b | grep -iE "encrypt|zfs|unlock" | tail -40\n' --wait 'root@[^ ]*#' --timeout 90
```

Criteri: `encryption=aes-256-gcm` su `rpool/ROOT`; `keystatus=available` al
boot senza prompt; `bootfs=rpool/ROOT/pve-1`; CT 100/101/102 presenti; backup
`rpool/ROOT-unencrypted-copy` (nome esatto dal log apply) presente.

Secondo boot (unlock automatico via initramfs, senza input):

```bash
virsh reboot pve-test   # oppure shutdown + start, come da flusso testato
$CONSOLE --wait 'login:' --timeout 600
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send '<TEST_ROOT_PASSWORD>\n' --wait '# ' --timeout 30
$CONSOLE --send 'zfs get -H -o value keystatus rpool/ROOT; dmesg | grep -i "zfs-initramfs-load-key" | tail -5\n' --wait 'root@[^ ]*#' --timeout 40
```

### E3 — test negativo (chiave mancante) e `--undo-encryption`

**CONFERMA UTENTE — gate E3**: autorizza (1) rinomina del passfile sulla chiave
per il test negativo, (2) `--undo-encryption`, (3) il reboot distruttivo che
ricrea `rpool/ROOT` non cifrato.

Test negativo (facoltativo ma previsto): da VM accesa smontare la chiave,
rinominare il file, spegnere, togliere il disco USB (o lasciarlo senza file),
riavviare: atteso il prompt di passphrase su console (fallback ZFS `prompt`).
Poi ripristinare file/disco e verificare che l'unlock torni automatico.

Se si vuole saltare il negativo: passare direttamente a undo.

Undo:

```bash
virsh shutdown pve-test && while [ "$(virsh domstate pve-test)" != "shut off" ]; do sleep 2; done
virsh snapshot-create-as pve-test pre-undo "encrypted root, before undo"
virsh start pve-test
$CONSOLE --wait 'login:' --timeout 300
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send '<TEST_ROOT_PASSWORD>\n' --wait '# ' --timeout 30
$CONSOLE --send 'cd /root/encryption-v2 && bash ./prepare-root-encryption.sh --undo-encryption --yes\n' --wait 'root@[^ ]*#' --timeout 300
$CONSOLE --send 'reboot\n' --timeout 20
$CONSOLE --wait 'UNDO COMPLETED' --timeout 900
$CONSOLE --send '\n' --timeout 20        # l'hook riavvia
$CONSOLE --wait 'login:' --timeout 600
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send '<TEST_ROOT_PASSWORD>\n' --wait '# ' --timeout 30
$CONSOLE --send 'zfs get -H -o name,value encryption rpool/ROOT; zpool get -H bootfs rpool; pct list\n' --wait 'root@[^ ]*#' --timeout 60
```

Criteri: `encryption=off` su `rpool/ROOT`; boot regolare senza prompt; CT
presenti.

### E4 — `--restore` finale

**CONFERMA UTENTE — gate E4**: autorizza il `--restore` finale (ripristino file
originali dai backup del plan).

```bash
$CONSOLE --send 'cd /root/encryption-v2 && bash ./prepare-root-encryption.sh --restore --yes\n' --wait 'root@[^ ]*#' --timeout 180
$CONSOLE --send 'lsinitramfs /boot/initrd.img-$(uname -r) | grep -E "pve-encrypt|zfs-root-usb|apply-root-encryption" || echo CLEAN; cat /boot/efi/EFI/proxmox/pve-encrypt/state 2>/dev/null || echo NO-STATE\n' --wait 'root@[^ ]*#' --timeout 60
$CONSOLE --send 'reboot\n' --timeout 20
$CONSOLE --wait 'login:' --timeout 600
```

Criterio: `CLEAN` (nessun hook), `NO-STATE`, boot normale.

---

## Fase 5 — chiusura

- Copiare evidenze in `testing/artifacts/<run>/`: output comandi, `virsh
  dumpxml`, `snapshot-list`, `lsinitramfs`, `zfs get`, estratti di
  `console-pve-test.log` (senza passphrase).
- Aggiornare `testing/runbook.md` con differenze emerse.
- Voce in `~/src/home-lab/WORKLOG.md` (esito, decisioni, residui).

## Rollback rapido

```bash
virsh list --all
virsh snapshot-list pve-test
# tornare a uno stato precedente (distruttivo, serve approvazione):
virsh destroy pve-test 2>/dev/null || true
virsh snapshot-revert pve-test <snapshot>
# rimozione completa del test (distruttivo, solo su richiesta esplicita):
virsh undefine pve-test --remove-all-storage  # attenzione: rimuove i volumi elencati nel dominio
```

Nota: `--remove-all-storage` cancella `pve-test.qcow2`, `pve-key.qcow2` e la
NVRAM se sono referenziati dal dominio. Non usarlo senza conferma esplicita;
preferire `virsh undefine pve-test` e cancellare i file a mano.
