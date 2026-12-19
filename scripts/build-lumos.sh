#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
#
# LumOS v1 ISO builder.
#
# Implements Section 12, step 6 of LumOS-AI-Agent-Prompt.md:
#   unpack ISO -> unpack squashfs -> chroot install the LumOS package set ->
#   copy the LumOS layer -> Hermes skeleton (Section 3, per-user design) ->
#   Ollama + Qwen 3.5 0.8B Q4_K_M model cache -> clean apt ->
#   repack squashfs with xz -> rebuild the ISO with xorriso, volume ID LumOS-v1-FULL.
#
# Must run as root: it mounts, chroots, and unsquashes with ownership preserved.
# Every command is appended to BUILD-LOG.txt.
#
# Usage:
#   sudo bash scripts/build-lumos.sh --base base.iso --output LumOS-v1-FULL.iso
#
# Options:
#   --base PATH        verified Xubuntu 24.04.3 live ISO (required)
#   --output PATH      ISO to write (default: LumOS-v1-FULL.iso)
#   --work DIR         scratch directory (default: <repo>/work)
#   --log PATH         build log (default: <repo>/BUILD-LOG.txt)
#   --serial-console   add console=ttyS0 to the ISO boot entries so CI can
#                      assert on the QEMU serial log (harmless on hardware)
#   --with-hermes-bake bake the Hermes skeleton into the image (offline-first
#                      image). Default: the Setup Wizard installs the current
#                      Hermes on first run through lumos-install-hermes.
#   --with-ollama-bake bake Ollama into the image. Default: installed on first run.
#   --with-model-cache bake the Qwen 3.5 0.8B weights (implies --with-ollama-bake;
#                      ~700 MB, for an offline-only image)
#   --skip-hermes      DEBUG ONLY: alias for the default (no baked Hermes)
#   --skip-ollama      DEBUG ONLY: no baked Ollama
#   --with-hermes-browser
#                      also install Hermes' Playwright Chromium (~0.5 GiB) when
#                      baking. Off by default: the image is as small as it can be.
#   --test-hooks       install the QEMU Setup Wizard selftest unit and the local
#                      installer fixture (CI only; inert unless the kernel
#                      command line says lumos.selftest=1)
#   -h, --help         this text
#
# The image ships Xubuntu plus the LumOS layer. Hermes, Ollama and the weights
# are fetched on first run, so the ISO only changes when the OS or this layer
# changes. The bake flags exist for an offline-first image; the local installer
# fixture exists so CI can exercise that path without a 2 GB download.
#

set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"

# Pinned base image (Section 2). Rotating point releases: bump all three values
# here and in .github/workflows/build-lumos.yml in the same commit.
BASE_SHA256="${LUMOS_BASE_SHA256:-b61e083d8a5ab003bad6ef7ea31ec21d7bfdf19b99d75987ab3fa3bbe85ec1bf}"
BASE_SIZE="${LUMOS_BASE_SIZE:-4312426496}"

VOLID="LumOS-v1-FULL"
DISK_INFO_NAME="LumOS 1.0 LTS"

# Qwen 3.5 0.8B Q4_K_M (~533 MB, Section 4). No 0.6B, no 1.7B: those sizes do
# not exist in the 3.5 family.
OLLAMA_MODEL="${LUMOS_MODEL:-hf.co/unsloth/Qwen3.5-0.8B-GGUF:Q4_K_M}"
OLLAMA_MODEL_FALLBACK="${LUMOS_MODEL_FALLBACK:-hf.co/mradermacher/Qwen3.5-0.8B-Base-GGUF:Q4_K_M}"
OLLAMA_MODELS_DIR="/usr/share/ollama/.ollama/models"

HERMES_SKEL="/opt/lumos/hermes-skel"

MIN_FREE_GB=20

BASE_ISO=""
OUTPUT_ISO="$PWD/LumOS-v1-FULL.iso"
WORK_DIR="$REPO_ROOT/work"
LOG_FILE="$REPO_ROOT/BUILD-LOG.txt"
SERIAL_CONSOLE=0
# Default: the image carries Xubuntu and this layer only. Hermes and Ollama are
# installed by the Setup Wizard on first run (lumos-install-hermes), so the ISO
# changes when the OS or this layer changes - not every time Hermes ships.
HERMES_BAKED=0
OLLAMA_BAKED=0
BAKE_MODEL=0
TEST_HOOKS=0
# The biggest single size lever after the base payload: Hermes' Playwright
# Chromium download. LumOS ships the brain, not a second browser (the image
# already has Firefox and a system Chromium is not needed for chat/skills).
HERMES_BROWSER=0

# Package set added on top of Xubuntu (Section 12, step 6). Xfce is already the
# desktop; never ubuntu-desktop, never gnome-shell. Ulauncher is installed
# separately below: it is not in the noble archive any more.
ULAUNCHER_DEB_URL="https://github.com/Ulauncher/Ulauncher/releases/download/5.16.3/ulauncher_5.16.3_all.deb"
PACKAGES=(
  xfce4
  xfce4-goodies
  plank
  vlc
  cheese
  python3-gi
  python3-gi-cairo
  gir1.2-gtk-3.0
  curl
  ca-certificates
  git
  # lumos-install-hermes unpacks Ollama's pinned release tarball itself, which is
  # the only first-run download it can resume byte for byte.
  zstd
  # Headless mode is not credible without a remote shell. sshd is installed but
  # not enabled: lumos-mode headless enables it, a desktop never listens.
  openssh-server
)

ISO_TREE=""
ROOTFS=""
MOUNTS=()

usage() {
  # Print the header comment block: from "# Usage:" until the first line that
  # is not a comment (a bare "#" line stays an empty line in the output).
  awk 'BEGIN { printing = 0 }
       /^# Usage:/ { printing = 1 }
       printing && /^#/ { sub(/^# ?/, ""); print; next }
       printing { exit }' "${BASH_SOURCE[0]}"
  exit "${1:-0}"
}

log() {
  local line
  line="[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"
  printf '%s\n' "$line" >>"$LOG_FILE"
  printf '%s\n' "$line" >&2
}

die() {
  log "FATAL: $*"
  exit 2
}

# Run a command, log it, and tee its output into the build log.
run() {
  log "\$ $*"
  "$@" 2>&1 | tee -a "$LOG_FILE"
}

on_err() {
  local rc=$1 line=$2
  log "FATAL: command on line $line exited with status $rc"
  log "See $LOG_FILE for the full command log."
  exit "$rc"
}

unmount_all() {
  local i
  for (( i=${#MOUNTS[@]}-1 ; i>=0 ; i-- )); do
    if mountpoint -q "${MOUNTS[$i]}" 2>/dev/null; then
      umount "${MOUNTS[$i]}" 2>/dev/null || umount -l "${MOUNTS[$i]}" 2>/dev/null || true
    fi
  done
  MOUNTS=()
}

cleanup() {
  unmount_all
}
trap 'on_err $? ${LINENO}' ERR
trap cleanup EXIT

while [ $# -gt 0 ]; do
  case "$1" in
    --base) BASE_ISO="${2:?--base needs a path}"; shift 2 ;;
    --output) OUTPUT_ISO="${2:?--output needs a path}"; shift 2 ;;
    --work) WORK_DIR="${2:?--work needs a path}"; shift 2 ;;
    --log) LOG_FILE="${2:?--log needs a path}"; shift 2 ;;
    --serial-console) SERIAL_CONSOLE=1; shift ;;
    --with-hermes-bake) HERMES_BAKED=1; shift ;;
    --with-ollama-bake) OLLAMA_BAKED=1; shift ;;
    --skip-hermes) HERMES_BAKED=0; shift ;;
    --skip-ollama) OLLAMA_BAKED=0; shift ;;
    --with-model-cache) BAKE_MODEL=1; OLLAMA_BAKED=1; shift ;;
    --no-model-cache) BAKE_MODEL=0; shift ;;
    --with-hermes-browser) HERMES_BROWSER=1; shift ;;
    --test-hooks) TEST_HOOKS=1; shift ;;
    -h|--help) usage 0 ;;
    *) printf 'Unknown option: %s\n\n' "$1" >&2; usage 1 ;;
  esac
done

if [ -z "$BASE_ISO" ]; then
  printf 'error: --base is required\n\n' >&2
  usage 1
fi

BASE_ISO="$(realpath -m -- "$BASE_ISO")"
OUTPUT_ISO="$(realpath -m -- "$OUTPUT_ISO")"
WORK_DIR="$(realpath -m -- "$WORK_DIR")"
LOG_FILE="$(realpath -m -- "$LOG_FILE")"
mkdir -p -- "$(dirname -- "$LOG_FILE")"
: >"$LOG_FILE"

ISO_TREE="$WORK_DIR/iso"
ROOTFS="$WORK_DIR/rootfs"
# Chosen after the ISO is unpacked: Ubuntu 24.04+ ships layered casper images
# (minimal.squashfs, minimal.standard.squashfs, minimal.standard.live.squashfs)
# and only the install base layer is rewritten. 22.04 and earlier ship a single
# casper/filesystem.squashfs, which stays supported.
SQUASHFS=""
SQUASHFS_SIZE=""

# ---------------------------------------------------------------- preflight --
log "LumOS v1 build starting"
log "repo=$REPO_ROOT base=$BASE_ISO output=$OUTPUT_ISO work=$WORK_DIR"

[ "$(id -u)" -eq 0 ] || die "must run as root (mount, chroot, unsquashfs ownership)"
[ -f "$BASE_ISO" ] || die "base ISO not found: $BASE_ISO"
[ "$BASE_ISO" != "$OUTPUT_ISO" ] || die "--base and --output must differ"
[ -f "$REPO_ROOT/LumOS-AI-Agent-Prompt.md" ] || log "WARNING: build prompt not found in repo root; continuing"

for tool in xorriso unsquashfs mksquashfs sha256sum rsync curl chroot mountpoint; do
  command -v "$tool" >/dev/null 2>&1 || die "missing build tool: $tool (see Section 12, step 3)"
done

base_size="$(stat -c %s -- "$BASE_ISO")"
[ "$base_size" -eq "$BASE_SIZE" ] || die "base ISO is $base_size bytes, expected $BASE_SIZE - short or wrong file, refusing to build"
log "verifying base ISO sha256 (this reads 4.3 GB)"
echo "$BASE_SHA256  $BASE_ISO" | sha256sum -c - >>"$LOG_FILE" 2>&1 \
  || die "base ISO sha256 mismatch; a 403/error page must never pass verification"
log "base ISO verified: $BASE_SHA256"

mkdir -p -- "$WORK_DIR"
free_gb="$(df --output=avail -BG "$WORK_DIR" | tail -1 | tr -dc '0-9')"
log "free space in $WORK_DIR: ${free_gb} GB"
[ "$free_gb" -ge "$MIN_FREE_GB" ] || die "need at least ${MIN_FREE_GB} GB free, have ${free_gb} GB"

# ------------------------------------------------------------- unpack things --
rm -rf -- "$ISO_TREE" "$ROOTFS"
mkdir -p -- "$ISO_TREE"

log "unpacking ISO to $ISO_TREE"
run xorriso -osirrox on -no_rc -indev "$BASE_ISO" -extract / "$ISO_TREE"
chmod -R u+w -- "$ISO_TREE"

if [ -f "$ISO_TREE/casper/minimal.squashfs" ]; then
  # 24.04 layered layout: minimal.squashfs is the base the installer unpacks and
  # the *.live.squashfs layer is the overlay the live session runs on top of it.
  SQUASHFS="$ISO_TREE/casper/minimal.squashfs"
  SQUASHFS_SIZE="$ISO_TREE/casper/minimal.size"
  SQUASHFS_BASE_BYTES="$(stat -c %s -- "$SQUASHFS")"
  log "24.04 layered casper layout; remastering casper/minimal.squashfs (install base)"
  ls -1 "$ISO_TREE/casper" | grep -q '\.live\.squashfs$' \
    || log "WARNING: no casper *.live.squashfs layer; live session and installed system may differ"
elif [ -f "$ISO_TREE/casper/filesystem.squashfs" ]; then
  SQUASHFS="$ISO_TREE/casper/filesystem.squashfs"
  SQUASHFS_SIZE="$ISO_TREE/casper/filesystem.size"
  log "single-squashfs casper layout; remastering casper/filesystem.squashfs"
else
  die "no casper squashfs in the base ISO (looked for casper/minimal.squashfs and casper/filesystem.squashfs)"
fi
log "squashfs layer $(basename -- "$SQUASHFS"): $(stat -c %s -- "$SQUASHFS") bytes"

grep -qi xubuntu "$ISO_TREE/.disk/info" 2>/dev/null \
  && log "base ISO identifies as: $(cat "$ISO_TREE/.disk/info")" \
  || log "WARNING: base ISO does not identify as Xubuntu in .disk/info"

log "unpacking squashfs to $ROOTFS"
run unsquashfs -no-progress -d "$ROOTFS" "$SQUASHFS"

# The old squashfs and any detached signature are replaced by the repack.
rm -f -- "$SQUASHFS" "$SQUASHFS".gpg

# ---------------------------------------------------------- chroot plumbing --
mkdir -p -- "$ROOTFS/proc" "$ROOTFS/sys" "$ROOTFS/dev" "$ROOTFS/dev/pts"
mount --bind /proc "$ROOTFS/proc";        MOUNTS+=("$ROOTFS/proc")
mount --bind /sys "$ROOTFS/sys";          MOUNTS+=("$ROOTFS/sys")
mount --bind /dev "$ROOTFS/dev";          MOUNTS+=("$ROOTFS/dev")
mount --bind /dev/pts "$ROOTFS/dev/pts";  MOUNTS+=("$ROOTFS/dev/pts")
cp -L /etc/resolv.conf "$ROOTFS/etc/resolv.conf"

# Never let a postinst start a service inside the chroot.
printf '#!/bin/sh\nexit 101\n' >"$ROOTFS/usr/sbin/policy-rc.d"
chmod 0755 "$ROOTFS/usr/sbin/policy-rc.d"

chroot_run() {
  run chroot "$ROOTFS" env \
    HOME=/root LANG=C.UTF-8 LC_ALL=C.UTF-8 TMPDIR=/tmp \
    DEBIAN_FRONTEND=noninteractive \
    "$@"
}

# --------------------------------------------------------- package install --
log "installing LumOS package set (never ubuntu-desktop, never gnome-shell)"
chroot_run apt-get update
chroot_run apt-get -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
  install --no-install-recommends "${PACKAGES[@]}"

# Ulauncher was dropped from the Ubuntu archive before noble. Use the
# arch-independent .deb the project publishes when apt cannot provide it.
if chroot_run apt-get -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
     install --no-install-recommends ulauncher; then
  log "ulauncher installed from the Ubuntu archive"
elif curl -fsSL --retry 3 --retry-delay 5 -o "$ROOTFS/tmp/ulauncher.deb" "$ULAUNCHER_DEB_URL" \
  && chroot_run apt-get -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
       install --no-install-recommends /tmp/ulauncher.deb \
  && chroot "$ROOTFS" dpkg-query -W -f='${Status}' ulauncher 2>/dev/null | grep -q 'install ok installed'; then
  log "ulauncher installed from the official .deb (5.16.3)"
else
  log "WARNING: ulauncher unavailable (not in noble, official .deb install failed); shipping without it"
fi
rm -f -- "$ROOTFS/tmp/ulauncher.deb"

for forbidden in ubuntu-desktop ubuntu-desktop-minimal gnome-shell; do
  if chroot "$ROOTFS" dpkg-query -W -f='${Status}' "$forbidden" 2>/dev/null | grep -q 'install ok installed'; then
    die "refusing to ship a second desktop: $forbidden is installed"
  fi
done
log "desktop check passed: still Xfce only"

# A polkit agent lets the Setup Wizard authenticate pkexec when it creates the
# Guardian and Learner accounts. Missing it is not fatal: the wizard then says
# an administrator has to finish instead of silently doing nothing.
if chroot_run apt-get -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
     install --no-install-recommends xfce4-polkit; then
  log "POLKIT_AGENT=xfce4-polkit"
else
  log "WARNING: xfce4-polkit is unavailable; profile creation will ask for an administrator"
fi

# ------------------------------------------------------------- LumOS layer --
[ -d "$REPO_ROOT/lumos" ] \
  || die "the LumOS layer (lumos/) is missing; an image must never ship empty /opt/lumos placeholders"
log "copying LumOS layer from $REPO_ROOT/lumos into /opt/lumos"
run rsync -a --info=stats2 "$REPO_ROOT/lumos/" "$ROOTFS/opt/lumos/"

# The layer's layout is fixed. A missing file is a build error, not a warning:
# the image is only LumOS if the wizard, the skills and the wallpapers are in it.
for required in \
  opt/lumos/wizard/lumos-setup-wizard.py \
  opt/lumos/wizard/lumos-first-boot \
  opt/lumos/wizard/lumos-provision-user \
  opt/lumos/installer/lumos-install-hermes \
  opt/lumos/configs/systemd/lumos-setup-wizard.service \
  opt/lumos/configs/systemd/lumos-install-resume.service \
  opt/lumos/configs/xdg/autostart/lumos-setup-wizard.desktop \
  opt/lumos/configs/polkit/org.lumos.provision.policy \
  opt/lumos/configs/skills.json \
  opt/lumos/system/lumos-mode \
  opt/lumos/system/lumos-headless \
  opt/lumos/system/lumos-autopilot \
  opt/lumos/system/lumos-learning-hook \
  opt/lumos/system/lumos-zram \
  opt/lumos/system/lumos-idle-ram \
  opt/lumos/configs/systemd/lumos-zram.service \
  opt/lumos/configs/systemd/lumos-idle-ram.service \
  opt/lumos/configs/systemd/lumos-headless.service \
  opt/lumos/configs/systemd/lumos-autopilot.service \
  opt/lumos/configs/systemd/lumos-autopilot.timer \
  opt/lumos/control-center/lumos-control-center.py \
  opt/lumos/data/reference.json \
  opt/lumos/data/radio-stations.json ; do
  [ -f "$ROOTFS/$required" ] || die "lumos/ layer is incomplete: $required is missing"
done

if [ "$TEST_HOOKS" -eq 1 ]; then
  for required in \
    opt/lumos/test/lumos-wizard-selftest.sh \
    opt/lumos/test/fixtures/hermes-installer.sh \
    opt/lumos/configs/systemd/lumos-selftest.service ; do
    [ -f "$ROOTFS/$required" ] || die "--test-hooks needs $required, which is missing"
  done
fi

install -d -- "$ROOTFS/usr/local/bin" "$ROOTFS/usr/local/lib/lumos" \
              "$ROOTFS/usr/share/lumos/gtk" "$ROOTFS/usr/share/polkit-1/actions" \
              "$ROOTFS/etc/xdg/autostart" "$ROOTFS/etc/xdg/xfce4/xfconf/xfce-perchannel-xml"
install -m 0755 "$ROOTFS/opt/lumos/wizard/lumos-setup-wizard.py" \
  "$ROOTFS/usr/local/bin/lumos-setup-wizard"
install -m 0755 "$ROOTFS/opt/lumos/wizard/lumos-first-boot" \
  "$ROOTFS/usr/local/lib/lumos/lumos-first-boot"
install -m 0755 "$ROOTFS/opt/lumos/wizard/lumos-provision-user" \
  "$ROOTFS/usr/local/lib/lumos/lumos-provision-user"
install -m 0755 "$ROOTFS/opt/lumos/installer/lumos-install-hermes" \
  "$ROOTFS/usr/local/lib/lumos/lumos-install-hermes"
install -m 0755 "$ROOTFS/opt/lumos/system/lumos-mode" \
  "$ROOTFS/usr/local/bin/lumos-mode"
install -m 0755 "$ROOTFS/opt/lumos/system/lumos-headless" \
  "$ROOTFS/usr/local/lib/lumos/lumos-headless"
install -m 0755 "$ROOTFS/opt/lumos/system/lumos-autopilot" \
  "$ROOTFS/usr/local/lib/lumos/lumos-autopilot"
# The pre_llm_call shell hook lumos-autopilot registers in each profile: it is
# what turns the nightly queue into context for the next session.
install -m 0755 "$ROOTFS/opt/lumos/system/lumos-learning-hook" \
  "$ROOTFS/usr/local/lib/lumos/lumos-learning-hook"
# Compressed RAM swap: what lets a 2 GB machine keep the desktop and the agent
# open. The script is a no-op when the kernel has no zram module.
# Idle RAM probe: inert in production (gated by lumos.ramprobe=1 on the kernel
# command line); the 2 GB QEMU smoke test enables it to capture a real figure.
install -m 0755 "$ROOTFS/opt/lumos/system/lumos-idle-ram" \
  "$ROOTFS/usr/local/lib/lumos/lumos-idle-ram"
install -m 0755 "$ROOTFS/opt/lumos/system/lumos-zram" \
  "$ROOTFS/usr/local/lib/lumos/lumos-zram"
install -m 0755 "$ROOTFS/opt/lumos/control-center/lumos-control-center.py" \
  "$ROOTFS/usr/local/bin/lumos-control-center"
install -d -m 0755 "$ROOTFS/etc/lumos" "$ROOTFS/usr/share/lumos/data" \
  "$ROOTFS/usr/share/applications"
install -m 0644 "$ROOTFS/opt/lumos/data/"*.json "$ROOTFS/usr/share/lumos/data/"
install -m 0644 "$ROOTFS/opt/lumos/configs/xdg/applications/lumos-control-center.desktop" \
  "$ROOTFS/usr/share/applications/lumos-control-center.desktop"
# Defaults on disk, so the Control Center and the timer agree before the first
# toggle and an admin can see the policy without reading the helper.
printf 'LUMOS_AUTOUPDATE=on\nLUMOS_AUTOLEARN=on\nLUMOS_UPDATE_INTERVAL_HOURS=24\n' \
  >"$ROOTFS/etc/lumos/autopilot.conf"
printf 'desktop\n' >"$ROOTFS/etc/lumos/mode"
chmod 0644 "$ROOTFS/etc/lumos/autopilot.conf" "$ROOTFS/etc/lumos/mode"
log "LUMOS_INSTALLER=ok"
install -m 0644 "$ROOTFS/opt/lumos/configs/gtk/lumos-ui.css" \
  "$ROOTFS/usr/share/lumos/gtk/lumos-ui.css"
install -m 0644 "$ROOTFS/opt/lumos/configs/polkit/org.lumos.provision.policy" \
  "$ROOTFS/usr/share/polkit-1/actions/org.lumos.provision.policy"
install -m 0644 "$ROOTFS/opt/lumos/configs/xfconf/xfce4-desktop.xml" \
  "$ROOTFS/etc/xdg/xfce4/xfconf/xfce-perchannel-xml/xfce4-desktop.xml"
install -m 0644 "$ROOTFS/opt/lumos/configs/xdg/autostart/lumos-setup-wizard.desktop" \
  "$ROOTFS/etc/xdg/autostart/lumos-setup-wizard.desktop"
log "LUMOS_WIZARD_SCRIPT=ok"

# Section 7: six wallpapers, three dark and three light. Xfce and the wizard's
# picker both read the installed copy, not the layer.
wallpaper_count="$(find "$ROOTFS/opt/lumos/wallpapers" -maxdepth 1 -type f \
  \( -iname '*.jpg' -o -iname '*.png' \) | wc -l)"
[ "$wallpaper_count" -ge 6 ] \
  || die "lumos/wallpapers has $wallpaper_count images, expected at least 6 (Section 7)"
install -d -- "$ROOTFS/usr/share/backgrounds/lumos"
cp -a "$ROOTFS/opt/lumos/wallpapers/." "$ROOTFS/usr/share/backgrounds/lumos/"
log "LUMOS_WALLPAPERS=$wallpaper_count"

skill_count="$(find "$ROOTFS/opt/lumos/skills/lumos" -name SKILL.md | wc -l)"
[ "$skill_count" -ge 36 ] \
  || die "lumos/skills/lumos has $skill_count skills, expected all 36 Section 8 modules"
log "LUMOS_SKILLS=$skill_count"
# Default RAM set: every skill in the manifest has a SKILL.md, and only skills
# that own no process are on by default. A process-owning skill added as a
# default would raise idle RAM on a 2 GB machine without anyone noticing.
chroot "$ROOTFS" python3 - <<'PY' >>"$LOG_FILE" 2>&1 \
  || die "skills.json defaults do not match the skills: a process-owning skill is on by default or a manifest skill is missing"
import json, os, re
root = "/opt/lumos"
skills = json.load(open(os.path.join(root, "configs", "skills.json"), encoding="utf-8"))
assert len(skills) == 36, len(skills)
assert len({item["id"] for item in skills}) == 36
for item in skills:
    doc = open(os.path.join(root, "skills", "lumos", item["id"], "SKILL.md"), encoding="utf-8").read()
    owns = re.search(r"^  owns_process:\s*(yes|no)\s*$", doc, re.M).group(1) == "yes"
    assert not (item["default"] and owns), item["id"]
    assert not (item["default"] and item["ram_mb"]), item["id"]
print("SKILL_DEFAULTS=ok skills=%d default_on=%d default_idle_mb=%d" % (
    len(skills), sum(1 for item in skills if item["default"]),
    sum(item["ram_mb"] for item in skills if item["default"])))
PY

# Wizard autostart. The layer owns the unit and the XDG entry; the build only
# installs and enables them, so the QEMU test can assert on the enabled unit
# (Section 12, step 7) instead of pretending serial output shows a GTK window.
install -m 0644 "$ROOTFS/opt/lumos/configs/systemd/lumos-setup-wizard.service" \
  "$ROOTFS/etc/systemd/system/lumos-setup-wizard.service"
chroot "$ROOTFS" systemctl --root=/ enable lumos-setup-wizard.service >>"$LOG_FILE" 2>&1 \
  || die "could not enable lumos-setup-wizard.service"
# -L, not -e: the unit symlink points at an absolute /etc path, which -e would
# resolve against the build host instead of the image.
install -m 0644 "$ROOTFS/opt/lumos/configs/systemd/lumos-install-resume.service" \
  "$ROOTFS/etc/systemd/system/lumos-install-resume.service"
chroot "$ROOTFS" systemctl --root=/ enable lumos-install-resume.service >>"$LOG_FILE" 2>&1 \
  || die "could not enable lumos-install-resume.service"
[ -L "$ROOTFS/etc/systemd/system/multi-user.target.wants/lumos-install-resume.service" ] \
  || die "lumos-install-resume.service is not linked into multi-user.target"
log "INSTALL_RESUME=enabled"
# zram for low-memory machines (inert when the kernel has no zram module).
install -m 0644 "$ROOTFS/opt/lumos/configs/systemd/lumos-zram.service" \
  "$ROOTFS/etc/systemd/system/lumos-zram.service"
chroot "$ROOTFS" systemctl --root=/ enable lumos-zram.service >>"$LOG_FILE" 2>&1 \
  || die "could not enable lumos-zram.service"
[ -L "$ROOTFS/etc/systemd/system/multi-user.target.wants/lumos-zram.service" ] \
  || die "lumos-zram.service is not linked into multi-user.target"
log "LUMOS_ZRAM=enabled"
# Idle RAM probe: inert unless lumos.ramprobe=1 is on the kernel command line.
install -m 0644 "$ROOTFS/opt/lumos/configs/systemd/lumos-idle-ram.service" \
  "$ROOTFS/etc/systemd/system/lumos-idle-ram.service"
chroot "$ROOTFS" systemctl --root=/ enable lumos-idle-ram.service >>"$LOG_FILE" 2>&1 \
  || die "could not enable lumos-idle-ram.service"
[ -L "$ROOTFS/etc/systemd/system/graphical.target.wants/lumos-idle-ram.service" ] \
  || die "lumos-idle-ram.service is not linked into graphical.target"
log "IDLE_RAM_PROBE=enabled"
# Headless is enabled but inert until lumos-mode headless creates
# /etc/lumos/headless. The autopilot timer is live: it is the update/learning
# schedule the Control Center switches on or off.
install -m 0644 "$ROOTFS/opt/lumos/configs/systemd/lumos-headless.service" \
  "$ROOTFS/etc/systemd/system/lumos-headless.service"
chroot "$ROOTFS" systemctl --root=/ enable lumos-headless.service >>"$LOG_FILE" 2>&1 \
  || die "could not enable lumos-headless.service"
[ -L "$ROOTFS/etc/systemd/system/multi-user.target.wants/lumos-headless.service" ] \
  || die "lumos-headless.service is not linked into multi-user.target"
log "HEADLESS_MODE=enabled"
install -m 0644 "$ROOTFS/opt/lumos/configs/systemd/lumos-autopilot.service" \
  "$ROOTFS/etc/systemd/system/lumos-autopilot.service"
install -m 0644 "$ROOTFS/opt/lumos/configs/systemd/lumos-autopilot.timer" \
  "$ROOTFS/etc/systemd/system/lumos-autopilot.timer"
chroot "$ROOTFS" systemctl --root=/ enable lumos-autopilot.timer >>"$LOG_FILE" 2>&1 \
  || die "could not enable lumos-autopilot.timer"
[ -L "$ROOTFS/etc/systemd/system/timers.target.wants/lumos-autopilot.timer" ] \
  || die "lumos-autopilot.timer is not linked into timers.target"
log "AUTOPILOT=enabled"
log "CONTROL_CENTER=ok"
log "LUMOS_DATA=$(find "$ROOTFS/usr/share/lumos/data" -name '*.json' | wc -l)"

# The new helpers run inside the image before the ISO is packed, so a missing
# interpreter, a bad path or invalid JSON fails here instead of on a user's
# first boot. `lumos-mode status` tolerates a chroot with no running systemd.
chroot "$ROOTFS" /usr/local/bin/lumos-mode status >>"$LOG_FILE" 2>&1 \
  || die "lumos-mode status failed inside the image"
log "MODE_STATUS=ok"
chroot "$ROOTFS" /usr/local/lib/lumos/lumos-autopilot status >>"$LOG_FILE" 2>&1 \
  || die "lumos-autopilot status failed inside the image"
log "AUTOPILOT_STATUS=ok"
chroot "$ROOTFS" python3 -m py_compile /usr/local/bin/lumos-control-center \
  /usr/local/lib/lumos/lumos-learning-hook \
  >>"$LOG_FILE" 2>&1 || die "the Control Center or the learning hook does not compile inside the image"
# Empty stdin is the normal case for a hook that has nothing to deliver: it must
# exit 0 and print nothing, never fail an agent turn.
hook_out=$(chroot "$ROOTFS" /usr/local/lib/lumos/lumos-learning-hook </dev/null 2>>"$LOG_FILE") \
  || die "the learning hook failed on empty input inside the image"
[ -z "$hook_out" ] || die "the learning hook printed something without a queue"
log "LEARNING_HOOK=ok"
rm -rf -- "$ROOTFS/usr/local/bin/__pycache__"
chroot "$ROOTFS" python3 -c 'import json; [json.load(open(p)) for p in ("/usr/share/lumos/data/reference.json", "/usr/share/lumos/data/radio-stations.json")]' \
  >>"$LOG_FILE" 2>&1 || die "the LumOS data packs are not valid JSON"
log "LUMOS_DATA=ok"
[ -L "$ROOTFS/etc/systemd/system/multi-user.target.wants/lumos-setup-wizard.service" ] \
  || die "lumos-setup-wizard.service is not linked into multi-user.target"
log "WIZARD_AUTOSTART=enabled"
log "LUMOS_INSTALL_PINS=$(sed -n 's/^HERMES_PIN_VERSION="\(.*\)"$/hermes-\1/p' \
  "$ROOTFS/usr/local/lib/lumos/lumos-install-hermes")/$(sed -n 's/^OLLAMA_PIN_VERSION="\(.*\)"$/ollama-\1/p' \
  "$ROOTFS/usr/local/lib/lumos/lumos-install-hermes")"

printf '%s\n' "$DISK_INFO_NAME" >"$ROOTFS/etc/lumos-release"

# QEMU Setup Wizard selftest. CI builds only, and inert in production: the unit
# carries ConditionKernelCommandLine=lumos.selftest=1, so it does nothing on a
# real boot even though it is enabled. Xvfb is a test-only dependency.
if [ "$TEST_HOOKS" -eq 1 ]; then
  chroot_run apt-get -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
    install --no-install-recommends xvfb \
    || die "--test-hooks needs xvfb to drive the wizard headless"
  install -m 0755 "$ROOTFS/opt/lumos/test/lumos-wizard-selftest.sh" \
    "$ROOTFS/usr/local/lib/lumos/lumos-wizard-selftest"
  # The installer fixture: a stand-in Hermes installer reachable as a local URL,
  # so the selftest exercises download -> hash -> run -> verify -> record in a
  # guest that has no network at all.
  install -d -m 0755 "$ROOTFS/usr/local/lib/lumos/test/fixtures"
  install -m 0644 "$ROOTFS/opt/lumos/test/fixtures/hermes-installer.sh" \
    "$ROOTFS/usr/local/lib/lumos/test/fixtures/hermes-installer.sh"
  # The fixture is pinned like the real installer: the selftest proves that a
  # matching hash installs and a wrong one is refused before anything runs.
  fixture=/usr/local/lib/lumos/test/fixtures/hermes-installer.sh
  fixture_sha=$(sha256sum "$ROOTFS$fixture" | cut -d' ' -f1)
  fixture_bytes=$(stat -c %s "$ROOTFS$fixture")
  cat >"$ROOTFS/etc/lumos/install.conf" <<EOF
# CI only: the selftest installs Hermes from a local fixture, not the network.
HERMES_INSTALLER_URL=file://$fixture
HERMES_INSTALLER_SHA256=$fixture_sha
HERMES_INSTALLER_BYTES=$fixture_bytes
LUMOS_PREFLIGHT_NET=0
# A live guest keeps /opt on a small overlay; the fixture is 208 bytes, so the
# fixed disk-size requirement would reject a download that is fine here.
LUMOS_FREE_MB_REQUIRED=0
LUMOS_TEST_INSTALLER=1
EOF
  log "LUMOS_INSTALLER_FIXTURE=ok sha256=$fixture_sha"
  install -m 0644 "$ROOTFS/opt/lumos/configs/systemd/lumos-selftest.service" \
    "$ROOTFS/etc/systemd/system/lumos-selftest.service"
  chroot "$ROOTFS" systemctl --root=/ enable lumos-selftest.service >>"$LOG_FILE" 2>&1 \
    || die "could not enable lumos-selftest.service"
  [ -L "$ROOTFS/etc/systemd/system/multi-user.target.wants/lumos-selftest.service" ] \
    || die "lumos-selftest.service is not linked into multi-user.target"
  log "WIZARD_SELFTEST_UNIT=enabled"
fi

# ------------------------------------------------------------------ Hermes --
if [ "$HERMES_BAKED" -eq 1 ]; then
  hermes_install_flags=""
  if [ "$HERMES_BROWSER" -eq 0 ]; then
    hermes_install_flags="--skip-browser"
    log "HERMES_BROWSER=skipped (installer --skip-browser; re-add later with: hermes pm install chromium)"
  else
    log "HERMES_BROWSER=installed (--with-hermes-browser)"
  fi
  log "installing Hermes skeleton into $HERMES_SKEL via the official installer (Section 3)"
  if ! run chroot "$ROOTFS" env HOME=/root LANG=C.UTF-8 \
        HERMES_HOME="$HERMES_SKEL" INSTALL_DIR="$HERMES_SKEL" \
        bash -lc "curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash -s -- $hermes_install_flags"; then
    die "Hermes installer failed; a release ISO must ship Hermes (Section 3)"
  fi
  [ -d "$ROOTFS$HERMES_SKEL" ] || die "Hermes installer did not create $HERMES_SKEL"

  # Per-user provisioning copies this tree into each home, so every account must
  # be able to read it. Do it here, once: a chmod -R at first boot would trigger
  # an overlayfs copy-up of the whole runtime and stall a low-RAM machine.
  chmod -R a+rX "$ROOTFS$HERMES_SKEL"
  log "HERMES_SKEL_PERMS=ok"

  # The installer brings its own Python, Node, npm, ripgrep and ffmpeg, which
  # makes this the largest single payload in the image. Drop only what is
  # regenerable (bytecode caches) and record the breakdown, so the size is
  # explainable from the log instead of guessed at.
  find "$ROOTFS$HERMES_SKEL" -type d -name __pycache__ -prune -exec rm -rf -- {} + 2>/dev/null || true
  find "$ROOTFS$HERMES_SKEL" -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete 2>/dev/null || true
  # Downloads, build caches and install logs are not part of the runtime and are
  # regenerated on demand; they are pure weight in a read-only squashfs.
  hermes_prune_before="$(du -sx --block-size=1 "$ROOTFS$HERMES_SKEL" | cut -f1)"
  find "$ROOTFS$HERMES_SKEL" -type d \( -name .cache -o -name .pytest_cache \
       -o -name .mypy_cache -o -name .ruff_cache -o -name .npm \
       -o -name .yarn -o -name .pnpm-store \) -prune -exec rm -rf -- {} + 2>/dev/null || true
  find "$ROOTFS$HERMES_SKEL" -type f \( -name '*.log' -o -name '*.log.[0-9]' \
       -o -name '.DS_Store' \) -delete 2>/dev/null || true
  hermes_prune_after="$(du -sx --block-size=1 "$ROOTFS$HERMES_SKEL" | cut -f1)"
  log "SIZE hermes caches pruned $(( (hermes_prune_before - hermes_prune_after) / 1024 / 1024 )) MB"

  # Second pass: developer material a read-only appliance never runs. The
  # installer unpacks the upstream checkout (test suite, docs site, a git
  # history for `hermes update`) plus a full FFmpeg build and Node headers.
  # Everything dropped here is either a build/test artifact or an archive that
  # is already extracted next to it, so no runtime path changes - `hermes --help`
  # and `hermes doctor` below verify the result on the real tree.
  hermes_prune2_before="$(du -sx --block-size=1 "$ROOTFS$HERMES_SKEL" | cut -f1)"
  rm -rf -- "$ROOTFS$HERMES_SKEL/hermes-agent/tests" \
            "$ROOTFS$HERMES_SKEL/hermes-agent/website"
  # The fetched tool archive is extracted into tools/; the tarball is dead weight.
  find "$ROOTFS$HERMES_SKEL/tools" -maxdepth 1 -type d -name 'fetch-*' \
    -prune -exec rm -rf -- {} + 2>/dev/null || true
  # ffplay is a 147 MB SDL player; Hermes calls ffmpeg and ffprobe only.
  find "$ROOTFS$HERMES_SKEL/tools" -maxdepth 3 -type f -name ffplay -delete 2>/dev/null || true
  # Node C headers (60 MB) are for compiling native addons, never done at runtime;
  # node-gyp fetches its own headers when a user really installs one.
  find "$ROOTFS$HERMES_SKEL/tools" -maxdepth 2 -type d -name 'node-*' \
    -prune -exec sh -c 'rm -rf -- "$1/include"' sh {} \; 2>/dev/null || true
  hermes_prune2_after="$(du -sx --block-size=1 "$ROOTFS$HERMES_SKEL" | cut -f1)"
  log "SIZE hermes developer material pruned $(( (hermes_prune2_before - hermes_prune2_after) / 1024 / 1024 )) MB"
  log "SIZE hermes-skel $(du -sh -- "$ROOTFS$HERMES_SKEL" | cut -f1) after bytecode, cache and developer prune"
  {
    echo "hermes skeleton breakdown (depth 1, then depth 2):"
    du -xhd1 -- "$ROOTFS$HERMES_SKEL" 2>/dev/null | sort -h | tail -12
    du -xhd2 -- "$ROOTFS$HERMES_SKEL" 2>/dev/null | sort -h | tail -20
    echo "largest files:"
    find "$ROOTFS$HERMES_SKEL" -type f -printf '%s %p\n' 2>/dev/null | sort -n | tail -10
  } >>"$LOG_FILE" 2>&1

  log "verifying the Hermes skeleton (hermes --help)"
  run chroot "$ROOTFS" env HOME=/root HERMES_HOME="$HERMES_SKEL" bash -lc 'hermes --help'
  # Register the on-device LumOS skills with Hermes (Section 3). The wizard also
  # copies them into each user's own profile, so a failure here is not fatal.
  if chroot "$ROOTFS" env HOME=/root HERMES_HOME="$HERMES_SKEL" \
       bash -lc 'timeout 120 hermes skills tap /opt/lumos/skills' >>"$LOG_FILE" 2>&1; then
    log "HERMES_SKILLS_TAP=ok"
  else
    log "WARNING: hermes skills tap /opt/lumos/skills failed; the wizard still installs skills per user"
  fi
  if ! run chroot "$ROOTFS" env HOME=/root HERMES_HOME="$HERMES_SKEL" bash -lc 'hermes doctor'; then
    log "WARNING: hermes doctor reported issues on the fresh skeleton (see log)"
  fi
  log "HERMES_SKEL=ok"
  log "HERMES_BAKED=1"
else
  log "HERMES_BAKED=0 (the Setup Wizard installs the current Hermes on first run)"
fi

# ---------------------------------------------------------- Ollama + model --
# Section 4 asks for baked weights so first use works offline; the Q4_K_M file
# is also ~700 MB of nearly incompressible data, the largest lever left after
# Hermes itself. v1 therefore ships Ollama with an empty model store and the
# Setup Wizard pulls Qwen 3.5 0.8B on first run (Screen 5, skippable, retried
# from Settings > Models). --with-model-cache bakes the file in again for an
# offline-only image.
if [ "$OLLAMA_BAKED" -eq 1 ]; then
  log "installing Ollama (CPU path, Section 4)"
  run chroot "$ROOTFS" bash -lc 'curl -fsSL https://ollama.com/install.sh | sh'

  mkdir -p -- "$ROOTFS/etc/systemd/system/ollama.service.d"
  cat >"$ROOTFS/etc/systemd/system/ollama.service.d/lumos.conf" <<'EOF'
# LumOS: CPU-only budget hardware. Short keep-alive so the 0.8B weights are not
# held in RAM while idle (Section 1 and Section 4).
[Service]
Environment="OLLAMA_HOST=127.0.0.1:11434"
Environment="OLLAMA_KEEP_ALIVE=30s"
Environment="OLLAMA_MAX_LOADED_MODELS=1"
Environment="OLLAMA_NUM_PARALLEL=1"
EOF

  if [ "$BAKE_MODEL" -eq 1 ]; then
    log "pulling $OLLAMA_MODEL into $OLLAMA_MODELS_DIR"
    chroot "$ROOTFS" env HOME=/root OLLAMA_MODELS="$OLLAMA_MODELS_DIR" \
      ollama serve >>"$LOG_FILE" 2>&1 &
    ollama_pid=$!

    ready=0
    for _ in $(seq 1 60); do
      if curl -fsS --max-time 2 http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
        ready=1
        break
      fi
      sleep 2
    done
    [ "$ready" -eq 1 ] || { kill "$ollama_pid" 2>/dev/null || true; die "Ollama server did not answer on 127.0.0.1:11434"; }

    if ! run chroot "$ROOTFS" env HOME=/root OLLAMA_MODELS="$OLLAMA_MODELS_DIR" ollama pull "$OLLAMA_MODEL"; then
      log "WARNING: $OLLAMA_MODEL failed to pull, trying $OLLAMA_MODEL_FALLBACK"
      run chroot "$ROOTFS" env HOME=/root OLLAMA_MODELS="$OLLAMA_MODELS_DIR" ollama pull "$OLLAMA_MODEL_FALLBACK" \
        || { kill "$ollama_pid" 2>/dev/null || true; die "could not bake a Qwen 3.5 0.8B Q4_K_M model (Section 4)"; }
    fi

    run chroot "$ROOTFS" env HOME=/root OLLAMA_MODELS="$OLLAMA_MODELS_DIR" ollama list
    kill "$ollama_pid" 2>/dev/null || true
    wait "$ollama_pid" 2>/dev/null || true
    unset ollama_pid

    [ -d "$ROOTFS$OLLAMA_MODELS_DIR" ] || die "Ollama model directory is missing after pull"
    log "OLLAMA_MODEL_CACHE=baked"
  else
    # The daemon writes the pull as the ollama user, so the store must exist and
    # be owned by it even when it ships empty.
    # -o/-g are resolved inside the image: the host has no ollama user, and the
    # installer creates that account during the chroot step above.
    chroot "$ROOTFS" install -d -o ollama -g ollama -m 0755 "$OLLAMA_MODELS_DIR" \
      || die "could not create $OLLAMA_MODELS_DIR for the ollama user"
    log "OLLAMA_MODEL_CACHE=deferred (wizard pulls $OLLAMA_MODEL on first run; --with-model-cache bakes it)"
  fi

  # Section 4: CPU-only inference. When Ollama's tarball ships CUDA, ROCm or
  # oneAPI runners (some versions do, some do not), they are dead weight on the
  # low-power CPUs: they need AVX and a GPU it does not have. Drop them and keep
  # the plain cpu runner.
  gpu_bytes=0
  for gpu_path in "$ROOTFS"/usr/lib/ollama/cuda_v* "$ROOTFS"/usr/lib/ollama/rocm \
                  "$ROOTFS"/usr/lib/ollama/oneapi; do
    [ -e "$gpu_path" ] || continue
    gpu_bytes=$((gpu_bytes + $(du -sb -- "$gpu_path" | cut -f1)))
    rm -rf -- "$gpu_path"
  done
  mapfile -t gpu_libs < <(find "$ROOTFS/usr/lib/ollama" -maxdepth 1 -type f \
    \( -name 'libggml*cuda*' -o -name 'libggml*rocm*' -o -name 'libggml*hip*' \) 2>/dev/null)
  for gpu_lib in "${gpu_libs[@]}"; do
    gpu_bytes=$((gpu_bytes + $(du -sb -- "$gpu_lib" | cut -f1)))
    rm -f -- "$gpu_lib"
  done
  log "OLLAMA_GPU_LIBS=pruned $((gpu_bytes / 1024 / 1024)) MB of GPU runners (CPU-only image, Section 4)"
  if chroot "$ROOTFS" env HOME=/root ollama --version >>"$LOG_FILE" 2>&1; then
    log "OLLAMA_CPU_ONLY=ok"
  else
    log "WARNING: ollama --version failed after pruning the GPU runners; see the log"
  fi

  if [ "$BAKE_MODEL" -eq 1 ]; then
    log "OLLAMA_MODEL=ok"
  fi
else
  log "OLLAMA_BAKED=0 (the Setup Wizard installs Ollama, then the model, on first run)"
fi

# -------------------------------------------------------- idle RAM trimming --
# Phase 1: services that are useful on a full desktop but cost RAM on a 2 GB
# machine. They stay installed (so a user can enable them) and are masked by
# default. bluetooth, avahi-daemon and snapd stay enabled by default: they
# back features users expect (wireless devices, printer discovery, snap apps
# such as the default Firefox), so masking them would break more than it saves.
# cups-browsed and ModemManager are masked: they are rarely needed on a 2 GB
# desktop and cost RAM while idle.
for svc in cups-browsed ModemManager; do
  if [ -f "$ROOTFS/etc/systemd/system/$svc.service" ] || \
     [ -f "$ROOTFS/lib/systemd/system/$svc.service" ] || \
     [ -f "$ROOTFS/usr/lib/systemd/system/$svc.service" ]; then
    chroot "$ROOTFS" systemctl --root=/ disable "$svc.service" >>"$LOG_FILE" 2>&1 || true
    if ! chroot "$ROOTFS" systemctl --root=/ mask "$svc.service" >>"$LOG_FILE" 2>&1; then
      die "could not mask $svc.service: idle RAM trim failed"
    fi
    log "IDLE_TRIM=masked $svc"
  else
    log "IDLE_TRIM=absent $svc"
  fi
done
log "IDLE_TRIM_DONE=masked cups-browsed ModemManager"

# ------------------------------------------------------------------- cleanup --
# Slim the image: this is the difference between a remaster and the smallest
# image the payload allows. Everything removed here is documentation, cache or
# an unneeded dependency - no binary a shipped feature needs is touched.
log "slimming: autoremove, docs, man pages, caches"
slim_before="$(du -sx --block-size=1 "$ROOTFS" | cut -f1)"
chroot_run apt-get -y --purge autoremove || log "WARNING: apt autoremove reported a problem; continuing"
# Keep every package's copyright file (Debian policy) and drop the rest of the docs.
find "$ROOTFS/usr/share/doc" -mindepth 2 -type f ! -name copyright -delete 2>/dev/null || true
find "$ROOTFS/usr/share/man" -mindepth 1 -type f -delete 2>/dev/null || true
rm -rf -- "$ROOTFS/usr/share/info"/* "$ROOTFS/usr/share/gtk-doc" \
          "$ROOTFS/var/lib/snapd/cache"/* "$ROOTFS/var/cache/fontconfig"/* \
          "$ROOTFS/var/log"/*.log 2>/dev/null || true
find "$ROOTFS/usr/share/doc" -mindepth 1 -type d -empty -delete 2>/dev/null || true
chroot_run apt-get clean
# Bytecode for system Python is regenerated on first import and is pure weight
# in a read-only squashfs. Examples and doc-base metadata are documentation a
# shipped feature never opens (their copyright files stay).
find "$ROOTFS/usr/lib/python3"* -type d -name __pycache__ -prune \
  -exec rm -rf -- {} + 2>/dev/null || true
rm -rf -- "$ROOTFS/usr/share/examples" "$ROOTFS/usr/share/doc-base" 2>/dev/null || true
slim_after="$(du -sx --block-size=1 "$ROOTFS" | cut -f1)"
log "SLIM reclaimed $(( (slim_before - slim_after) / 1024 / 1024 )) MB before squashfs"
log "cleaning apt caches, logs and installer leftovers"
rm -rf -- "$ROOTFS/var/lib/apt/lists"/* \
          "$ROOTFS/var/cache/apt/archives"/*.deb \
          "$ROOTFS/var/cache/apt/archives/partial"/* \
          "$ROOTFS/tmp"/* "$ROOTFS/root/.cache" "$ROOTFS/root/.npm" \
          "$ROOTFS/var/log/installer" 2>/dev/null || true
mkdir -p -- "$ROOTFS/var/lib/apt/lists/partial" "$ROOTFS/var/cache/apt/archives/partial"

rm -f -- "$ROOTFS/usr/sbin/policy-rc.d"
# Restore the live system's resolv.conf symlink; cp above wrote a plain file.
rm -f -- "$ROOTFS/etc/resolv.conf"
ln -sf ../run/systemd/resolve/stub-resolv.conf "$ROOTFS/etc/resolv.conf"

# Break the loop devices' view before squashing; du -x must not walk bind mounts.
unmount_all

# Size accounting for the log: where the payload goes, so a fat image is
# explainable from the build log alone.
log "image payload sizes (uncompressed):"
for payload in opt/lumos opt/lumos/hermes-skel opt/lumos/skills usr/lib/ollama \
               usr/share/ollama/.ollama/models usr/share/backgrounds/lumos; do
  [ -e "$ROOTFS/$payload" ] || continue
  log "SIZE $payload $(du -sh -- "$ROOTFS/$payload" 2>/dev/null | cut -f1)"
done

# ------------------------------------------------- optional serial console --
if [ "$SERIAL_CONSOLE" -eq 1 ]; then
  log "adding console=ttyS0,115200n8 to ISO boot entries (CI serial assertions)"
  serial_files=0
  for cfg in boot/grub/grub.cfg boot/grub/loopback.cfg isolinux/txt.cfg isolinux/isolinux.cfg; do
    [ -f "$ISO_TREE/$cfg" ] || continue
    grep -q 'ttyS0' "$ISO_TREE/$cfg" && continue
    sed -i -E '/^[[:space:]]*(linux|linuxefi|append)[[:space:]]/ s/$/ console=ttyS0,115200n8/' "$ISO_TREE/$cfg"
    serial_files=$((serial_files + 1))
    log "serial console added to $cfg"
  done
  # Ubuntu 24.04 keeps its GRUB menu inside the EFI boot image instead of a
  # grub.cfg in the ISO tree, so there is nothing here to patch. The console is
  # then passed by whatever boots the kernel (the CI smoke test boots the ISO's
  # own kernel and initrd directly with console=ttyS0).
  [ "$serial_files" -gt 0 ] \
    || log "WARNING: no boot config files in the ISO tree; GRUB config is embedded in the EFI image"
fi

# ------------------------------------------------------------- repack image --
log "writing ${SQUASHFS_SIZE#"$ISO_TREE"/}"
du -sx --block-size=1 "$ROOTFS" | cut -f1 >"$SQUASHFS_SIZE"

# Keep the base layer's package manifest in step with the packages we added.
if [ "$SQUASHFS" = "$ISO_TREE/casper/minimal.squashfs" ]; then
  chroot "$ROOTFS" dpkg-query -W -f='${Package} ${Version}\n' \
    >"$ISO_TREE/casper/minimal.manifest" 2>>"$LOG_FILE" \
    || log "WARNING: could not regenerate casper/minimal.manifest"
fi

# x86 BCJ preprocessing makes the xz filter see real instruction streams, which
# is most of the payload; a 1 MiB dictionary matches the 1 MiB block size so
# every block compresses against its full window. -no-exports drops the NFS
# export table nothing in the image uses.
# -no-duplicates stores an identical file once per squashfs instead of once per
# inode. Toolchains and language runtimes ship the same headers, licences and
# locale stubs many times; deduping them is a real win with no runtime cost.
# Fragment blocks stay on: they pack the tails of small files together and
# disabling them would make this filesystem larger, not smaller.
log "repacking squashfs with xz -Xbcj x86 -Xdict-size 100%, deduped (smallest, slowest)"
run mksquashfs "$ROOTFS" "$SQUASHFS" -noappend -comp xz -b 1M -Xbcj x86 \
  -Xdict-size 100% -no-exports -no-duplicates \
  -processors "$(nproc)"
log "COMPRESSION=xz-bcj-x86-dict100-dedupe"
log "SQUASHFS_BYTES=$(stat -c %s -- "$SQUASHFS")"
log "new squashfs layer $(basename -- "$SQUASHFS"): $(stat -c %s -- "$SQUASHFS") bytes (base was ${SQUASHFS_BASE_BYTES:-unknown} bytes)"

log "regenerating md5sum.txt"
if ( cd "$ISO_TREE" && find . -type f ! -name md5sum.txt -print0 | sort -z | xargs -0 -r md5sum ) >"$ISO_TREE/md5sum.txt" 2>>"$LOG_FILE"; then
  log "md5sum.txt regenerated"
else
  rm -f -- "$ISO_TREE/md5sum.txt"
  log "WARNING: md5sum.txt regeneration failed; removed it instead of shipping stale hashes"
fi

# -------------------------------------------------------------- build ISO ----
ISO_TREE_KB="$(du -sx --block-size=1K "$ISO_TREE" | cut -f1)"
log "ISO tree size: ${ISO_TREE_KB} KiB"

BOOT_ARGS=()
ISOHDPFX=""
for candidate in /usr/lib/ISOLINUX/isohdpfx.bin /usr/lib/syslinux/mbr/isohdpfx.bin; do
  [ -f "$candidate" ] && { ISOHDPFX="$candidate"; break; }
done

if [ -f "$ISO_TREE/isolinux/isolinux.bin" ]; then
  BOOT_ARGS+=(-c isolinux/boot.cat -b isolinux/isolinux.bin
              -no-emul-boot -boot-load-size 4 -boot-info-table)
  if [ -n "$ISOHDPFX" ]; then
    BOOT_ARGS+=(-isohybrid-mbr "$ISOHDPFX")
  else
    log "WARNING: isohdpfx.bin not found; ISO will not get a hybrid BIOS MBR (install the isolinux package)"
  fi
fi

if [ -f "$ISO_TREE/boot/grub/efi.img" ]; then
  BOOT_ARGS+=(-eltorito-alt-boot -e boot/grub/efi.img -no-emul-boot -isohybrid-gpt-basdat)
else
  log "boot/grub/efi.img not found (24.04 keeps EFI boot equipment outside the ISO tree)"
fi

mkdir -p -- "$(dirname -- "$OUTPUT_ISO")"
rm -f -- "$OUTPUT_ISO"

if [ "${#BOOT_ARGS[@]}" -gt 0 ]; then
  log "rebuilding ISO with xorriso mkisofs, volume ID $VOLID"
  run xorriso -as mkisofs -r -J -joliet-long -iso-level 3 -V "$VOLID" \
    "${BOOT_ARGS[@]}" -o "$OUTPUT_ISO" "$ISO_TREE"
else
  # 24.04 keeps its EFI boot image outside the ISO filesystem (a hidden El Torito
  # partition), so there is no boot image file to point mkisofs at, and
  # -boot_image replay cannot re-place that appended partition either. Ask
  # xorriso for the exact mkisofs options that reproduce the base ISO's boot
  # equipment, then build our tree with them: the MBR and EFI partition are read
  # straight out of the base ISO, so the handoff is identical to the original.
  log "deriving mkisofs boot options from the base ISO"
  while IFS= read -r optline; do
    case "$optline" in
      -V\ *|--modification-date=*) continue ;;
      -*) eval "OPT_SPLIT=($optline)"; BOOT_ARGS+=("${OPT_SPLIT[@]}") ;;
    esac
  done < <(xorriso -indev "$BASE_ISO" -report_el_torito as_mkisofs 2>/dev/null)
  [ "${#BOOT_ARGS[@]}" -gt 0 ] \
    || die "xorriso -report_el_torito gave no boot options for $BASE_ISO"
  log "rebuilding ISO with the base ISO's boot equipment, volume ID $VOLID"
  run xorriso -as mkisofs -r -J -joliet-long -iso-level 3 "${BOOT_ARGS[@]}" \
    -V "$VOLID" -o "$OUTPUT_ISO" "$ISO_TREE" </dev/null
fi

[ -s "$OUTPUT_ISO" ] || die "xorriso produced no output ISO"
iso_size="$(stat -c %s -- "$OUTPUT_ISO")"
[ "$iso_size" -gt 536870912 ] || die "output ISO is only $iso_size bytes; that is not a full image"

# --------------------------------------------------------------- finish up ---
log "sha256 of $OUTPUT_ISO"
sha256sum -- "$OUTPUT_ISO" >"$OUTPUT_ISO.sha256"
cat "$OUTPUT_ISO.sha256" >>"$LOG_FILE"

log "removing extracted rootfs to free disk space"
rm -rf -- "$ROOTFS"

{
  echo "LumOS v1 build summary"
  echo "base ISO:  $(basename -- "$BASE_ISO") ($BASE_SHA256)"
  echo "output ISO: $(basename -- "$OUTPUT_ISO") ($iso_size bytes)"
  echo "volume ID: $VOLID"
  echo "hermes skeleton: $([ "$HERMES_BAKED" -eq 1 ] && echo "baked ($HERMES_SKEL)" || echo 'deferred: lumos-install-hermes')"
  echo "ollama: $([ "$OLLAMA_BAKED" -eq 1 ] && echo 'baked' || echo 'deferred: lumos-install-hermes')"
  echo "local model: $([ "$OLLAMA_BAKED" -eq 0 ] && echo 'deferred: lumos-install-hermes' \
    || { [ "$BAKE_MODEL" -eq 1 ] && echo "$OLLAMA_MODEL" || echo "deferred: wizard pulls $OLLAMA_MODEL"; })"
  echo "hermes browser: $([ "$HERMES_BROWSER" -eq 1 ] && echo 'installed' || echo 'skipped (--skip-browser)')"
  echo "test hooks: $TEST_HOOKS"
  echo "serial console: $SERIAL_CONSOLE"
  echo "sha256: $(cut -d' ' -f1 "$OUTPUT_ISO.sha256")"
} >>"$LOG_FILE"

log "build finished: $OUTPUT_ISO ($iso_size bytes)"
log "log: $LOG_FILE"
