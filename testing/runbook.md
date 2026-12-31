# Runbook — test cifratura root PVE in VM libvirt/Boxes (sessione utente)

Riferimento: `testing/plan.md`. Evidenze: `testing/artifacts/`.
L'agente esegue i comandi; l'utente approva solo i **gate**.
Nessun sistema esterno: tutto sulla workstation, in locale.

Ogni gate è un blocco `CONFERMA UTENTE` da approvare **prima** di eseguire il
blocco di comandi che segue.

## 0. Variabili e prerequisiti (sola lettura)

```bash
export LIBVIRT_DEFAULT_URI=qemu:///session
REPO=~/src/proxmox-zfs-encryption
EXT=/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72/Boxes
ISO_DIR=/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72/pve-iso
VM=pve-test
SOCK=/run/user/1000/pve-test.sock
LOG=$EXT/console-pve-test.log
QEMU_IMG=/usr/bin/qemu-img          # NON usare quello dell'SDK Android in PATH
AIS=/tmp/opencode/ais/extracted/usr/bin/proxmox-auto-install-assistant
ISO=$ISO_DIR/proxmox-ve_9.3-1.iso
ISO_AUTO=$ISO_DIR/proxmox-ve_9.3-1-auto.iso
ISO_SHA256=cc4fc97b9ac3a5712ad5b665195753571923a18e11f5c2ebb113fdc29a50bd36
ANSWER=/tmp/opencode/answer.toml
SCRIPTS_ISO=/tmp/opencode/pve-scripts.iso
CONSOLE="python3 $REPO/testing/tools/vm-console.py --socket $SOCK --log $LOG"
```

Controlli preliminari (non scrivono nulla):

```bash
virsh version | head -3
virsh list --all                        # nessun dominio atteso
$QEMU_IMG --version                     # 11.2.0
df -h /run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72 | tail -1
ls -l /usr/share/edk2/x64/OVMF_CODE.4m.fd /usr/share/edk2/x64/OVMF_VARS.4m.fd
command -v 7z mcopy mkisofs xorriso socat sfdisk
$AIS --version                          # proxmox-installer-common v9.0.6
```

Regole: nessun segreto (password root di test, passphrase, chiavi) in repo,
log o commit; `pve-test.qcow2` e gli ISO restano fuori dal repo (in `$EXT`,
`$ISO_DIR`); evidenze in `testing/artifacts/` (ignorata da git).

---

## Gate A — Fase 1: preparazione dell'ISO di installazione automatica

**CONFERMA UTENTE — gate A**: autorizza (1) download di `proxmox-ve_9.3-1.iso`
(~1,8 GB) da `download.proxmox.com`, (2) scrittura in `$ISO_DIR` dell'ISO
preparata, (3) scrittura di `/tmp/opencode/answer.toml` (con la password root
di test scelta a runtime).

```bash
mkdir -p "$ISO_DIR"
chattr +C "$ISO_DIR" 2>/dev/null || true
curl -fL --progress-bar -o "$ISO" https://download.proxmox.com/iso/proxmox-ve_9.3-1.iso
echo "$ISO_SHA256  $ISO" | sha256sum -c -     # atteso: OK
```

Answer file: si rende dal template del repo con la password di test scelta ora
(non si stampa e non finisce nel repo). Usare una password alfanumerica senza
`/`, `&` o `\`: la si passa con `sed` e con `vm-console.py --send`.

```bash
read -rsp 'test root password: ' TEST_PW; echo
sed "s/__TEST_ROOT_PASSWORD__/${TEST_PW}/" "$REPO/testing/answer.toml.example" > "$ANSWER"
chmod 600 "$ANSWER"
$AIS validate-answer "$ANSWER"               # atteso: parsed successfully, no errors
```

Preparazione ISO (answer file embedded + hook first-boot):

```bash
$AIS prepare-iso "$ISO" \
  --fetch-from iso \
  --answer-file "$ANSWER" \
  --on-first-boot "$REPO/testing/first-boot.sh" \
  --output "$ISO_AUTO"
ls -lh "$ISO_DIR"
```

Criteri: SHA256 OK; `validate-answer` senza errori; `$ISO_AUTO` esiste (~1,8 GB).

Evidenze: `testing/artifacts/2026-12-31/fase1/` (`sha256.txt`, `validate.txt`,
`ls-iso.txt`) — senza password.

---

## Gate B — Fase 2: VM nuova, installazione automatica, snapshot `install-clean`

**CONFERMA UTENTE — gate B**: autorizza la creazione di `pve-test.qcow2` (32 GiB
qcow2) in `$EXT`, la definizione del dominio `pve-test`, l'avvio
dell'installazione automatica (che scriverà sul disco nuovo) e lo snapshot
`install-clean`.

```bash
$QEMU_IMG create -f qcow2 "$EXT/pve-test.qcow2" 32G
ls -lh "$EXT/pve-test.qcow2"
```

Creare `$EXT/pve-test.xml` (adattare solo i percorsi se il disco esterno cambia;
**non** c'è la chiavetta USB: si attacca in Fase 3 dopo l'installazione, per non
confondere `disk-list=["sda"]`):

```xml
<domain type='kvm'>
  <name>pve-test</name>
  <title>PVE root encryption test (session, fresh install)</title>
  <memory unit='GiB'>6</memory>
  <currentMemory unit='GiB'>6</currentMemory>
  <vcpu placement='static'>4</vcpu>
  <os>
    <type arch='x86_64' machine='q35'>hvm</type>
    <loader readonly='yes' type='pflash'>/usr/share/edk2/x64/OVMF_CODE.4m.fd</loader>
    <nvram template='/usr/share/edk2/x64/OVMF_VARS.4m.fd'>/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72/Boxes/pve-test_VARS.fd</nvram>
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
    <disk type='file' device='cdrom'>
      <driver name='qemu' type='raw'/>
      <source file='/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72/pve-iso/proxmox-ve_9.3-1-auto.iso'/>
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

Definire e avviare l'installazione (nessuna interazione: la voce "Automated
Installation" parte dopo 10 s; output su VGA, la seriale si popola solo dopo il
reboot dell'hook `first-boot.sh`):

```bash
virsh define --validate "$EXT/pve-test.xml"
virsh dumpxml pve-test > "$EXT/pve-test.defined.xml"
virsh start pve-test
$CONSOLE --from-start --wait 'login:' --timeout 1800
```

Se la seriale non mostra `login:` entro il timeout (diagnosi, nessuna scrittura):

```bash
virsh domstate pve-test
virsh qemu-monitor-command --hmp pve-test 'screendump /tmp/opencode/pve-test.ppm'
# convertire/vedere il ppm (ImageMagick/ffmpeg) per capire dove è fermo
```

- Se compare il boot dell'ISO/installer **dopo** un'installazione già avvenuta
  (loop di reinstallazione da CD): fermare la VM con `virsh destroy pve-test`,
  `virsh change-media pve-test sdc --eject --config`, ripartire e riattendere
  `login:` (il disco è già installato).
- Se l'installer è fermo su un errore: leggere il messaggio dallo screendump e
  riportare; piano B: installazione manuale dalla voce di menu
  "Terminal UI, Serial Console" dell'ISO stock (`$ISO`).

Login e verifiche del sistema appena installato:

```bash
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send "$TEST_PW" --send '\n' --wait 'root@[^ ]*#' --timeout 30
$CONSOLE --send 'cat /etc/kernel/cmdline; echo ---; proxmox-boot-tool status; echo ---; pveversion; echo ---; zpool status -P; zpool list; echo ---; ip -br a; echo ---; cat /proc/cmdline; echo ---; cat /root/first-boot-hook.log; cat /root/first-boot-hook.done; echo ---; dpkg -l | grep -E "zfs-initramfs|qemu-guest-agent|proxmox-boot-tool|zfsutils" ; true\n' --wait 'root@[^ ]*#' --timeout 90
```

Criteri: `/etc/kernel/cmdline` contiene `console=tty0 console=ttyS0,115200n8` e
`root=ZFS=rpool/ROOT/pve-1 boot=zfs`; `proxmox-boot-tool status` attivo
(systemd-boot); `pveversion` 9.3.x; `rpool` ONLINE; NIC con `10.0.2.15`;
`/proc/cmdline` con `ttyS0`; hook log/done presenti; `zfs-initramfs` presente.

Chiusura Fase 2 (VM ferma, ISO staccata, snapshot):

```bash
virsh shutdown pve-test; while [ "$(virsh domstate pve-test)" != "shut off" ]; do sleep 2; done
virsh change-media pve-test sdc --eject --config
virsh snapshot-create-as pve-test install-clean "PVE 9.3 auto-install, serial hook, ISO ejected"
virsh snapshot-list pve-test
```

Evidenze in `testing/artifacts/2026-12-31/fase2/` (dumpxml definito, output
verifiche, `snapshot-list`).

---

## Gate C — Fase 3: preparazione guest

**CONFERMA UTENTE — gate C**: autorizza modifiche dentro il guest (repo apt,
pacchetti, `/root/encryption-v2`, creazione 2 CT e 1 VM, `pve-key.qcow2` +
partizione + fstab).

Avvio e login:

```bash
virsh start pve-test
$CONSOLE --wait 'login:' --timeout 300
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send "$TEST_PW" --send '\n' --wait 'root@[^ ]*#' --timeout 30
```

### C1. Repo apt e guest agent

```bash
$CONSOLE --send 'ls /etc/apt/sources.list.d/; cat /etc/apt/sources.list.d/*.list 2>/dev/null; true\n' --wait 'root@[^ ]*#' --timeout 30
```

Disabilitare `pve-enterprise`, abilitare `pve-no-subscription`, installare il
guest agent:

```bash
$CONSOLE --send 'sed -i "s|^deb |#deb |" /etc/apt/sources.list.d/pve-enterprise.list 2>/dev/null; sed -i "s|^Enabled: yes|Enabled: no|" /etc/apt/sources.list.d/pve-enterprise.sources 2>/dev/null; echo "deb http://download.proxmox.com/debian/pve trixie pve-no-subscription" > /etc/apt/sources.list.d/pve-no-subscription.list; apt update && apt install -y qemu-guest-agent && systemctl enable --now qemu-guest-agent\n' --wait 'root@[^ ]*#' --timeout 300
```

Test lato host:

```bash
virsh qemu-agent-command pve-test '{"execute":"guest-ping"}'      # atteso {"return":{}}
```

### C2. Script nel guest via ISO

Lato host (i due script devono restare nella **stessa directory**:
`prepare-root-encryption.sh` cerca `apply-root-encryption-initramfs.sh` accanto a sé):

```bash
cd "$REPO"
mkisofs -R -J -V PVE-SCRIPTS -o "$SCRIPTS_ISO" \
  prepare-root-encryption.sh apply-root-encryption-initramfs.sh README.md testing/plan.md testing/runbook.md
virsh change-media pve-test sdc "$SCRIPTS_ISO" --insert --live --config
```

Nel guest:

```bash
$CONSOLE --send 'mkdir -p /root/encryption-v2 && mount /dev/sr0 /mnt && cp -a /mnt/. /root/encryption-v2/ && umount /mnt && ls -l /root/encryption-v2 && for f in /root/encryption-v2/*.sh; do bash -n "$f" || echo "SYNTAX ERROR $f"; done; grep ^MODULES= /etc/initramfs-tools/initramfs.conf; true\n' --wait 'root@[^ ]*#' --timeout 90
```

Lato host, espulsione:

```bash
virsh change-media pve-test sdc --eject --live --config
```

Criterio: copia ok, nessun `SYNTAX ERROR`, `MODULES=most` (se diverso:
correggere e `update-initramfs -u` prima di proseguire).

### C3. CT e VM di prova (deterministici, su `rpool/data`)

```bash
$CONSOLE --send 'pveam update >/dev/null && pveam available --section system | grep -E "debian-(12|13)-standard" | head -4\n' --wait 'root@[^ ]*#' --timeout 120
```

Scegliere un template (es. `debian-13-standard_13.x-1_amd64.tar.zst`) e:

```bash
$CONSOLE --send 'pveam download local <TEMPLATE>\n' --wait 'root@[^ ]*#' --timeout 300
$CONSOLE --send 'pct create 100 local:vztmpl/<TEMPLATE> --hostname ct-test1 --cores 1 --memory 256 --rootfs local-zfs:1 --unprivileged 1 --net0 name=eth0,bridge=vmbr0,ip=dhcp --start 1\n' --wait 'root@[^ ]*#' --timeout 180
$CONSOLE --send 'pct create 101 local:vztmpl/<TEMPLATE> --hostname ct-test2 --cores 1 --memory 256 --rootfs local-zfs:1 --unprivileged 1 --net0 name=eth0,bridge=vmbr0,ip=dhcp --start 1\n' --wait 'root@[^ ]*#' --timeout 180
$CONSOLE --send 'qm create 200 --name vm-test1 --memory 256 --cores 1 --scsihw virtio-scsi-single --scsi0 local-zfs:0.5 --net0 virtio,bridge=vmbr0\n' --wait 'root@[^ ]*#' --timeout 60
$CONSOLE --send 'pct list; qm list; zfs list -d 2 -o name,used rpool/data; zpool list; true\n' --wait 'root@[^ ]*#' --timeout 60
```

Criteri: 2 CT `running`, VM 200 definita (spenta), zvol/child sotto
`rpool/data`, `rpool` con spazio residuo sufficiente.

### C4. Chiave USB emulata e fstab

Lato host (VM si spegne per attaccare il disco USB, poi si riavvia):

```bash
$QEMU_IMG create -f qcow2 "$EXT/pve-key.qcow2" 64M
cat > /tmp/opencode/pve-key-disk.xml <<'EOF'
<disk type='file' device='disk'>
  <driver name='qemu' type='qcow2' cache='none'/>
  <source file='/run/media/xavier/eee08f35-5e17-40e8-8774-26c187853a72/Boxes/pve-key.qcow2'/>
  <target dev='sdb' bus='usb'/>
</disk>
EOF
virsh shutdown pve-test; while [ "$(virsh domstate pve-test)" != "shut off" ]; do sleep 2; done
virsh attach-device pve-test /tmp/opencode/pve-key-disk.xml --config
virsh start pve-test
$CONSOLE --wait 'login:' --timeout 300
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send "$TEST_PW" --send '\n' --wait 'root@[^ ]*#' --timeout 30
```

Nel guest: identificare il disco USB da 64M e prepararlo (`sdX` = disco da 64M,
non `sda`):

```bash
$CONSOLE --send 'lsblk -o NAME,SIZE,TRAN,MODEL; true\n' --wait 'root@[^ ]*#' --timeout 30
```

```bash
$CONSOLE --send 'sfdisk --wipe always /dev/sdX <<"EOF"
label: dos
,,
EOF
mkfs.ext4 -L PVE-KEY /dev/sdX1; blkid /dev/sdX1; true\n' --wait 'root@[^ ]*#' --timeout 60
```

Fstab + passfile (passphrase di test scelta a runtime, mai nel repo):

```bash
$CONSOLE --send 'UUID=$(blkid -s UUID -o value /dev/sdX1); printf "UUID=%s /mnt/_USB_PENDRIVE_KEY ext4 ro,nofail,x-systemd.before=zfs-mount.service 0 0\n" "$UUID" >> /etc/fstab; tail -2 /etc/fstab\n' --wait 'root@[^ ]*#' --timeout 20
$CONSOLE --send 'mkdir -p /mnt/_USB_PENDRIVE_KEY; mount -o rw /dev/sdX1 /mnt/_USB_PENDRIVE_KEY && printf "%s" "$TEST_PASSPHRASE" > /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt && chmod 600 /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt && stat -c "%a %n" /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt && umount /mnt/_USB_PENDRIVE_KEY && mount /mnt/_USB_PENDRIVE_KEY && stat -c "%a %n" /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt && mount | grep _USB_PENDRIVE_KEY; true\n' --wait 'root@[^ ]*#' --timeout 40
```

(`TEST_PASSPHRASE` è scelta a runtime, es. `pwgen`/`openssl rand`; la si passa
come variabile locale alla sessione dell'agente e non si scrive nel repo.)

Verifica reboot (mount automatico + `chmod 600` preservato su ext4):

```bash
$CONSOLE --send 'reboot\n' --timeout 10
$CONSOLE --wait 'login:' --timeout 300
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send "$TEST_PW" --send '\n' --wait 'root@[^ ]*#' --timeout 30
$CONSOLE --send 'mount | grep _USB_PENDRIVE_KEY; stat -c "%a %n" /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt; pct list; true\n' --wait 'root@[^ ]*#' --timeout 40
```

Criterio: mount presente, permessi `600`, CT ancora running.

---

### Gate D — snapshot `baseline-root-20261231` (e ogni snapshot / revert)

**CONFERMA UTENTE — gate D**: autorizza lo snapshot `baseline-root-20261231` e,
in seguito, ogni `snapshot-revert` (distruttivo).

```bash
virsh shutdown pve-test; while [ "$(virsh domstate pve-test)" != "shut off" ]; do sleep 2; done
virsh snapshot-create-as pve-test baseline-root-20261231 "guest prepared: guest agent, scripts, CT/VM, key disk, fstab"
virsh snapshot-list pve-test
virsh snapshot-info pve-test baseline-root-20261231
ls -lh "$EXT"/pve-test.qcow2 "$EXT"/pve-key.qcow2
```

Ripristino (solo dopo approvazione):

```bash
virsh snapshot-revert pve-test baseline-root-20261231
```

---

## Gate E — Fase 4: ciclo di cifratura root

Ogni sotto-gate è una **CONFERMA UTENTE** distinta. Prima di ogni sotto-gate:
VM ferma quando serve, log console in evidenza, `virsh snapshot-list pve-test`
controllato.

### E1 — validazione e prepare

```bash
virsh start pve-test
$CONSOLE --wait 'login:' --timeout 300
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send "$TEST_PW" --send '\n' --wait 'root@[^ ]*#' --timeout 30
$CONSOLE --send 'cd /root/encryption-v2 && bash ./prepare-root-encryption.sh /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt\n' --wait 'y/N\]' --timeout 120
$CONSOLE --send 'n\n' --wait 'root@[^ ]*#' --timeout 30
# CRITERIO: nessuna modifica applicata; output di validate_environment pulito
```

**CONFERMA UTENTE — gate E1**: autorizza il `prepare` reale (snapshot
`rpool/ROOT@pre-root-encrypt-*`, hook initramfs, stato `pending` su ESP, entry
di boot, rebuild initramfs).

```bash
$CONSOLE --send 'bash ./prepare-root-encryption.sh /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt --yes\n' --wait 'root@[^ ]*#' --timeout 300
```

Verifica artefatti:

```bash
$CONSOLE --send 'set -x
zfs list -t snapshot -o name | grep -E "pre-root-encrypt"
ls -d /root/root-encrypt-plan-*
ls -l /etc/initramfs-tools/scripts/local-top/pve-encrypt-apply /etc/initramfs-tools/hooks/pve-encrypt-embed /etc/initramfs-tools/scripts/local-top/zfs-root-usb-key-unlock /etc/zfs/initramfs-tools-load-key
ls -l /root/pve-encrypt/apply-root-encryption-initramfs.sh
find /boot/efi/EFI -iname state -o -iname "*.conf" | head
cat /boot/efi/EFI/proxmox/pve-encrypt/state
lsinitramfs /boot/initrd.img-$(uname -r) | grep -E "pve-encrypt|zfs-root-usb|initramfs-tools-load-key|apply-root-encryption"
set +x; true\n' --wait 'root@[^ ]*#' --timeout 90
```

Criteri: snapshot presente; plan dir; 4 artefatti hook/helper; `state` =
`pending`; `lsinitramfs` elenca hook, helper e script apply embedded.

Prova di `--restore` a vuoto (armato ma non applicato) e ri-armo:

```bash
$CONSOLE --send 'bash ./prepare-root-encryption.sh --restore --yes\n' --wait 'root@[^ ]*#' --timeout 120
$CONSOLE --send 'bash ./prepare-root-encryption.sh /mnt/_USB_PENDRIVE_KEY/proxmox-system-init.txt --yes\n' --wait 'root@[^ ]*#' --timeout 300
$CONSOLE --send 'cat /boot/efi/EFI/proxmox/pve-encrypt/state\n' --wait 'root@[^ ]*#' --timeout 20
```

**CONFERMA UTENTE — gate E2**: autorizza lo snapshot `pre-convert` e il reboot
di conversione (distruttivo: `rpool/ROOT` viene ricreato cifrato).

```bash
virsh shutdown pve-test; while [ "$(virsh domstate pve-test)" != "shut off" ]; do sleep 2; done
virsh snapshot-create-as pve-test pre-convert "armed, before conversion reboot"
virsh start pve-test
$CONSOLE --wait 'APPLY COMPLETED' --timeout 900
$CONSOLE --send '\n' --timeout 20          # conferma: l'hook riavvia
$CONSOLE --wait 'login:' --timeout 600
```

Verifiche post-conversione:

```bash
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send "$TEST_PW" --send '\n' --wait 'root@[^ ]*#' --timeout 30
$CONSOLE --send 'zfs get -H -o name,value encryption,encryptionroot,keystatus,keylocation rpool/ROOT rpool/ROOT/pve-1; zpool get -H bootfs rpool; zfs list -d 1 rpool/ROOT; pct list; proxmox-boot-tool status; journalctl -b | grep -iE "encrypt|zfs|unlock" | tail -40; true\n' --wait 'root@[^ ]*#' --timeout 90
```

Criteri: `encryption=aes-256-gcm` su `rpool/ROOT`; `keystatus=available`;
`bootfs=rpool/ROOT/pve-1`; CT presenti; copy di backup (`rpool/ROOT-unencrypted*`,
nome esatto dal log apply) presente.

Secondo boot (unlock automatico via initramfs, senza input):

```bash
virsh reboot pve-test   # oppure shutdown + start
$CONSOLE --wait 'login:' --timeout 600
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send "$TEST_PW" --send '\n' --wait 'root@[^ ]*#' --timeout 30
$CONSOLE --send 'zfs get -H -o value keystatus rpool/ROOT; dmesg | grep -i "zfs-initramfs-load-key" | tail -5; true\n' --wait 'root@[^ ]*#' --timeout 40
```

### E3 — test negativo (chiave mancante) e `--undo-encryption`

**CONFERMA UTENTE — gate E3**: autorizza (1) rinomina del passfile per il test
negativo, (2) `--undo-encryption`, (3) il reboot distruttivo che ricrea
`rpool/ROOT` non cifrato.

Test negativo: smontare la chiave, rinominare il file, spegnere, scollegare il
disco USB (`virsh detach-disk pve-test sdb --config`), riavviare: atteso prompt
di passphrase su console (fallback `prompt`). Poi ripristinare disco/file e
verificare che l'unlock torni automatico.

Undo:

```bash
virsh shutdown pve-test; while [ "$(virsh domstate pve-test)" != "shut off" ]; do sleep 2; done
virsh snapshot-create-as pve-test pre-undo "encrypted root, before undo"
virsh start pve-test
$CONSOLE --wait 'login:' --timeout 300
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send "$TEST_PW" --send '\n' --wait 'root@[^ ]*#' --timeout 30
$CONSOLE --send 'cd /root/encryption-v2 && bash ./prepare-root-encryption.sh --undo-encryption --yes\n' --wait 'root@[^ ]*#' --timeout 300
$CONSOLE --send 'reboot\n' --timeout 10
$CONSOLE --wait 'UNDO COMPLETED' --timeout 900
$CONSOLE --send '\n' --timeout 20          # l'hook riavvia
$CONSOLE --wait 'login:' --timeout 600
$CONSOLE --send 'root\n' --wait 'Password:' --timeout 20
$CONSOLE --send "$TEST_PW" --send '\n' --wait 'root@[^ ]*#' --timeout 30
$CONSOLE --send 'zfs get -H -o name,value encryption rpool/ROOT; zpool get -H bootfs rpool; pct list; true\n' --wait 'root@[^ ]*#' --timeout 60
```

Criteri: `encryption=off` su `rpool/ROOT`; boot regolare senza prompt; CT presenti.

### E4 — `--restore` finale

**CONFERMA UTENTE — gate E4**: autorizza il `--restore` finale (ripristino file
originali dai backup del plan).

```bash
$CONSOLE --send 'cd /root/encryption-v2 && bash ./prepare-root-encryption.sh --restore --yes\n' --wait 'root@[^ ]*#' --timeout 180
$CONSOLE --send 'lsinitramfs /boot/initrd.img-$(uname -r) | grep -E "pve-encrypt|zfs-root-usb|apply-root-encryption" || echo CLEAN; cat /boot/efi/EFI/proxmox/pve-encrypt/state 2>/dev/null || echo NO-STATE; true\n' --wait 'root@[^ ]*#' --timeout 60
$CONSOLE --send 'reboot\n' --timeout 10
$CONSOLE --wait 'login:' --timeout 600
```

Criterio: `CLEAN`, `NO-STATE`, boot normale.

---

## Fase 5 — chiusura

- Copiare evidenze in `testing/artifacts/<run>/`: output comandi, `virsh
  dumpxml`, `snapshot-list`, `lsinitramfs`, `zfs get`, estratti di
  `console-pve-test.log` (senza password/passphrase).
- Aggiornare `testing/runbook.md` con differenze emerse.
- Voce in `~/src/home-lab/WORKLOG.md` (esito, decisioni, residui).

## Rollback rapido

```bash
virsh list --all
virsh snapshot-list pve-test
# tornare a uno stato precedente (distruttivo, serve approvazione):
virsh destroy pve-test 2>/dev/null || true
virsh snapshot-revert pve-test <snapshot>
```

Pulizia completa (solo su richiesta esplicita; distruttiva):

```bash
virsh undefine pve-test                          # rimuove la definizione (NVRAM esterna resta su disco)
rm -f "$EXT"/pve-test.qcow2 "$EXT"/pve-key.qcow2 "$EXT"/pve-test_VARS.fd "$EXT"/console-pve-test.log
rm -f "$ISO_DIR"/proxmox-ve_9.3-1-auto.iso       # l'ISO stock si può tenere
rm -rf /tmp/opencode/ais /tmp/opencode/pve-test-esp /tmp/opencode/answer.toml /tmp/opencode/pve-scripts.iso
```
