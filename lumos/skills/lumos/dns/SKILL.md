---
name: lumos-dns
description: DNS settings panel: automatic, a privacy resolver, or a custom server.
license: MIT
metadata:
  lumos_module: 21
  default: on
  owns_process: no
---

# DNS

DNS settings panel: automatic, a privacy resolver, or a custom server.

## How to use it

- Read the current setting with `resolvectl status`; write with
  `resolvectl dns <link> <servers>` and persist in NetworkManager
  (`nmcli connection modify ... ipv4.dns`).
- Offer at least: automatic (DHCP), Cloudflare, Quad9, custom.
- Test resolution after changing it and roll back automatically on failure.
- Explain that a DNS change does not hide traffic from the network.

## Toggle behaviour

Recommended on for a low-RAM computer. Turning the skill off removes it from the prompt index and hides
its surface; it is never uninstalled. It owns no process, so turning it off frees no RAM.

## Guardian

Anything that installs software, shares a file off the device, changes a system
setting or spends cloud credits needs Guardian approval first. Log the decision
with the action, and report what actually happened.
