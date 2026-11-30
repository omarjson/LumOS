---
name: lumos-fan-controls
description: Fan profiles (manual/auto) for laptops that expose a fan interface.
license: MIT
metadata:
  lumos_module: 30
  default: on
  owns_process: yes
---

# Fan Controls

Fan profiles (manual/auto) for laptops that expose a fan interface.

## How to use it

- Detect what the hardware actually offers (`thinkpad_acpi`, `dell-smm-hwmon`,
  `asus-wmi`); on a dv6 there is usually no fan interface, so say that plainly
  instead of pretending to control it.
- Where a PWM interface exists, write to `/sys/class/hwmon/*/pwm*` through a
  polkit helper and restore `auto` on disable.
- Watch temperatures while a manual setting is active and fall back to auto
  above 85 C.
- Never disable thermal protection.

## Toggle behaviour

Recommended on on a 3 GB laptop. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 10 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
