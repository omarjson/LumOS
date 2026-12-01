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
| `lumos/configs/systemd/lumos-setup-wizard.service` | first-boot unit, enabled in `multi-user.target` | `/etc/systemd/system/` |
| `lumos/configs/xdg/autostart/lumos-setup-wizard.desktop` | launches the wizard in the Xfce session | `/etc/xdg/autostart/` |
| `lumos/test/lumos-wizard-selftest.sh` | CI-only guest harness that drives the ten screens under Xvfb (`--test-hooks` builds only) | `/usr/local/lib/lumos/lumos-wizard-selftest` |
| `lumos/configs/systemd/lumos-selftest.service` | CI-only selftest unit, inert without `lumos.selftest=1` on the kernel command line | `/etc/systemd/system/` |
| `lumos/configs/polkit/org.lumos.provision.policy` | lets the wizard create accounts through pkexec | `/usr/share/polkit-1/actions/` |
| `lumos/skills/lumos/*/SKILL.md` | 35 Hermes skills, one per Section 8 module | `/opt/lumos/skills/lumos/`, then each user's `~/.hermes/skills/lumos/` |
| `lumos/configs/skills.json` | the toggle list and RAM estimates the wizard shows | `/opt/lumos/configs/` |
| `lumos/wallpapers/*.jpg` | six glassy wallpapers, three dark and three light | `/usr/share/backgrounds/lumos/` |
| `lumos/configs/{gtk,xfconf,plank}/` | glass CSS, default Xfce backdrop, transparent dock | `/usr/share/lumos/gtk/`, `/etc/xdg/xfce4/`, copied into the user's home by the wizard |

State is per user in `~/.lumos/` (`setup-state.json`, `setup.log`,
`skills-state.json`), which is Section 3's rule that `~/.lumos` holds state and
not a second skill tree. The wizard resumes at the screen it saved, and skips
itself when it is launched from the live medium rather than an installed system.

Hermes is baked in from the network at build time, as Section 3 requires. Ollama
is installed with an empty model store: the Setup Wizard pulls the local weights
on first run (see Size), so the ISO does not carry ~700 MB the user may never
load. `--with-model-cache` bakes the model in for an offline-only image.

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
   `xfce4 xfce4-goodies plank vlc cheese python3-gi gir1.2-gtk-3.0` (plus
   `ulauncher`, which left the archive, from its official 5.16.3 `.deb` with the
   archive tried first)
   with `--no-install-recommends` (and refuse to continue if `ubuntu-desktop`
   or `gnome-shell` appears; `xfce4-polkit` is installed best-effort so the
   wizard can authenticate pkexec; with `--test-hooks`, `xvfb` joins the set),
   copy `lumos/` to `/opt/lumos/` and install
   the wizard, its unit, its autostart entry, the polkit action and the six
   wallpapers, install the Hermes
   skeleton with `HERMES_HOME=INSTALL_DIR=/opt/lumos/hermes-skel` and
   `--skip-browser` (see Size), verify
   `hermes --help`/`hermes doctor`, install Ollama with an empty
   `/usr/share/ollama/.ollama/models` (the wizard pulls
   `hf.co/unsloth/Qwen3.5-0.8B-GGUF:Q4_K_M` on first run; `--with-model-cache`
   bakes it), set a 30 s keep-alive, delete Ollama's
   CUDA/ROCm/oneAPI runners if the tarball ships them (Section 4 is CPU-only),
   then slim (apt autoremove, docs sans copyright, man pages, snapd/fontconfig
   caches), clean apt, repack
   with `mksquashfs -comp xz -Xbcj x86 -Xdict-size 100% -no-exports`, rewrite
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
7. **QEMU smoke test** - 3 GB RAM, 2 vCPU, `-accel kvm -cpu host` when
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

## The Setup Wizard test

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
renders blank fails the build. This exercises the real wizard binary and the
real assets (skills manifest, wallpapers, CSS) from the built squashfs. It does
not log in to a desktop session, so it does not test the XDG autostart path
itself - that stays covered by the enabled-unit assertion in the smoke test.

## Size

This image is as small as the pinned base and the mandatory payload allow:

| Layer | Roughly |
| --- | --- |
| untouched Xubuntu 24.04.3 payload (both live layers stay in place) | 3.5 GiB |
| Hermes runtime (uv, Python, Node, ffmpeg, agent checkout) | ~2.2 GiB |
| Ollama runtime, empty model store | ~0.4 GiB |
| LumOS layer (wizard, 35 skills, wallpapers, CSS) | < 1 MiB |
| Qwen 3.5 0.8B Q4_K_M weights | 0.7 GiB, **not in the image** by default |

Why Hermes is the biggest line item: the official installer is an agent runtime,
not a script. A fresh skeleton is 2.4 GiB, mostly `tools/` (FFmpeg 438 MB,
Python 3.14 247 MB, Node 217 MB, pnpm, uv, ripgrep), the Python environment it
runs in (339 MB), the agent checkout with its git history for `hermes update`
(913 MB, of which `node_modules` 323 MB and `.git` 310 MB) and a 22 MB uv cache.

Size levers that are on by default:

* Hermes is installed with `--skip-browser`, which drops its Playwright
  Chromium download (several hundred MiB). It is remembered by the installer, so
  `hermes update` will not bring it back; a user who wants it runs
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
* apt autoremove, docs (copyright kept), man pages and caches are stripped
  before the squashfs is written.
* `mksquashfs -comp xz -Xbcj x86 -Xdict-size 100% -no-exports`: x86 branch
  filtering plus a full 1 MiB dictionary on top of the 1 MiB block size.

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
4. Download **lumos-wizard-selftest** for the ten wizard screenshots and the
   selftest report.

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

Debug flags (**not** for a release image):

```bash
--skip-hermes   # no /opt/lumos/hermes-skel
--skip-ollama   # no Ollama and no local model
--serial-console  # add console=ttyS0 to boot entries (harmless on hardware)
--work DIR      # scratch directory
```

## What the QEMU test does and does not check

Checked: the image boots, reaches `graphical.target`, and opens the live
autologin session on the configured RAM size; the wizard unit is enabled when
the layer provides it.

Not checked: the Setup Wizard's ten screens (needs a graphical session and a
screenshot test), install-to-disk on a dv6-like VM, per-user
`hermes`/`hermes gateway` flows, offline model inference, idle RAM. Those are
Section 13 items and need their own tests once the `lumos/` layer and wizard
source are in the repository.

## Limitations to keep in mind

* Release assets are capped at 2 GiB each. The image is normally 5-7 GB, so it
  is split into 1900 MiB parts; the number of parts follows the ISO size and is
  checked against the 2 GiB limit before upload.
* The image size is dominated by the pinned Xubuntu base (4.3 GB ISO) plus the
  desktop layer the build rewrites, the per-user Hermes runtime (its own Python
  and Node) and the 533 MB model. `BUILD-LOG.txt` records the uncompressed size
  of each payload and the old vs new squashfs so a size change is explainable.
* Hermes and Ollama are installed at build time, so the workflow needs network
  access during the chroot. A failed Hermes install fails the build rather than
  shipping an image without an agent.
* The model pull is a real download into the image (about 533 MB). If the
  Hugging Face reference fails, the script falls back to
  `hf.co/mradermacher/Qwen3.5-0.8B-Base-GGUF:Q4_K_M`; both failing is an error.
* `BUILD-LOG.txt` is the record of the run. If a build fails, read it before
  reading anything else.
