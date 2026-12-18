---
name: lumos-notes
description: Notes app plus Obsidian, part of the Learn Pack.
license: MIT
metadata:
  lumos_module: 16
  default: on
  owns_process: no
---

# Notes

Notes app plus Obsidian, part of the Learn Pack.

## How to use it

- Notes live in `~/Documents/LumOS Notes/` as Markdown, one file per note.
- Obsidian opens the same folder as a vault; never create a second vault.
- Search notes with `rg` and quote the matching lines.
- Journal entries stay in `~/.lumos/journal`, not in the notes folder.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
