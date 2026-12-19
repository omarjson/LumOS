---
name: lumos-phone-connection
description: Android and iPhone link: notifications on the laptop, gallery sync, file transfer.
license: MIT
metadata:
  lumos_module: 23
  default: off
  owns_process: yes
---

# Phone Connection

Android and iPhone link: notifications on the laptop, gallery sync, file transfer.

## How to use it

- Android: KDE Connect (`kdeconnect-cli -l`, `kdeconnect-cli --share`).
- iPhone: file transfer over a local web page with a one-time code; there is no
  notification mirroring on Linux, say so.
- Pairing needs a code the user confirms on the phone; never auto-accept.
- Transfers stay on the local network.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 30 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
