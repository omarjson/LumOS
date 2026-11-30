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
| `lumos/configs/polkit/org.lumos.provision.policy` | lets the wizard create accounts through pkexec | `/usr/share/polkit-1/actions/` |
| `lumos/skills/lumos/*/SKILL.md` | 35 Hermes skills, one per Section 8 module | `/opt/lumos/skills/lumos/`, then each user's `~/.hermes/skills/lumos/` |
| `lumos/configs/skills.json` | the toggle list and RAM estimates the wizard shows | `/opt/lumos/configs/` |
| `lumos/wallpapers/*.jpg` | six glassy wallpapers, three dark and three light | `/usr/share/backgrounds/lumos/` |
| `lumos/configs/{gtk,xfconf,plank}/` | glass CSS, default Xfce backdrop, transparent dock | `/usr/share/lumos/gtk/`, `/etc/xdg/xfce4/`, copied into the user's home by the wizard |

State is per user in `~/.lumos/` (`setup-state.json`, `setup.log`,
`skills-state.json`), which is Section 3's rule that `~/.lumos` holds state and
not a second skill tree. The wizard resumes at the screen it saved, and skips
itself when it is launched from the live medium rather than an installed system.

Hermes and Ollama are baked in from the network at build time, as Section 3 and
Section 4 require.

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
   wizard can authenticate pkexec), copy `lumos/` to `/opt/lumos/` and install
   the wizard, its unit, its autostart entry, the polkit action and the six
   wallpapers, install the Hermes
   skeleton with `HERMES_HOME=INSTALL_DIR=/opt/lumos/hermes-skel` and verify
   `hermes --help`/`hermes doctor`, install Ollama, pull
   `hf.co/unsloth/Qwen3.5-0.8B-GGUF:Q4_K_M` into
   `/usr/share/ollama/.ollama/models`, set a 30 s keep-alive, delete Ollama's
   CUDA/ROCm/oneAPI runners (Section 4 is CPU-only; they were the largest
   single payload in the image), clean apt, repack
   with `mksquashfs -comp xz`, rewrite `md5sum.txt`, and rebuild with a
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
8. **Split** - `SHA256SUMS` for the whole ISO, `split -b 1900M -d
   --numeric-suffixes=1 -a 2`, a per-part size guard against the 2 GiB limit,
   and `JOIN.txt` with the join command, hashes and flashing note. Parts,
   `SHA256SUMS`, `JOIN.txt` and `BUILD-LOG.txt` are uploaded as artifacts.
9. **Release** - on a `v1.0` tag or a published release, `gh release` gets the
   parts plus `SHA256SUMS` and `JOIN.txt`. The whole ISO is never attached: it
   is over GitHub's 2 GiB per-file limit.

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
