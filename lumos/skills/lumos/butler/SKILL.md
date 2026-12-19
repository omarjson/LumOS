---
name: lumos-butler
description: File Butler: saving rules, auto-delete (7/30/90 days), keep rules, sorts Downloads.
license: MIT
metadata:
  lumos_module: 4
  default: off
  owns_process: yes
---

# Butler

File Butler: saving rules, auto-delete (7/30/90 days), keep rules, sorts Downloads.

## How to use it

- Rules live in `~/.lumos/butler/rules.json`: match, action (keep/delete/move),
  age, destination. Show the rule before applying it and let the user change it.
- Only ever move or delete inside the user's own home and only files a rule
  matched. Never touch `/opt/lumos`, `~/.hermes` or `~/.lumos`.
- Dry-run first: print what would move or be deleted, then apply when confirmed.
- Deleting is permanent; prefer moving to Trash (`gio trash`) unless the rule
  says otherwise.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 40 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
