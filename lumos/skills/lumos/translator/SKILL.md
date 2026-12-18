---
name: lumos-translator
description: System-wide translate: selected text, right-click, live dictation, whole documents.
license: MIT
metadata:
  lumos_module: 11
  default: on
  owns_process: no
---

# Translator

System-wide translate: selected text, right-click, live dictation, whole documents.

## How to use it

- Right-click action: a Thunar/Xfce custom action plus a `xclip` selection
  watcher, both calling this skill.
- Offline quick translation uses the local model; whole-document translation is
  a background job with a progress notification.
- Preserve formatting for documents; never overwrite the original file, write
  `<name>.<lang>.txt` next to it.
- Detect the source language and say which language you assumed.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
