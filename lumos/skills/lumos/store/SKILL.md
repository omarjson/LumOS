---
name: lumos-store
description: The LumOS Store: updates plus the Creative, Dev and Learn packs.
license: MIT
metadata:
  lumos_module: 31
  default: off
  owns_process: yes
---

# Store

The LumOS Store: updates plus the Creative, Dev and Learn packs.

## How to use it

- Catalogue lives in `~/.lumos/store/catalogue.json`; packs list apt packages,
  Flatpaks and local assets, with a licence and a size.
- Install through apt (`pkexec apt-get install -y <pkgs>`) or Flatpak; show the
  exact package list and size before installing, and let the Guardian approve.
- Updates: `apt-get update && apt-get upgrade -y` and `flatpak update -y`, with
  the real output shown.
- A failed install reports the failing package and leaves the system usable.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 40 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
