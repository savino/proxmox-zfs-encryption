# Artefatti e evidenze del test

Questa cartella contiene le evidenze locali del test descritto in
`testing/plan.md` e `testing/runbook.md`.

Tutto il contenuto, tranne questo README, è **ignorato da git**
(`.gitignore`: `testing/artifacts/*` con deroga per il README): le evidenze
contengono dati specifici della macchina e del guest (IP, configurazioni, log
di boot) che non vanno versionati.

## Struttura per esecuzione

```
testing/artifacts/<run>/
  README.md                # cosa è stato eseguito, esito per fase, gate
  fase1-export/            # qemu-img info/check, 7z l, dimensione disco, tempi
  fase2-boot/              # dumpxml prima/dopo, snapshot-list, output seriale
  fase3-guest/             # ip -br a, dpkg guest agent, lsblk, fstab, chmod 600
  fase4-encryption/        # output prepare, lsinitramfs, state ESP, zfs get,
                           # journalctl, log apply, undo, restore
  logs/                    # estratto del log console (console-pve-test.log)
```

Il nome `<run>` è la data del primo passo (es. `2026-12-31`).

## Regole

- **Mai** passphrase, chiavi SSH, `.secrets/`, token o il disco `pve-test.qcow2`
  (che resta solo in `/run/media/.../Boxes/`).
- Nel log della console può comparire `console-pve-test.log`: copiarne solo le
  parti utili e ripulire eventuali prompt di password (non la passphrase).
- Ogni evidenza: comando eseguito + output + verdetto (pass/fail) e, se fallito,
  azione corretta.
- Il README della run elenca i gate approvati (A–E) con data/ora.
