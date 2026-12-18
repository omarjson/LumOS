---
name: lumos-garden
description: A calm habit garden: one plant per completed task or reading session, visual only.
license: MIT
metadata:
  lumos_module: 32
  default: off
  owns_process: no
---

# Garden

A calm habit garden: one plant per completed task or reading session, visual only.

## How to use it

- Plants live in `~/.lumos/garden.json`; growth is visual only. No XP, no
  scores, no leaderboards, no streak pressure (Section 7 bans gamification).
- Water a plant when a task marked done or a reading session is logged.
- Rendered by a small GTK canvas, local only, no network.
- Hidden entirely when Playful Mode is off, without uninstalling it.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
