---
name: lumos-file-tools
description: Analyse and optimise files, compress and uncompress, rename in bulk, find duplicates.
license: MIT
metadata:
  lumos_module: 15
  default: on
  owns_process: no
---

# File Tools

Analyse and optimise files, compress and uncompress, rename in bulk, find duplicates.

## How to use it

- Analyse: `du`, `file`, `identify`; report the largest files and what they are.
- Compress with the format the user asked for; never re-encode media unless the
  user asked for it, and keep the original unless they agree to replace it.
- Duplicate finder hashes with `sha256sum` and reports groups; deletion needs a
  confirmation listing every path.
- Bulk rename uses a preview table before applying.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
