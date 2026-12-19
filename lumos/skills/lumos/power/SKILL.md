---
name: lumos-power
description: Low Power, Balanced and High Power profiles for low-RAM computers.
license: MIT
metadata:
  lumos_module: 29
  default: off
  owns_process: yes
---

# Power

Low Power, Balanced and High Power profiles for low-RAM computers.

## How to use it

- Low: local model only, gateway paused, 3 skills, plain interface, CPU governor
  `powersave`. Balanced: local, gateway on, 6 skills. High: cloud allowed,
  gateway on, all skills.
- Apply with `cpupower frequency-set -g <governor>` (or a polkit helper), stop
  or start the gateway, and write the active profile to `~/.lumos/power.json`.
- Never change the profile silently; announce it and revert on request.
- Low Power must keep the desktop responsive: do not stop the display manager.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 20 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
