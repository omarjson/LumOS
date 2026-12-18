---
name: lumos-adobe-alternatives
description: Launcher for the Creative Pack: GIMP, Inkscape, Kdenlive and friends.
license: MIT
metadata:
  lumos_module: 19
  default: on
  owns_process: no
---

# Adobe Alternatives

Launcher for the Creative Pack: GIMP, Inkscape, Kdenlive and friends.

## How to use it

- Show only what is installed; offer the Store entry for the rest.
- Explain the closest equivalent for each Adobe app the user names, honestly
  about limits (for example no native Photoshop PSD editing parity).
- Open documents with the right app and report the file path.
- Never download proprietary installers.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
