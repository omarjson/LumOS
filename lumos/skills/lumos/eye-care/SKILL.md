---
name: lumos-eye-care
description: Blue light filter with a slider, sunset-to-sunrise schedule and 20 minute break reminders.
license: MIT
metadata:
  lumos_module: 12
  default: on
  owns_process: no
---

# Eye Care

Blue light filter with a slider, sunset-to-sunrise schedule and 20 minute break reminders.

## How to use it

- Warm the display with `redshift -O <kelvin>` (or `gammastep`), schedule from
  sunrise/sunset when online, fixed hours offline.
- Break reminder every 20 minutes while the session is active; it is a
  notification, not a modal dialog, so it never interrupts a lesson.
- Persist settings in `~/.lumos/eyecare.json`.
- Reset the filter on disable and on logout.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
