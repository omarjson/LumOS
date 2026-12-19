---
name: lumos-voice-notes
description: Hold the mic, talk, and Buddy turns it into a clean note in the Journal.
license: MIT
metadata:
  lumos_module: 9
  default: off
  owns_process: yes
---

# Voice Notes

Hold the mic, talk, and Buddy turns it into a clean note in the Journal.

## How to use it

- Record with `arecord -f cd`, stop on release, transcribe locally (whisper.cpp
  or the local model's audio path) and summarise into 3-6 lines.
- Append to `~/.lumos/journal/<date>.md` with a timestamp and the Learner name.
- Clean the text (punctuation, filler) but never invent content.
- If transcription is unavailable, keep the audio path and say transcription
  failed instead of writing a guessed note.

## Toggle behaviour

Recommended off for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns a process, so turning it off also frees roughly 40 MB.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
