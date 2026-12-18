---
name: lumos-exam-mode
description: Locks distracting apps for a set time; only Notes, Docs and Calculator stay.
license: MIT
metadata:
  lumos_module: 7
  default: on
  owns_process: no
---

# Exam Mode

Locks distracting apps for a set time; only Notes, Docs and Calculator stay.

## How to use it

- Guardian sets the allowed list and the maximum duration; a Learner can start
  a session inside that limit.
- Implement with a temporary policy: `xfconf` autostart removal is not enough,
  so hide launchers (`~/.local/share/applications` overrides) and stop the
  distracting processes, recording the previous state for restore.
- Always restore on unlock, on crash and on reboot: the restore list lives in
  `~/.lumos/exam/session.json`.
- Never lock the terminal, Settings or the Repair surface.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
