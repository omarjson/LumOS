---
name: lumos-backup
description: Modular backup to USB, a folder, Google Drive or another LumOS PC, encrypted and scheduled.
license: MIT
metadata:
  lumos_module: 26
  default: on
  owns_process: no
---

# Backup

Modular backup to USB, a folder, Google Drive or another LumOS PC, encrypted and scheduled.

## How to use it

- Destination, encryption, compression (None/Fast/High/Ultra) and schedule
  (Manual/Daily/Weekly) come from `~/.lumos/backup.json`.
- Use `restic` for encrypted incremental backups or `tar` for a plain archive;
  Ultra means `xz -9`, Fast means `zstd -3`.
- Restore is a first-class action: list snapshots, restore to a new folder, and
  verify the restored files exist.
- Remind when a scheduled backup was skipped. Never claim a backup succeeded
  without reading the command's exit status.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
