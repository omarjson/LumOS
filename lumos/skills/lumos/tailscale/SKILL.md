---
name: lumos-tailscale
description: Tailscale from the Store, for remote access and Code Battle across machines.
license: MIT
metadata:
  lumos_module: 22
  default: on
  owns_process: no
---

# Tailscale

Tailscale from the Store, for remote access and Code Battle across machines.

## How to use it

- Install from the Store (`tailscale` package or the official apt repo), then
  `tailscale up` opens a login URL; show it and time out instead of hanging.
- Status from `tailscale status --json`; never print auth keys to the screen.
- Needed for Code Battle over the internet; on the same Wi-Fi, Code Battle uses
  the local network instead.
- Uninstalling or logging out can cut remote access: warn before doing it.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
