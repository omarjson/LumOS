---
name: lumos-cast
description: One Cast button: cast screen, window, file or audio to a TV, phone or another LumOS PC.
license: MIT
metadata:
  lumos_module: 24
  default: off
  owns_process: yes
---

# Cast

One Cast button: cast screen, window, file or audio to a TV, phone or another LumOS PC.

## How to use it

- Discover targets with avahi/mDNS, then use `ffmpeg` + `vlc` (DLNA/Chromecast)
  or a LumOS-to-LumOS stream over the local network.
- Screen and window capture via X11 (`ffmpeg -f x11grab`); audio via PulseAudio
  monitor source.
- Always show what is being cast and to which device, and stop on request.
- Nothing leaves the local network.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 30 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
