---
name: lumos-phone-webcam
description: Use an Android or iPhone camera and mic as the laptop webcam, over USB or Wi-Fi.
license: MIT
metadata:
  lumos_module: 14
  default: off
  owns_process: yes
---

# Phone as Webcam

Use an Android or iPhone camera and mic as the laptop webcam, over USB or Wi-Fi.

## How to use it

- Android: `scrcpy --video-source=camera` or a v4l2 loopback device.
- iPhone: Continuity Camera is not available on Linux; use a browser-based
  capture page plus a v4l2 loopback sink, and say the quality is limited.
- Expose the result as `/dev/video10` with `modprobe v4l2loopback`.
- Test that a real app (Cheese) sees the device before declaring success.
- Offline only: never route video through a cloud service.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 25 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
