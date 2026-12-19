---
name: lumos-brief
description: A 30 second morning brief: weather, calendar, learning, one important notification.
license: MIT
metadata:
  lumos_module: 2
  default: off
  owns_process: yes
---

# Brief

A 30 second morning brief: weather, calendar, learning, one important notification.

## How to use it

- Trigger on first login of the day, or `brief now`.
- Gather: `hermes calendar today`, weather (online only), today's Tasks, one
  notification the user actually needs. Skip noise.
- Read the brief aloud with Piper if voice is on; keep it under 30 seconds.
- Offline: still run with learning and tasks, and say weather is unavailable.
- Never invent a calendar entry or a notification.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 40 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
