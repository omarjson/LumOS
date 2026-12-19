# Building LumOS v1

LumOS v1 is built by GitHub Actions, never by hand, and shipped as a split ISO
that you rejoin before flashing. This document covers the pipeline, how to
trigger it, how to get the image and how to rejoin it.

Files involved:

| Path | Role |
| --- | --- |
| `.github/workflows/build-lumos.yml` | the whole build: tools, verify, build, QEMU test, split, artifacts, release |
| `scripts/build-lumos.sh` | runs as root inside the runner: remaster the Xubuntu live ISO into `LumOS-v1-FULL.iso` |
| `LumOS-AI-Agent-Prompt.md` | the spec these files implement (Section 12 is the workflow contract) |
| `BUILD-LOG.txt` | written by the build script and uploaded with every run |

## The LumOS layer (`lumos/`)

The image is only LumOS because this directory is baked into `/opt/lumos`. The
build now treats it as required: a missing file fails the build instead of
shipping empty placeholders.

| Path | What it is | Where it ships |
| --- | --- | --- |
| `lumos/wizard/lumos-setup-wizard.py` | the ten-screen GTK 3 Setup Wizard (Section 11) | `/usr/local/bin/lumos-setup-wizard` |
| `lumos/wizard/lumos-first-boot` | one-shot root preparation for the wizard | `/usr/local/lib/lumos/lumos-first-boot` |
| `lumos/wizard/lumos-provision-user` | creates a Guardian/Learner account and its own Hermes home | `/usr/local/lib/lumos/lumos-provision-user` |
| `lumos/installer/lumos-install-hermes` | installs (and re-installs) Hermes, Ollama and the local model on first run; root, through pkexec | `/usr/local/lib/lumos/lumos-install-hermes` |
| `lumos/system/lumos-mode` | switches between the desktop and a headless boot (multi-user.target, sshd, gateway) | `/usr/local/bin/lumos-mode` |
| `lumos/system/lumos-headless` | headless session: access summary on the console, gateway per profile | `/usr/local/lib/lumos/lumos-headless` |
| `lumos/system/lumos-autopilot` | nightly apt/Hermes updates and the local learning pass | `/usr/local/lib/lumos/lumos-autopilot` |
| `lumos/system/lumos-learning-hook` | `pre_llm_call` shell hook that hands the learning queue to the next Hermes session, once | `/usr/local/lib/lumos/lumos-learning-hook` |
| `lumos/control-center/lumos-control-center.py` | the GTK 3 Control Center (status, autopilot, headless, learning) | `/usr/local/bin/lumos-control-center` |
| `lumos/configs/systemd/lumos-headless.service` | headless session unit, enabled but inert until `lumos-mode headless` | `/etc/systemd/system/` |
| `lumos/configs/systemd/lumos-autopilot.{service,timer}` | the nightly autopilot pass (03:30, persistent) | `/etc/systemd/system/` |
| `lumos/data/*.json` | offline reference tips and the Radio starter station list | `/usr/share/lumos/data/` |
| `lumos/configs/systemd/lumos-setup-wizard.service` | first-boot unit, enabled in `multi-user.target` | `/etc/systemd/system/` |
| `lumos/configs/systemd/lumos-install-resume.service` | retries the installer's pending queue at boot | `/etc/systemd/system/` |
| `lumos/configs/xdg/autostart/lumos-setup-wizard.desktop` | launches the wizard in the Xfce session | `/etc/xdg/autostart/` |
| `lumos/test/lumos-wizard-selftest.sh` | CI-only guest harness that drives the ten screens under Xvfb (`--test-hooks` builds only) | `/usr/local/lib/lumos/lumos-wizard-selftest` |
| `lumos/test/fixtures/hermes-installer.sh` | CI-only stand-in Hermes installer, so the selftest proves the network install path in a guest with no network | `/usr/local/lib/lumos/test/fixtures/` |
| `lumos/configs/systemd/lumos-selftest.service` | CI-only selftest unit, inert without `lumos.selftest=1` on the kernel command line | `/etc/systemd/system/` |
| `scripts/test-hermes-bundle.sh` | host test: builds the offline bundle with the fixture installer and runs the launcher from a moved copy | n/a, CI only |
| `scripts/test-learning-queue.sh` | host test: learn pass, hook registration, one-shot delivery of the queue | n/a, CI only |
| `lumos/configs/polkit/org.lumos.provision.policy` | lets the wizard create accounts through pkexec | `/usr/share/polkit-1/actions/` |
| `lumos/skills/lumos/*/SKILL.md` | 35 Hermes skills, one per Section 8 module | `/opt/lumos/skills/lumos/`, then each user's `~/.hermes/skills/lumos/` |
| `lumos/configs/skills.json` | the toggle list, defaults and RAM estimates the wizard shows (process-owning skills default to off) | `/opt/lumos/configs/` |
| `lumos/wallpapers/*.jpg` | six abstract wallpapers, three dark and three light | `/usr/share/backgrounds/lumos/` |
| `lumos/configs/{gtk,xfconf,plank}/` | plain UI stylesheet, default Xfce backdrop, transparent dock | `/usr/share/lumos/gtk/`, `/etc/xdg/xfce4/`, copied into the user's home by the wizard |

State is per user in `~/.lumos/` (`setup-state.json`, `setup.log`,
`skills-state.json`), which is Section 3's rule that `~/.lumos` holds state and
not a second skill tree. The wizard resumes at the screen it saved, and skips
itself when it is launched from the live medium rather than an installed system.

Hermes is **not** baked into the image any more. The wizard installs a **pinned
version** on first run through `lumos-install-hermes`, which downloads the
official installer, verifies its pinned byte size and SHA256 before running it
with `--skip-browser --commit <pinned sha>`, then records the result in
`/var/lib/lumos/install.json`. Ollama and the local
weights go through the same helper. The image therefore only changes when the OS
or this layer changes, and the user gets a verified release instead of whatever
the agent's repository looked like on build day; `hermes update` moves it on
from there. `--with-hermes-bake`, `--with-ollama-bake`
and `--with-model-cache` produce the old offline-first image, and
`scripts/build-hermes-bundle.sh` publishes `hermes-skel.tar.zst` for a laptop
with no connection.

## What a run does

The nine steps below are Section 12, in order.

1. **Checkout.**
2. **Disk** - deletes hosted-runner payloads the build does not need
   (`dotnet`, Android SDK, GHC, CodeQL, boost), prunes Docker images, prints
   `df -h` and fails below 20 GB free. Peak usage is roughly 21 GB: 4.3 GB base
   ISO, 4.3 GB extracted tree (minus the old squashfs as soon as it is
   unpacked), ~8 GB unpacked rootfs, ~3.5 GB new squashfs, ~4.5 GB new ISO.
3. **Tools** - `xorriso isolinux syslinux-common syslinux-utils squashfs-tools
   genisoimage mtools dosfstools rsync wget curl git qemu-system-x86 qemu-utils
   ovmf`. `cubic` is deliberately absent: it does not exist in the Ubuntu
   archive and is GUI-only.
4. **Base ISO** - `curl -fL --retry 3` (so a 403 for a retired point release is
   a hard failure), exact byte-size check, pinned SHA256 check, then the same
   hash cross-checked against the directory's `SHA256SUMS`. The verified file is
   cached with `actions/cache` keyed on the hash.
5. **Build** - `sudo bash scripts/build-lumos.sh --base base.iso --output
   LumOS-v1-FULL.iso --serial-console`.
6. **Remaster** (inside the script) - unpack ISO, `unsquashfs`, mount
   `/proc /sys /dev /dev/pts`, `policy-rc.d` returning 101, install
   `xfce4 xfce4-goodies plank vlc cheese python3-gi gir1.2-gtk-3.0 zstd
   openssh-server` (plus `ulauncher`, which left the archive, from its official
   5.16.3 `.deb` with the archive tried first; `zstd` is what lets the first-run
   installer unpack Ollama's release tarball, and `openssh-server` is installed
   but never enabled on a desktop - only `lumos-mode headless` enables it)
   with `--no-install-recommends` (and refuse to continue if `ubuntu-desktop`
   or `gnome-shell` appears; `xfce4-polkit` is installed best-effort so the
   wizard can authenticate pkexec; with `--test-hooks`, `xvfb` joins the set),
   copy `lumos/` to `/opt/lumos/` and install
   the wizard, its unit, its autostart entry, the polkit action, the LAN
   installer, the six wallpapers, the mode/autopilot helpers, the Control Center
   and the offline data packs; enables the autopilot timer and the (inert)
   headless unit, then runs `lumos-mode status` and `lumos-autopilot status`
   inside the chroot so a broken path fails the build instead of a first boot. Hermes and Ollama are **not** installed
   here by default: the Setup Wizard fetches them on first run, or the build is
   given `--with-hermes-bake` / `--with-ollama-bake` (+ `--with-model-cache` for
   the weights), which installs the skeleton, verifies `hermes --help` /
   `hermes doctor`, sets the 30 s Ollama keep-alive and deletes Ollama's
   CUDA/ROCm/oneAPI runners (Section 4 is CPU-only). Then slim (apt autoremove, docs sans copyright, man pages, snapd/fontconfig
   caches, system Python bytecode and examples), clean apt, repack
   with `mksquashfs -comp xz -Xbcj x86 -Xdict-size 100% -no-exports
   -no-duplicates`, rewrite
   `md5sum.txt`, and rebuild with a
   `-isohybrid` volume ID `LumOS-v1-FULL`. Older bases (isolinux or
   `boot/grub/efi.img` in the tree) are rebuilt with    `xorriso -as mkisofs`;
   Xubuntu 24.04.3 keeps its boot images outside the ISO filesystem (a hidden
   El Torito EFI partition), so for those the build asks xorriso for
   `-report_el_torito as_mkisofs` and feeds those options back to
   `-as mkisofs`, which copies the MBR and EFI partition straight from the base
   ISO and keeps the BIOS/UEFI handoff identical. Every command goes to
   `BUILD-LOG.txt`. The
   24.04 base ships three layered casper images; only `casper/minimal.squashfs`
   (the install base the live session stacks on top of) is remastered, together
   with its `minimal.size` and `minimal.manifest`. A single-layer
   `casper/filesystem.squashfs` ISO is still handled.
7. **QEMU smoke test** - 2 GB RAM, 2 vCPU, `-accel kvm -cpu host` when
   `/dev/kvm` is usable (udev rule added first), otherwise `-accel tcg`, 600 s
   cap, serial log captured. The base ISO's GRUB menu lives inside the EFI boot
   image, so its kernel command line cannot be amended from the ISO tree: the
   test boots the image's own `casper/vmlinuz` + `casper/initrd` directly with
   `console=ttyS0,115200n8 systemd.show_status=1` (no `quiet splash`, so target
   transitions reach the serial log) and the ISO attached as the live medium, and a
   `xorriso -report_el_torito` check confirms the rebuild kept the base ISO's
   boot equipment. Fails when the guest never reaches `graphical.target`; fails
   when `lightdm` never starts under KVM and only warns under TCG (PAM session
   lines go to `/var/log/auth.log`, not the console, so a logged-in desktop
   cannot be asserted from serial). ANSI codes are stripped before matching.
   The serial log is uploaded on success *and* failure. Real UEFI firmware
   handoff is not exercised by CI.

   A second step then boots the image again for the **Setup Wizard test**, so
   the wizard is exercised and not merely "the unit is enabled". See below.
8. **Split** - `SHA256SUMS` for the whole ISO, `split -b 1900M -d
   --numeric-suffixes=1 -a 2`, a per-part size guard against the 2 GiB limit,
   and `JOIN.txt` with the join command, hashes and flashing note. Parts,
   `SHA256SUMS`, `JOIN.txt` and `BUILD-LOG.txt` are uploaded as artifacts.
9. **Release** - on a `v1.0` tag or a published release, `gh release` gets the
   parts plus `SHA256SUMS` and `JOIN.txt`. The whole ISO is never attached: it
   is over GitHub's 2 GiB per-file limit.

## The Setup Wizard and Control Center test

Section 11 is ten GTK screens, and until now CI could only assert that the
autostart unit was enabled. The wizard test boots the built image a second time
with `lumos.selftest=1` on the kernel command line and a scratch 512 MiB ext4
disk attached as `/dev/vda` (label `lumos-selftest`).

Inside the guest, `lumos-selftest.service` (installed only with `--test-hooks`,
and gated on that kernel argument so it is inert on a real boot) starts a
private Xvfb display at `:77` and runs the real
`/usr/local/bin/lumos-setup-wizard` in `--selftest` mode:

1. **Phase 1** renders screens 0-4, captures each to a PNG, checks the page
title and the `Step N of 9` label against the expected screen, saves state and
leaves the wizard on screen 5, then reboots the guest.
2. **Phase 2** runs after a real reboot. It asserts the wizard resumed on screen
5 (not screen 0), then renders and captures screens 5-9.

The screenshots and `selftest-report.txt` live on the attached disk, so they
survive the reboot; the CI job mounts the disk image afterwards, asserts
`WIZARD_SELFTEST_RESUME=ok from=5` and that all ten screens reported `ok=yes`,
and uploads the PNGs as the **lumos-wizard-selftest** artifact. A screen that
fails to build (the wizard would show "This step could not be shown") or that
renders blank fails the build. Every capture is taken at **1024x600** (a common
small panel size) and is checked for a minimum number of distinct colours, so a
stylesheet that silently fails to load fails the build instead of shipping an
unstyled wizard. One extra dark-theme pass captures screens 0 and 5 as
`wizard-dark-*.png`. The guest runs on **2048 MB**, so the wizard and the
Control Center must render inside 2 GB of RAM. The same guest records whether
`lumos-zram` set up compressed RAM swap (`LUMOS_ZRAM=ok` on the serial log);
the smoke test also boots the live desktop on 2048 MB.

On the same Xvfb display, phase 2 then runs
`/usr/local/bin/lumos-control-center --selftest`. Unlike the wizard, which
paints itself entirely from LumOS's stylesheet, the Control Center's notebook
tabs, buttons and scrollbars come from the desktop theme, so the harness picks
the image's own GTK theme and reports its name as
`WIZARD_SELFTEST_CC_THEME` (the current Xubuntu 24.04.3 image ships Yaru). It
opens the real window at
1024x600, walks the four tabs and captures each as
`control-center-<n>-<tab>.png`, checking the tab label, the page title, the
PNG size and the number of distinct colours, and that Status, Autopilot and
Headless do not need to scroll (Learn is a long offline reference and is
allowed to). `control-center-report.txt` records the theme, whether the
stylesheet loaded and one `CC_SELFTEST_TAB=` line per tab; the job fails on a
theme-less or sliced layout and uploads the PNGs with the wizard screenshots.

Phase 2 also runs the real `lumos-install-hermes` against the local fixture the
build installs with `--test-hooks` (`/etc/lumos/install.conf` points it at
`file:///usr/local/lib/lumos/test/fixtures/hermes-installer.sh`, with the
fixture's own size and SHA256 written in at build time). Three properties are
asserted on a guest with no network:

1. `WIZARD_SELFTEST_PINS=ok` - the fixture with a deliberately wrong pinned hash
   is refused, the installer never runs, and the component is queued.
2. `WIZARD_SELFTEST_PREFLIGHT=ok` - `--preflight` with
   `LUMOS_MIN_FREE_MB=99999999` fails before any download and reports
   "Not enough disk space".
3. `WIZARD_SELFTEST_RESUME=ok` - `--resume` (the mode both the boot unit and the
   wizard's **Resume download** button use) installs from the queue, clears
   `/var/lib/lumos/pending`, and leaves `"installer_verified": true` in
   `install.json`.

The job asserts all three plus `WIZARD_SELFTEST_INSTALLER=ok`. The real 2 GB
Hermes download, a reboot in the middle of it, and the 1.5 GB Ollama tarball are
out of CI's reach; the resume logic around them is what these tests cover. This exercises the real wizard binary and the
real assets (skills manifest, wallpapers, CSS) from the built squashfs. It does
not log in to a desktop session, so it does not test the XDG autostart path
itself - that stays covered by the enabled-unit assertion in the smoke test.

## First run: what the image downloads

The ISO carries Xubuntu, the desktop layer and the LumOS layer. These arrive the
first time the Setup Wizard runs, all through `lumos-install-hermes` (root, via
pkexec, progress in `/var/lib/lumos/install.status`):

| Component | Pinned to | Download | Where |
| --- | --- | --- | --- |
| Hermes (official installer, `--skip-browser`) | `v0.23.6`, installer SHA256 | ~2 GB | `hermes-agent.nousresearch.com/install.sh` |
| Ollama (release tarball, GPU runners pruned) | `0.40.19`, tarball SHA256 | ~1.5 GB | `github.com/ollama/ollama/releases/.../ollama-linux-amd64.tar.zst` |
| Qwen 3.5 0.8B Q4_K_M weights | model tag | ~0.53 GB | `hf.co/unsloth/Qwen3.5-0.8B-GGUF` |

Every one of them is optional and skippable: setup finishes offline, the desktop
works, and Hermes can be added later from the same screen or from Settings. Every
one of them stays updatable afterwards with `hermes update`, `apt`, or a new
`ollama pull`.

### Pins, preflight and resumable downloads

A first run that pulls ~4 GB is a first run that gets interrupted, so the
installer is built around that:

- **Pins** are at the top of `lumos/installer/lumos-install-hermes`:
  `HERMES_PIN_VERSION` / `HERMES_PIN_COMMIT` / `HERMES_INSTALLER_SHA256` and
  `OLLAMA_PIN_VERSION` / `OLLAMA_TARBALL_SHA256` (plus byte sizes). Nothing is
  run before its size and hash match, and there is no "latest installer"
  fallback. `/etc/lumos/install.conf` can override a pin, but only when the file
  is owned by root and not group/world-writable.
- **`scripts/check-install-pins.sh`** runs before every build. It fetches the
  pinned URLs, compares size and SHA256, checks that the Hermes installer still
  supports `--commit` / `--skip-browser`, checks that the pinned commit exists,
  and fails the run with the replacement values. A shipped ISO therefore always
  carries pins that resolve that day. It is also the first thing to run by hand
  when a report says an install refuses its download.
- **Resumable**: partial files live in `/var/lib/lumos/downloads/*.part` and are
  continued with `curl --continue-at -`, then verified. The finished file is
  reused when it still matches its pin, so a rerun never re-downloads it. The
  Ollama tarball is fetched and unpacked by the helper itself (the image ships
  `zstd`) precisely so its 1.5 GB can resume. The model pull is Ollama's own and
  resumes through its blob store. Hermes' 2 GB is assembled by its installer, so
  a rerun resumes at its checkout/stage level rather than byte level.
- **Preflight**: free space on `/var/lib/lumos` and `/opt` (with 512 MB
  headroom) and a reachable download host are checked before the download. The
  wizard runs the same check, plus a connection test, before it asks for a
  password.
- **Pending**: a network component is queued in `/var/lib/lumos/pending` before
  its download starts and removed only when it is installed.
  `lumos-install-resume.service` (enabled in `multi-user.target`, waits for
  `network-online.target`, inert on the live medium) runs `--resume`, whose exit
  code 75 means "still pending". The wizard reads the same queue and shows a
  **Resume download** button. `/var/lib/lumos/attempts.<component>` stops a
  hopeless download after three boots instead of retrying it forever.

No connection at all? `scripts/build-hermes-bundle.sh` (run by the workflow as the
**lumos-hermes-bundle** artifact) produces `hermes-skel.tar.zst`. It points the
installer at `HERMES_INSTALL_DIR=$STAGE/hermes-skel/hermes-agent` (the variable
the installer actually reads; `INSTALL_DIR` is its own default and was silently
ignored), then finds the executable wherever that version puts it and writes one
`bin/hermes` launcher for the skeleton. The agent's own launchers exec the
tree's interpreter by absolute path, which is only valid at the one place LumOS
installs the skeleton, so before packing the script rebases the staging path to
`/opt/lumos/hermes-skel` and fails if any file still mentions the build
directory. `lumos-install-hermes` unpacks the archive at exactly that path.
`scripts/test-hermes-bundle.sh` does the same thing locally with the CI fixture
installer (seconds, no network): build, unpack, run, check the archive layout.

The wizard's **Install from file...** button takes the bundle from a USB stick:

```bash
pkexec /usr/local/lib/lumos/lumos-install-hermes --component hermes \
  --from-file /media/$USER/USB/hermes-skel.tar.zst
```

The download is never piped straight into a shell: the helper saves the file,
records its byte size and SHA256 in `/var/lib/lumos/install.log`, and only then
runs it. `install.json` keeps the resolved version and hash for later auditing.
The offline path does the same where it can: a `.sha256` beside the archive is
verified first, the archive's top-level directory is stripped so the tree lands
directly in `/opt/lumos/hermes-skel`, extraction runs `--no-same-owner` so the
skeleton stays root-owned, and a tar that exits non-zero fails the install
instead of being reported as success.

## Headless mode and the autopilot

The image ships both, enabled safely:

| Piece | Enabled at build | Inert until |
| --- | --- | --- |
| `lumos-headless.service` | yes (multi-user.target) | `/etc/lumos/headless` exists, which only `lumos-mode headless` creates |
| `lumos-autopilot.timer` | yes (timers.target) | never - it is the update/learning schedule; switches live in `/etc/lumos/autopilot.conf`; it has no resident process, only a transient run at 03:30 |
| `sshd` | installed, **not** enabled | `lumos-mode headless` enables it |

`lumos-mode, lumos-headless` and `lumos-autopilot` are installed into
`/usr/local/{bin,lib/lumos}`. The build runs `lumos-mode status`,
`lumos-autopilot status`, `py_compile` on the Control Center and a JSON parse of
the data packs inside the chroot, and the workflow asserts `MODE_STATUS=ok`,
`AUTOPILOT_STATUS=ok`, `HEADLESS_MODE=enabled`, `AUTOPILOT=enabled`,
`CONTROL_CENTER=ok` and `LUMOS_DATA=ok`. That proves the files are present and
executable in the image; it does not boot the autopilot or switch a real machine
headless, which needs a second boot and is out of CI's reach.

The helpers are testable without systemd by overriding their paths, which is how
the local harness exercises the digest and the dedupe pass:

```bash
LUMOS_STATE=$(mktemp -d) LUMOS_LOG_DIR=/tmp/lumos-log \
LUMOS_HOME_ROOT=/tmp/homes LUMOS_ALLOW_UNPRIVILEGED=1 \
  python3 lumos/system/lumos-autopilot learn
```

## Size

This image is as small as the pinned base and the mandatory payload allow:

| Layer | Roughly |
| --- | --- |
| Xubuntu 24.04.3 payload (the install base this build rewrites) | ~550 MiB compressed in the ISO |
| Hermes runtime (downloaded on first run, not in the image) | 0 GiB in the ISO |
| Ollama runtime and weights (downloaded on first run) | 0 GiB in the ISO |
| LumOS layer (wizard, installer helper, mode/autopilot helpers, Control Center, data packs, 35 skills, wallpapers, CSS) | ~1 MiB |

Measured, not estimated - run `47181742127` (the run that added headless mode,
the autopilot and the Control Center):

| | |
| --- | --- |
| ISO | **4,207,360,000 bytes** (3.92 GiB) |
| remastered `casper/minimal.squashfs` | 571,432,960 bytes (545 MiB) |
| before the agent left the image | 6,724,503,552 bytes (6.26 GiB) |
| the first full build | 7,682,344,960 bytes (7.15 GiB) |
| saved | **2,517,143,552 bytes (2.34 GiB, -37%)** against the previous image |
| this run vs the previous LumOS image | **4,763,648 bytes (4.5 MiB) smaller**, while also adding sshd and the new layer |

The image is now close to the pinned base's own size (the Xubuntu ISO is
4,312,426,496 bytes, and our layer is smaller than the install base it replaces):
the largest line item left is Xubuntu, which Section 2 pins and Section 13
requires to stay an updatable Xubuntu LTS. The agent, the runtime and the weights left the ISO because they are
exactly the parts that change every week; the build only has to run when the OS
or this layer changes.

Why the agent used to be the biggest line item, for reference when a baked image
is built with `--with-hermes-bake`: the official installer is an agent runtime,
not a script. A fresh skeleton is 2.4 GiB, mostly `tools/` (FFmpeg 438 MB,
Python 3.14 247 MB, Node 217 MB, pnpm, uv, ripgrep), the Python environment it
runs in (339 MB), the agent checkout with its git history for `hermes update`
(913 MB, of which `node_modules` 323 MB and `.git` 310 MB) and a 22 MB uv cache.
That is why the deferral, not another compression flag, is the size lever.

Size levers that are on by default:

* Hermes, Ollama and the weights are not in the image at all; they are installed
  on first run (see above). This is the largest lever and the one that keeps the
  agent current.
* The `--with-hermes-bake` path installs with `--skip-browser`, which drops
  Playwright's Chromium (several hundred MiB). It is remembered by the installer,
  so `hermes update` will not bring it back; a user who wants it runs
  `hermes pm install chromium`. `--with-hermes-browser` restores the old
  behaviour.
* Hermes bytecode caches, package-manager caches and install logs are pruned at
  build time, then a second pass drops what a read-only appliance never runs:
  the upstream test suite, the docs website, the FFmpeg download already
  extracted next to it, `ffplay` (147 MB; Hermes calls `ffmpeg` and `ffprobe`)
  and Node's 60 MB of C headers. `hermes --help` and `hermes doctor` run on the
  pruned tree in the same build, so a missing runtime file fails the job.
* The local model is not baked in. The Q4_K_M file is 0.7 GiB of nearly
  incompressible data - the single largest accessible cut - so the wizard's
  Models screen pulls it on first run (skippable, retried from Settings >
  Models). `--with-model-cache` restores the baked file for offline images.
* apt autoremove, docs (copyright kept), man pages, caches, system Python
  `__pycache__` and examples are stripped before the squashfs is written.
* `mksquashfs -comp xz -Xbcj x86 -Xdict-size 100% -no-exports -no-duplicates`:
  x86 branch filtering plus a full 1 MiB dictionary on top of the 1 MiB block
  size; identical files are stored once instead of once per inode. Dedupe was
  added after the measured run below, so that number is a conservative
  baseline; `BUILD-LOG.txt` now prints `COMPRESSION=` and `SQUASHFS_BYTES=` on
  every build.

The absolute floor is not ~2 GB: the base ISO itself is 4.0 GiB of Xubuntu, and
Section 2 pins it; that payload is Xubuntu's own, and Section 13 requires the
image to still be an updatable Xubuntu LTS. A ~2 GB image would need a different
base and a spec change, not a build flag. Compression is also near its limit:
the remastered layer holds already-compressed data (GGUF weights, `.so` files,
wheel contents), which is why xz BCJ buys single-digit percentages, not half.

## Triggering a build

* Push to `main` - artifacts, no release.
* Actions -> **Build LumOS v1 ISO** -> **Run workflow** - same as a push.
* Tag `v1.0` (or publish a GitHub Release) - builds and publishes the release
  assets.

The run takes roughly 40-90 minutes: the ISO download, the chroot install, the
xz repack and the Qt/Ollama steps dominate. One build runs per ref at a time.

## Getting the image

1. Open the completed run in the **Actions** tab.
2. Download the **lumos-v1-iso-parts** artifact. It contains
   `LumOS-v1-FULL.iso.part-01`, `.part-02`, ... plus `SHA256SUMS`, `JOIN.txt`
   and `BUILD-LOG.txt`.
3. Download **qemu-test-log** if you want to see the serial console from the
   smoke test.
4. Download **lumos-wizard-selftest** for the ten wizard screenshots, the four
   Control Center tabs (on the image's own theme) and both selftest reports.

Artifacts expire after 14 days. Release assets from a `v1.0` tag do not.

## Rejoining the split ISO

```bash
cat LumOS-v1-FULL.iso.part-* > LumOS-v1-FULL.iso
sha256sum -c SHA256SUMS
```

On Windows use 7-Zip: select every `.part-01`, `.part-02`, ... file, **Extract**
into one folder, then rename the result to `LumOS-v1-FULL.iso`.

Per-part hashes are listed in `JOIN.txt`. The parts are numbered, so `cat` in
glob order is the correct order; do not rename them.

Flash the **rejoined** ISO to USB:

```bash
sudo dd if=LumOS-v1-FULL.iso of=/dev/sdX bs=4M status=progress oflag=sync
```

or use Balena Etcher / Rufus in DD mode. Booting the parts directly will not
work.

## Base ISO pinning and rotation

The pinned values live in two places and must be bumped together in one commit:

* `.github/workflows/build-lumos.yml` - `BASE_ISO_URL`, `BASE_ISO_NAME`,
  `BASE_ISO_SHA256`, `BASE_ISO_SIZE`
* `scripts/build-lumos.sh` - `BASE_SHA256`, `BASE_SIZE` (overridable with
  `LUMOS_BASE_SHA256` / `LUMOS_BASE_SIZE` for local experiments)

Current pin: `xubuntu-24.04.3-desktop-amd64.iso`, 4,312,426,496 bytes,
`b61e083d8a5ab003bad6ef7ea31ec21d7bfdf19b99d75987ab3fa3bbe85ec1bf`.

Canonical removes older point releases from the main tree; an old URL returning
403 must fail the build, so never relax the status or size checks. When 24.04.3
is retired, take the newest 24.04.x from
<https://cdimage.ubuntu.com/xubuntu/releases/24.04/release/>, and update the URL,
filename, size and hash in both files. Do not move off 24.04 LTS for v1.

## Running the build locally

Only useful for debugging; releases come from Actions.

```bash
sudo apt-get install -y xorriso isolinux syslinux-common syslinux-utils \
  squashfs-tools genisoimage mtools dosfstools rsync curl
sudo bash scripts/build-lumos.sh --base base.iso --output LumOS-v1-FULL.iso
```

Requirements: root, network access during the chroot steps, ~25 GB free on the
filesystem holding `work/`, and a verified `base.iso`. The script prints
progress, refuses to start without 20 GB free, and writes `BUILD-LOG.txt`.

Flags:

```bash
--serial-console     # add console=ttyS0 to boot entries (harmless on hardware)
--with-hermes-bake   # bake Hermes into the image (offline-first image)
--with-ollama-bake   # bake Ollama (implies the runtime, not the weights)
--with-model-cache   # bake Qwen 3.5 0.8B too (~700 MB, offline-only image)
--with-hermes-browser  # also install Playwright Chromium when baking
--test-hooks         # CI only: selftest unit + local installer fixture
--work DIR           # scratch directory
```

## What the QEMU test does and does not check

Checked: the image boots to `graphical.target` and `lightdm` on **2 GB RAM**
(the QEMU smoke test); the Setup Wizard renders all ten screens and the Control
Center all four tabs at 1024x600 in a 2 GB guest, including a real reboot for
resume; the installer works offline against the local fixture; and `lumos-zram`
sets up compressed RAM swap (`LUMOS_ZRAM=ok` in the wizard test's serial log).
The wizard unit is enabled when the layer provides it.

Not checked: install-to-disk, per-user `hermes`/`hermes gateway` flows, offline
model inference and measured idle RAM on physical hardware. Those need their
own tests.

## Limitations to keep in mind

* Release assets are capped at 2 GiB each. The image is normally 5-7 GB, so it
  is split into 1900 MiB parts; the number of parts follows the ISO size and is
  checked against the 2 GiB limit before upload.
* The image size is dominated by the pinned Xubuntu base (4.3 GB ISO) plus the
  desktop layer the build rewrites, the per-user Hermes runtime (its own Python
  and Node) and the 533 MB model. `BUILD-LOG.txt` records the uncompressed size
  of each payload and the old vs new squashfs so a size change is explainable.
* The chroot still needs network access (apt, Ulauncher), but a failed Hermes
  download no longer fails the build: the agent is installed at first run. A
  baked image (`--with-hermes-bake`) still fails loudly if its installer breaks.
* The first run needs a connection for the agent, the runtime and the weights
  (about 4 GB in total: ~2 GB Hermes, ~1.5 GB Ollama, ~0.53 GB weights). That is
  the trade for a smaller ISO and a pinned, verified agent; the offline bundle
  artifact is the answer for a computer with no network, and setup itself
  completes without one. Every download is resumable, verified and queued for
  the next boot.
* Pinning has a cost: upstream publishes the Hermes installer on an unversioned
  URL, so the pin is the installer's bytes plus the agent commit. When Nous
  republishes that script, an older ISO refuses the online install (by design)
  until the pin is bumped and a new layer is built; the offline bundle and
  `hermes update` on an already-installed machine still work. The build-time pin
  check exists so a release is never cut with a dead pin.
* The Ollama install path has two branches: the pinned tarball (resumable, used
  when `zstd` is present, which the image ships) and the pinned installer script
  as a fallback. Only the tarball branch is exercised by the guest test.
* If both Hugging Face model references fail, the wizard reports it and the user
  can retry from the same screen or pick a cloud model; nothing else breaks.
* `BUILD-LOG.txt` is the record of the run. If a build fails, read it before
  reading anything else.
