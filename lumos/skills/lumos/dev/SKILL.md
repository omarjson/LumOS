---
name: lumos-dev
description: Dev Pack: VS Code, coding agents, OpenCode, Antigravity and other IDEs.
license: MIT
metadata:
  lumos_module: 20
  default: on
  owns_process: no
---

# Dev

Dev Pack: VS Code, coding agents, OpenCode, Antigravity and other IDEs.

## How to use it

- Open a project with the installed editor; detect the language and offer the
  matching linter/test command.
- Coding agents run locally against the local model, or the cloud model when the
  user allows cloud calls.
- Never commit, push or change git history without an explicit instruction.
- Report command output as it happened; do not summarise a failure as success.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
