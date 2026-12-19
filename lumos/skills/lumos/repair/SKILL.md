---
name: lumos-repair
description: Self-diagnosis: Hermes Doctor, LumOS Health Guard, fan/storage/driver checks, AI fixes with approval.
license: MIT
metadata:
  lumos_module: 28
  default: off
  owns_process: yes
---

# Repair Mode

Self-diagnosis: Hermes Doctor, LumOS Health Guard, fan/storage/driver checks, AI fixes with approval.

## How to use it

- Run `hermes doctor` and show its real output, coloured green/yellow/red.
- Health Guard checks disk (`df`), memory (`free`), temperatures
  (`sensors`), failed units (`systemctl --failed`) and the graphics driver
  (`glxinfo -B`, `lspci -k | grep -A3 VGA`).
- Every proposed fix is a command the Guardian approves before it runs. No
  automatic destructive repair, no automatic reboot.
- Log the whole session to `~/.lumos/repair.log` so it can be shared.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 20 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
