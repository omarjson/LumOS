---
name: lumos-gallery
description: Photo gallery with albums, favourites and basic edits.
license: MIT
metadata:
  lumos_module: 17
  default: off
  owns_process: yes
---

# Gallery

Photo gallery with albums, favourites and basic edits.

## How to use it

- Index `~/Pictures` and any phone-synced folder into a local SQLite catalogue
  (`~/.lumos/gallery.db`); thumbnails via `gdk-pixbuf-thumbnailer`.
- Edits write a new file, never over the original.
- EXIF stays in the file; strip it only when the user asks before sharing.
- No cloud upload, no face recognition, no telemetry.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 30 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
