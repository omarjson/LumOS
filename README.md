# LumOS v1

A calm Xubuntu 24.04 LTS desktop that runs its own AI: a ten-screen Setup
Wizard, Guardian and Learner profiles, 35 Hermes skills, and a local model for
offline work. It is built for ordinary x86-64 computers: 2 GB of RAM and no
special hardware. The Setup Wizard and Control Center are plain GTK 3 screens
that fit next to the Xfce desktop, without glass effects or wallpaper layers.

- **Base:** Xubuntu 24.04.3 LTS (Xfce), updatable until 31 May 2029 with `apt`.
- **Brain:** [Hermes Agent](https://github.com/nousresearch/hermes-agent) (MIT),
  installed per user - never forked, never rebranded. `hermes update`,
  `hermes doctor` and `hermes gateway` stay Hermes.
- **Models:** Qwen 3.5 0.8B Q4_K_M locally through Ollama, CPU-only, short
  keep-alive; any cloud provider through Hermes when you allow it.
- **Size:** 4.2 GB, the ISO carries the OS and the LumOS layer only. The agent,
  the runtime and the weights are installed over the network on first run, so the
  image only changes when the OS or this layer changes.
- **Modes:** the same image boots to the Xfce desktop, or headless to a console
  with `sshd` and the Hermes gateway - for a mini PC, a server or a laptop with
  a broken screen. One command switches between them.
- **Autopilot:** nightly `apt` and `hermes update`, plus a local learning pass
  that turns the day's Journal and notes into a digest for the next session.
- **Control Center:** one small window for status, mode, autopilot, first-run
  downloads and the learning digests.

The build spec is [`LumOS-AI-Agent-Prompt.md`](LumOS-AI-Agent-Prompt.md); the
pipeline is described in [`README-BUILD.md`](README-BUILD.md).

## Install

The image is built by GitHub Actions and ships split, because GitHub rejects
release assets of 2 GiB or more.

1. **Download** every part of `LumOS-v1-FULL.iso` from the
   [Releases](../../releases) page (or from the run's `lumos-v1-iso-parts`
   artifact), plus `SHA256SUMS` and `JOIN.txt`.
2. **Rejoin** the parts - they are numbered, so glob order is the right order:

   ```bash
   cat LumOS-v1-FULL.iso.part-* > LumOS-v1-FULL.iso
   sha256sum -c SHA256SUMS
   ```

   On Windows use 7-Zip: select every `.part-01`, `.part-02`, ... file,
   **Extract** into one folder, then rename the result to `LumOS-v1-FULL.iso`.

3. **Flash** the *rejoined* ISO to a USB stick (Balena Etcher, Rufus in DD mode,
   or `sudo dd if=LumOS-v1-FULL.iso of=/dev/sdX bs=4M status=progress oflag=sync`).
4. **Boot** the stick and install LumOS with the Xubuntu installer on the live
   desktop.
5. **Reboot into the installed system.** The Setup Wizard starts on its own:
   language and accessibility, Wi-Fi, Guardian and Learner profiles, the Hermes
   brain, the gateway, the model, skills, appearance, backup and privacy, then
   finish. It saves after every screen, so a reboot resumes where you stopped,
   and every step can be skipped. Afterwards the Control Center is in the menu
   and on the dock for status, updates, learning and headless mode.

Expect setup to take about ten minutes, plus the downloads below. The desktop
uses compressed RAM swap (zram) automatically when memory gets tight.

## First run downloads

Nothing below is baked into the ISO: the wizard installs each piece through
`lumos-install-hermes` (root, via pkexec) and records what it fetched in
`/var/lib/lumos/install.json`.

| Piece | Pinned to | Download | Installed by |
| --- | --- | --- | --- |
| Hermes (official installer, browser support skipped) | `v0.23.6` + installer SHA256 | ~2 GB | Setup Wizard, screen "Hermes brain" |
| Ollama (release tarball, CPU runners only) | `0.40.19` + SHA256 | ~1.5 GB (about 0.4 GB on disk after the GPU prune) | Setup Wizard, same screen |
| Qwen 3.5 0.8B Q4_K_M | the model tag | ~0.53 GB | Setup Wizard, screen "Pick your brain" |

All three are optional, skippable and retryable; the desktop works without them.

First-run downloads are built for a computer on a slow connection:

- **Pinned, not "latest".** Every installer is a fixed version with an expected
  byte size and SHA256 in the image. The download is checked before anything
  runs as root; a mismatch is refused and nothing is executed. Bumping a pin is
  a one-line change and the build refuses to ship a pin that no longer resolves.
- **Resumable.** A partial download is kept in `/var/lib/lumos/downloads/`, and
  pressing install again continues it instead of starting the 1.5 GB over.
  Hermes' own installer keeps its checkout, so its rerun continues the build.
- **Preflight.** Free disk space and a reachable download host are checked
  before the first byte, so a full disk or no Wi-Fi is a sentence, not a stall.
- **Pending, not forgotten.** An interrupted component is queued in
  `/var/lib/lumos/pending`, retried at the next boot by
  `lumos-install-resume.service`, and shown in the wizard with a
  **Resume download** button. After three failed boots it stops retrying and
  says so instead of looping.

Without a connection the path is a file: the build's `lumos-hermes-bundle`
artifact carries `hermes-skel.tar.zst`, and the wizard's **Install from file...**
button takes it from a USB stick. The bundle holds the agent tree plus a
`bin/hermes` launcher, with the installer's absolute paths rebased to
`/opt/lumos/hermes-skel` (the fixed place the installer unpacks it); the build
fails if anything in the tree still points at the directory it was built in.
`lumos-install-hermes` checks the `.sha256` beside it, strips the archive's
top-level directory and refuses a copy that does not match.
`bash scripts/test-hermes-bundle.sh` builds one with the CI fixture installer,
with no network and no 2 GB download, and runs it at `/opt/lumos/hermes-skel`
when it has the rights to.

## Updating

```bash
sudo apt update && sudo apt upgrade -y    # OS and security patches
hermes update                             # the agent, whenever you like
hermes doctor                             # its health check
ollama pull <model>                       # a different or newer local model
```

That is the whole point of the split: Ubuntu updates the machine, Hermes updates
itself, and a new LumOS ISO is only needed for a new base or a new version of
this layer.

## Autopilot, headless and the Control Center

**LumOS Control Center** is in the applications menu and on the dock. It reads
only local files; every change goes through `pkexec` and asks for authorization:

| Tab | What it does |
| --- | --- |
| Status | host, RAM, disk, address, first-run record and pins, pending downloads, mode |
| Autopilot | auto-update and auto-learning switches, interval, update/learn now |
| Headless | switch boot mode, show SSH and gateway access details |
| Learn | the nightly digests, the queue state, observation count and a small offline reference |

The window is laid out for 1024x600 screens: headline cards and
detail rows sit side by side instead of stacking past the footer, and the pages
that fit are meant to fit without scrolling.

**Autopilot** is `lumos-autopilot.timer`, nightly at 03:30 with a random delay
and `Persistent=true` (a machine that was off runs the pass once at the next
boot):

- `apt update && apt upgrade`, then `hermes update` for every provisioned
  profile. Time-boxed and logged to `/var/log/lumos/autopilot.log`; a network
  failure is recorded, not retried in a loop.
- A learning pass that reads only the last day of each profile's own Journal,
  notes, voice notes and tasks, writes a deduplicated digest and a next-session
  queue to `~/.lumos/learning/`, and records keyword observations. Nothing is
  uploaded and no memory is invented. State is in
  `/var/lib/lumos/autopilot.json`.
- The queue is actually consumed: the pass registers
  `/usr/local/lib/lumos/lumos-learning-hook` as a `pre_llm_call` shell hook in
  that profile's `~/.hermes/config.yaml` (with `hooks_auto_accept: true`, and
  validated with `hermes hooks list` before the edit is kept). On the first turn
  of the next session the hook injects the queue and its digest as context, then
  moves the queue to `delivered-<timestamp>.md` and logs it in
  `delivered.jsonl`, so it is handed over once and not on every turn. The Learn
  tab shows whether the queue is waiting or has been delivered.

Both jobs are on by default and can be switched off in the Control Center or with
`lumos-autopilot set update off` / `set learn off`. The hook and the queue are
tested end to end by `bash scripts/test-learning-queue.sh`.

**Headless** is for a general-purpose low-power box that lives without a screen:

```bash
sudo lumos-mode headless      # multi-user.target, sshd, gateway; next boot
sudo lumos-mode status        # mode, target, sshd, address, gateway
sudo lumos-mode desktop       # back to Xfce; nothing was uninstalled
```

At boot, `lumos-headless.service` prints the address, SSH hint and gateway state
on the console, saves them to `/var/lib/lumos/headless.state`, and starts the
Hermes gateway for each profile. `--now` applies the switch immediately (it
closes the current desktop session). SSH is never enabled on a desktop install.

A small offline data pack ships in `/usr/share/lumos/data/`: keyboard and repair
reference tips for the Control Center's Learn tab, and a starter station list for
Radio. Both are JSON and cost a few kilobytes.

## Screenshots

Every build runs the Setup Wizard for real in a 2 GB QEMU guest, drives all ten
screens, captures each one at 1024x600 and reboots the guest to prove setup
resumes on the right screen. These are from that run, not a mockup:

| | |
| --- | --- |
| ![Welcome](docs/screenshots/wizard-screen-00.png) | ![Wi-Fi and updates](docs/screenshots/wizard-screen-01.png) |
| ![Profiles](docs/screenshots/wizard-screen-02.png) | ![Hermes brain](docs/screenshots/wizard-screen-03.png) |
| ![Pick your brain](docs/screenshots/wizard-screen-05.png) | ![Playful and appearance](docs/screenshots/wizard-screen-07.png) |

![Dark mode](docs/screenshots/wizard-dark-00.png)

The rest, including the summary screen and the dark pass, are in
[`docs/screenshots/`](docs/screenshots) and in the **lumos-wizard-selftest**
artifact of every [Actions run](../../actions/workflows/build-lumos.yml).

The same guest run opens the Control Center on the image's own GTK theme (Yaru on
the current Xubuntu image) and captures its four tabs at 1024x600:

| | |
| --- | --- |
| ![Control Center status](docs/screenshots/control-center-0-status.png) | ![Control Center autopilot](docs/screenshots/control-center-1-autopilot.png) |
| ![Control Center headless](docs/screenshots/control-center-2-headless.png) | ![Control Center learn](docs/screenshots/control-center-3-learn.png) |

The layout is checked on the real theme and on 2 GB of RAM, where `lumos-zram`
adds compressed swap (`LUMOS_ZRAM=ok` in the guest log).

## Skills and idle RAM

All 36 skills stay in `/opt/lumos/skills/lumos/` and on the wizard's Skills
screen. The default set is the 16 prompt-only skills that own no process; the
heavy skills that run a process start off, and each one is a single switch away:
Buddy, Brief, Tasks, Butler, Capture, Voice Notes, Phone as Webcam, Gallery,
Media, Phone Connection, Cast, Repair, Power, Fan Controls and Store, plus the
four Playful skills (Garden, Dreams, Arcade and Radio).

With those defaults the wizard's own estimate is 0 MB at idle, against 485 MB
when every process-owning skill started on (the local model is unloaded in both
figures, and the numbers are estimates, not measurements). The background
helpers do not add an idle process: the autopilot timer waits inside systemd,
the setup and resume units are one-shot, the headless unit is inert on a
desktop, the learning hook runs only inside a Hermes turn, and zram only stores
pages that get swapped.

## Requirements

| | |
| --- | --- |
| CPU | x86-64, dual-core; inference stays on the CPU runner, no AVX or GPU needed |
| RAM | 2 GB minimum, tested by the CI build on a 2 GB virtual machine; idle target 600-700 MB with the model unloaded; zram swap enabled automatically |
| Disk | 25 GB free for the install, plus about 4 GB on first run for Hermes, Ollama and the weights |
| Display | 1024x600 or larger - both windows are designed and tested at that size |
| Network | Optional. Setup finishes offline; the agent, runtime and model download later |

## Repository layout

| Path | What it is |
| --- | --- |
| `lumos/wizard/` | the ten-screen GTK 3 Setup Wizard and its first-boot helpers |
| `lumos/installer/` | `lumos-install-hermes`: first-run install of Hermes, Ollama and the model |
| `lumos/system/` | `lumos-mode` (desktop/headless), the headless session helper, `lumos-autopilot` and `lumos-zram` (compressed RAM swap) |
| `lumos/control-center/` | the GTK 3 Control Center |
| `lumos/data/` | small offline data packs (reference tips, radio stations) |
| `lumos/skills/lumos/` | 35 Hermes skills, one per Section 8 module |
| `lumos/configs/` | plain UI stylesheet, systemd units and timer, polkit action, plank dock, xfconf |
| `lumos/wallpapers/` | six abstract wallpapers, three dark and three light |
| `lumos/test/` | CI-only wizard selftest harness and its installer fixture |
| `scripts/build-lumos.sh` | remasters the pinned Xubuntu ISO into `LumOS-v1-FULL.iso` |
| `scripts/build-hermes-bundle.sh` | builds the offline `hermes-skel.tar.zst` bundle |
| `.github/workflows/build-lumos.yml` | build, QEMU smoke test, wizard test, split, release |
| `LumOS-AI-Agent-Prompt.md` | the v1 spec these files implement |
| `README-BUILD.md` | how the pipeline works, how to trigger it, how to rejoin parts |

## Building it yourself

Every release image is built by GitHub Actions (push to `main`, manual dispatch,
or a `v1.0` tag). To iterate on the layer, see
[`README-BUILD.md`](README-BUILD.md) - the build needs root, network access during
the chroot, a verified base ISO and about 25 GB of scratch space.

## License

MIT, matching Hermes Agent. LumOS is not affiliated with Canonical or Nous
Research.
