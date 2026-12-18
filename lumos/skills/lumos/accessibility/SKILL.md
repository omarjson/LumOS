---
name: lumos-accessibility
description: One panel: text to speech for any document, dyslexia-friendly font, high contrast, big text.
license: MIT
metadata:
  lumos_module: 13
  default: on
  owns_process: no
---

# Accessibility

One panel: text to speech for any document, dyslexia-friendly font, high contrast, big text.

## How to use it

- Apply with `xfconf-query` (`/Gtk/FontName`, `/Net/ThemeName`, Xfce accessibility
  keys) and record the previous values so one click restores them.
- Text to speech for a document uses Piper; read the selected text or the file.
- Dyslexia-friendly font: OpenDyslexic if installed, else a wide sans fallback,
  and say which one was applied.
- High contrast and big text must survive logout: write them to the user's
  xfconf, not just the running session.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
