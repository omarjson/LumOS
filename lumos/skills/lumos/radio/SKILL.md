---
name: lumos-radio
description: Local and internet radio with VLC, a small station list, a sleep timer and one favourite per Learner.
license: MIT
metadata:
  lumos_module: 35
  default: off
  owns_process: yes
---

# Radio

The starter station list ships in `/usr/share/lumos/data/radio-stations.json`
(local files and public streams, with genre and URL). Read it instead of
inventing stations, and report a stream that fails rather than hanging.

Local and internet radio with VLC, a small station list, a sleep timer and one favourite per Learner.

## How to use it

- Stations in `~/.lumos/radio.json`; play with `vlc` or `mpv` in the background.
- Local files work offline; internet stations need a connection and are marked.
- Sleep timer stops playback after N minutes and fades the last 20 seconds.
- One favourite per Learner, isolated per profile.
- No recording of streams.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 50 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
