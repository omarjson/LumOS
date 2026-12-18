---
name: lumos-split-learn
description: Up to six panes, movable and resizable, with saved presets (Study, Code, Watch+Note, Read+Write).
license: MIT
metadata:
  lumos_module: 5
  default: on
  owns_process: no
---

# Split Learn

Up to six panes, movable and resizable, with saved presets (Study, Code, Watch+Note, Read+Write).

## How to use it

- Use Xfce tiling plus `wmctrl`/`xdotool` to place windows; presets are saved in
  `~/.lumos/split/<preset>.json` as workspace, geometry and command per pane.
- Presets: Study (wiki + notes), Code (editor + terminal), Watch + Note (video +
  notes), Read + Write (reader + editor).
- Pane count 2, 4 or 6. Fullscreen per pane, fill current workspace on request.
- If a preset app is not installed, open the closest installed one and say so.
- This skill owns no process, so toggling it off frees no RAM.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
