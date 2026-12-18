---
name: lumos-vault
description: Encrypted Vault for important files, locked behind the Guardian or the owner.
license: MIT
metadata:
  lumos_module: 27
  default: on
  owns_process: no
---

# Vault

Encrypted Vault for important files, locked behind the Guardian or the owner.

## How to use it

- Encrypt with `age` (or `gpg`) into `~/.lumos/vault/`; the key file is
  `~/.lumos/vault.key` with mode 0600, or a passphrase the user enters.
- Locked vault contents are never decrypted to a temporary file that outlives
  the operation; clean up on exit.
- Losing the key loses the data: say that once, clearly, when enabling it.
- Never print key material or file contents into the chat.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
