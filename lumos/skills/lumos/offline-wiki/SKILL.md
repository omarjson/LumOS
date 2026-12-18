---
name: lumos-offline-wiki
description: Offline Wikipedia search with Buddy explaining the result, no internet needed.
license: MIT
metadata:
  lumos_module: 6
  default: on
  owns_process: no
---

# Offline Wiki

Offline Wikipedia search with Buddy explaining the result, no internet needed.

## How to use it

- Search the local Kiwix archive first: `kiwix-search "<query>"` or the ZIM file
  in `/usr/share/kiwix` / `~/.lumos/wiki`.
- If no archive is installed, say so and offer to add one from the Store; do not
  pretend to have offline Wikipedia.
- Explain the result in plain language, cite the article title.
- Online fallback only when the user allows it.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
