---
name: lumos-media
description: VLC playback plus camera viewfinder and camera/mic support.
license: MIT
metadata:
  lumos_module: 18
  default: off
  owns_process: yes
---

# Media

VLC playback plus camera viewfinder and camera/mic support.

## How to use it

- Play with `vlc --started-from-file <path>`; keep the last position in
  `~/.lumos/media.json` for resume.
- Camera viewfinder uses `cheese` or `mpv /dev/video0`.
- Detect missing codecs and say which package (`ubuntu-restricted-extras`)
  would fix it rather than silently failing.
- Radio and Podcast playback belongs to the Radio skill, not this one.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 40 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
