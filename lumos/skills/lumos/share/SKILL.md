---
name: lumos-share
description: Share files, Forge apps, wallpapers and themes, with Guardian approval.
license: MIT
metadata:
  lumos_module: 25
  default: on
  owns_process: no
---

# Share

Share files, Forge apps, wallpapers and themes, with Guardian approval.

## How to use it

- Guardian approves every share outside the device; a Learner request becomes
  a pending item the Guardian can accept or refuse.
- Share by local link (a temporary HTTP server with a one-time token) or by file
  copy; never silently email or upload anything.
- Show exactly which files are in the share and revoke the link afterwards.
- Report a refused share as refused, not as done.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
