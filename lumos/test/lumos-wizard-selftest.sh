#!/bin/sh
# SPDX-License-Identifier: MIT
# LumOS Setup Wizard selftest, guest side (CI only).
#
# Runs inside the built image, booted by QEMU with lumos.selftest=1 on the
# kernel command line. It mounts the second disk the CI job attaches (ext4,
# label lumos-selftest), starts a private Xvfb display and drives the real
# wizard through the ten screens, capturing a PNG per screen plus a report.
#
# Phase 1 walks screens 0-4 and leaves the saved state on screen 5, then
# reboots the guest. Phase 2 runs after the reboot, asserts the wizard resumes
# on screen 5 (rather than starting over) and walks screens 5-9. The state and
# the screenshots live on the attached disk, so they really do survive the
# reboot, and the CI job reads them back from the disk image afterwards.
#
# Phase 2 then runs lumos-install-hermes against the local fixture, because the
# image ships no agent: the install happens on first run, not at build time.
set -eu

LABEL=lumos-selftest
SHARE=/run/lumos-selftest
WIZARD=/usr/local/bin/lumos-setup-wizard

say() {
  for dev in /dev/ttyS0 /dev/console; do
    [ -w "$dev" ] && printf '%s\n' "$1" >"$dev" 2>/dev/null || true
  done
  printf '%s\n' "$1"
}

mkdir -p "$SHARE"
if mountpoint -q "$SHARE"; then
  umount -l "$SHARE" 2>/dev/null || true
fi

disk="$(blkid -L "$LABEL" 2>/dev/null || true)"
if [ -z "$disk" ]; then
  say "WIZARD_SELFTEST_DISK=missing"
  exit 1
fi
if ! mount -t ext4 "$disk" "$SHARE"; then
  say "WIZARD_SELFTEST_MOUNT=failed"
  exit 1
fi
say "WIZARD_SELFTEST_DISK=ok $disk"

export HOME="$SHARE/home"
export XDG_RUNTIME_DIR="$SHARE/xdg"
export DISPLAY=:77
export LANG=C.UTF-8 LC_ALL=C.UTF-8
mkdir -p "$HOME" "$SHARE/screenshots" "$XDG_RUNTIME_DIR"
chmod 0700 "$XDG_RUNTIME_DIR"

if [ ! -x "$WIZARD" ]; then
  say "WIZARD_SELFTEST_WIZARD=missing $WIZARD"
  exit 1
fi

# A fixed, private display: nothing here touches the real live session.
Xvfb :77 -screen 0 1280x800x24 -nolisten tcp -ac >"$SHARE/xvfb.log" 2>&1 &
xvfb_pid=$!
ready=0
for _ in $(seq 1 100); do
  [ -S /tmp/.X11-unix/X77 ] && { ready=1; break; }
  sleep 0.2
done
if [ "$ready" -ne 1 ]; then
  say "WIZARD_SELFTEST_XVFB=failed"
  kill "$xvfb_pid" 2>/dev/null || true
  exit 1
fi
say "WIZARD_SELFTEST_XVFB=ok"

# Compressed RAM swap is what lets the desktop, Xvfb and the wizard share 2 GB.
# The unit is generic and runs on the live medium too; report whether it came up.
if swapon --show=NAME --noheadings 2>/dev/null | grep -q '^/dev/zram0$'; then
  say "LUMOS_ZRAM=ok $(swapon --show=NAME,SIZE --noheadings 2>/dev/null | grep '^/dev/zram0' | tr -s ' ' || true)"
else
  say "LUMOS_ZRAM=unavailable"
fi

if [ ! -f "$SHARE/phase1.done" ]; then
  say "WIZARD_SELFTEST_PHASE=1"
  python3 "$WIZARD" --selftest "$SHARE/screenshots" --selftest-until 4 \
    || say "WIZARD_SELFTEST_PHASE1_RC=failed"
  sync
  : >"$SHARE/phase1.done"
  sync
  kill "$xvfb_pid" 2>/dev/null || true
  umount "$SHARE" 2>/dev/null || true
  say "WIZARD_SELFTEST_REBOOT=requested"
  sync
  systemctl --no-block reboot || reboot -f || true
  exit 0
fi

say "WIZARD_SELFTEST_PHASE=2"
python3 "$WIZARD" --selftest "$SHARE/screenshots" --selftest-until 9 --selftest-expect 5 \
  || say "WIZARD_SELFTEST_PHASE2_RC=failed"

# The Control Center, on the same private display and the image's own GTK
# theme. The wizard paints itself entirely from LumOS's stylesheet; the Control
# Center's tabs, buttons and scrollbars come from the desktop theme, so this is
# the pass that shows what the machine actually looks like.
CC=/usr/local/bin/lumos-control-center
if [ -x "$CC" ]; then
  THEME=""
  for name in Greybird Greybird-dark Adwaita; do
    if [ -d "/usr/share/themes/$name" ]; then
      THEME="$name"
      break
    fi
  done
  say "WIZARD_SELFTEST_CC_THEME=${THEME:-default}"
  rm -f "$SHARE/screenshots/control-center-report.txt"
  if [ -n "$THEME" ]; then
    GTK_THEME="$THEME" python3 "$CC" --selftest "$SHARE/screenshots" \
      >"$SHARE/control-center.out" 2>&1 || say "CONTROL_CENTER_SELFTEST=failed"
  else
    python3 "$CC" --selftest "$SHARE/screenshots" \
      >"$SHARE/control-center.out" 2>&1 || say "CONTROL_CENTER_SELFTEST=failed"
  fi
  if grep -q '^CC_SELFTEST_RESULT=ok' "$SHARE/screenshots/control-center-report.txt" 2>/dev/null; then
    say "CONTROL_CENTER_SELFTEST=ok"
  else
    say "CONTROL_CENTER_SELFTEST=failed"
    tail -20 "$SHARE/control-center.out" 2>/dev/null || true
  fi
  cp -a "$SHARE/control-center.out" "$SHARE/screenshots/" 2>/dev/null || true
else
  say "CONTROL_CENTER_SELFTEST=missing $CC"
fi

# The finished image ships no Hermes: the agent is installed on first run by
# lumos-install-hermes. The guest has no network, so the path is proven against
# the local fixture the build installs with --test-hooks. That covers the pin
# check, the disk preflight, the pending queue and resume-after-reboot
# (download -> hash -> run -> verify -> record); only the real 2 GB fetch and a
# real reboot in the middle of it are out of CI's reach.
HELPER=/usr/local/lib/lumos/lumos-install-hermes
STATUS=/var/lib/lumos/install.status
PENDING=/var/lib/lumos/pending
if [ -x "$HELPER" ] && [ -r /etc/lumos/install.conf ]; then
  say "WIZARD_SELFTEST_INSTALLER=start"
  rm -rf /opt/lumos/hermes-skel
  rm -f "$PENDING" "$STATUS" /var/lib/lumos/attempts.*
  : >"$SHARE/installer.log"

  # 1. A download that does not match its pinned hash is refused before it runs.
  cp /etc/lumos/install.conf /tmp/lumos-bad-pin.conf
  printf 'HERMES_INSTALLER_SHA256=%s\n' "$(printf '%064d' 0)" >>/tmp/lumos-bad-pin.conf
  if "$HELPER" --component hermes --conf /tmp/lumos-bad-pin.conf \
       >>"$SHARE/installer.log" 2>&1; then
    say "WIZARD_SELFTEST_PINS=failed wrong-pin-accepted"
  elif [ -e /opt/lumos/hermes-skel/bin/hermes ]; then
    say "WIZARD_SELFTEST_PINS=failed installer-ran"
  elif ! grep -qx hermes "$PENDING" 2>/dev/null; then
    say "WIZARD_SELFTEST_PINS=failed not-queued"
  else
    say "WIZARD_SELFTEST_PINS=ok"
  fi

  # 2. A full disk is reported before a byte is downloaded.
  cp /etc/lumos/install.conf /tmp/lumos-no-space.conf
  printf 'LUMOS_FREE_MB_REQUIRED=99999999\n' >>/tmp/lumos-no-space.conf
  if "$HELPER" --component hermes --preflight --conf /tmp/lumos-no-space.conf \
       >>"$SHARE/installer.log" 2>&1; then
    say "WIZARD_SELFTEST_PREFLIGHT=failed"
  elif grep -q "Not enough disk space" "$STATUS" 2>/dev/null; then
    say "WIZARD_SELFTEST_PREFLIGHT=ok"
  else
    say "WIZARD_SELFTEST_PREFLIGHT=failed no-reason"
  fi

  # 3. The queued component finishes on resume, clears the queue and records a
  #    verified install (the wizard's "Resume download" runs the same mode).
  if "$HELPER" --resume >>"$SHARE/installer.log" 2>&1 \
     && [ -x /opt/lumos/hermes-skel/bin/hermes ] \
     && /opt/lumos/hermes-skel/bin/hermes --version | grep -q hermes-fixture \
     && [ ! -e "$PENDING" ] \
     && grep -q '"installer_verified": true' /var/lib/lumos/install.json; then
    say "WIZARD_SELFTEST_RESUME=ok"
    say "WIZARD_SELFTEST_INSTALLER=ok"
  else
    say "WIZARD_SELFTEST_RESUME=failed"
    say "WIZARD_SELFTEST_INSTALLER=failed"
    tail -40 /var/lib/lumos/install.log >>"$SHARE/installer.log" 2>/dev/null || true
  fi
  cp -a "$STATUS" "$SHARE/installer-status.json" 2>/dev/null || true
  cp -a /var/lib/lumos/install.json "$SHARE/install.json" 2>/dev/null || true
  rm -f /tmp/lumos-bad-pin.conf /tmp/lumos-no-space.conf
  # Leave the image as it shipped: the screenshots were already taken.
  rm -rf /opt/lumos/hermes-skel
else
  say "WIZARD_SELFTEST_INSTALLER=missing"
fi
kill "$xvfb_pid" 2>/dev/null || true
sync
: >"$SHARE/selftest-done"
sync
say "WIZARD_SELFTEST_DONE=ok"
exit 0
