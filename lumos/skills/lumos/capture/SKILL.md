---
name: lumos-capture
description: Circle to Search / Circle to Ask: screenshot, annotate, Buddy explains it.
license: MIT
metadata:
  lumos_module: 8
  default: off
  owns_process: yes
---

# Capture

Circle to Search / Circle to Ask: screenshot, annotate, Buddy explains it.

## How to use it

- Screenshot with `xfce4-screenshooter -f -s <path>` or `import -window root`.
- Draw the circle/region, crop it, and hand the image to the multimodal local
  model (Qwen 3.5 is multimodal) or to the cloud model if the user allows it.
- Use the Hermes computer-use-linux MCP for AT-SPI and X11 input when the user
  wants Buddy to act, not just explain.
- Explain first, act only after an explicit yes.
- Offline: local model only; never upload a screenshot without consent.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 30 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
