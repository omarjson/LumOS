---
name: lumos-deskdive
description: Desktop control agent: capture the screen, move the cursor, click and type, with Buddy explaining what it did.
license: MIT
metadata:
  lumos_module: 36
  default: off
  owns_process: yes
---

# DeskDive

Desktop control agent: capture the screen, move the cursor, click and type, with Buddy explaining what it did. Extends the Capture skill with cursor and input control.

## How to use it

- Use DeskDive for tasks that need Buddy to act on the desktop, not just explain a screenshot.
- Capture first, then move the cursor, click or type only after an explicit yes.
- Prefer the Hermes computer-use-linux MCP for AT-SPI and X11 input when available; fall back to DeskDive for its fast capture path.
- Explain first, act only after an explicit yes.
- Offline: local model only; never upload a screenshot without consent.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 20 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
---