---
name: lumos-tasks
description: Buddy breaks a big task into small steps, with reminders, per Learner.
license: MIT
metadata:
  lumos_module: 3
  default: off
  owns_process: yes
---

# Tasks

Buddy breaks a big task into small steps, with reminders, per Learner.

## How to use it

- Break a request into 3-7 concrete steps the Learner can start today.
- Store tasks in `~/.lumos/tasks/<learner>.json` with `id`, `title`, `due`, `done`.
- Reminders go through the gateway when it is running, else a desktop
  notification via `notify-send`.
- Per Learner isolation: never read another Learner's task file.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 20 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
