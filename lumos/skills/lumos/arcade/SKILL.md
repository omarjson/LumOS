---
name: lumos-arcade
description: Code Battle board plus offline classics: chess, solitaire and a typing drill.
license: MIT
metadata:
  lumos_module: 34
  default: off
  owns_process: yes
---

# Arcade

Code Battle board plus offline classics: chess, solitaire and a typing drill.

## How to use it

- Code Battle: Host creates a room code; Join takes one. Same Wi-Fi by default,
  Tailscale when the players are apart. Offline scoreboard on the host, optional
  sync later.
- AI help gives hints and a Wikipedia/offline-wiki lookup, never the full answer.
- Classics run offline, local only: no ads, no accounts, no reward economy.
- Playful Mode off hides the whole surface; the packages stay installed.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 60 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
