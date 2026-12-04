#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
#
# Build the offline Hermes bundle for LumOS v1.
#
# The ISO no longer carries Hermes (the Setup Wizard downloads the current
# version on first run). This script produces the optional offline path: a
# pruned hermes-skel archive that a user can put on a USB stick and hand to the
# wizard's "Install from file..." button, or install with
#   pkexec /usr/local/lib/lumos/lumos-install-hermes --component hermes --from-file FILE
#
# Usage: bash scripts/build-hermes-bundle.sh --out DIR [--skip-prune]
# Run as root inside the runner (the installer writes with ownership that is
# then chown-ed back to root before packaging).
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"

OUT_DIR="$REPO_ROOT/bundle"
LOG_FILE="${LUMOS_BUNDLE_LOG:-$REPO_ROOT/BUNDLE-LOG.txt}"
SKIP_PRUNE=0
STAGE="${LUMOS_BUNDLE_STAGE:-/tmp/lumos-hermes-bundle}"
NAME="hermes-skel"
INSTALLER_URL="https://hermes-agent.nousresearch.com/install.sh"
# A local script instead of the downloaded one, so the bundle path can be
# exercised without a 2 GB network install (scripts/test-hermes-bundle.sh).
INSTALLER_SOURCE="${LUMOS_BUNDLE_INSTALLER:-}"

usage() {
  sed -n '9,16p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
  exit "${1:-0}"
}

log() {
  local line
  line="[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"
  printf '%s\n' "$line" >>"$LOG_FILE"
  printf '%s\n' "$line" >&2
}

die() { log "FATAL: $*"; exit 2; }
trap 'log "FATAL: bundle build failed on line $LINENO"' ERR

while [ $# -gt 0 ]; do
  case "$1" in
    --out) OUT_DIR="${2:?--out needs a path}"; shift 2 ;;
    --stage) STAGE="${2:?--stage needs a path}"; shift 2 ;;
    --installer) INSTALLER_SOURCE="${2:?--installer needs a path}"; shift 2 ;;
    --skip-prune) SKIP_PRUNE=1; shift ;;
    -h|--help) usage 0 ;;
    *) printf 'Unknown option: %s\n\n' "$1" >&2; usage 1 ;;
  esac
done

mkdir -p -- "$OUT_DIR" "$(dirname -- "$LOG_FILE")"
: >"$LOG_FILE"

log "LumOS offline Hermes bundle"
log "stage=$STAGE out=$OUT_DIR"

rm -rf -- "$STAGE"
mkdir -p -- "$STAGE/$NAME"

log "installing Hermes into the staging skeleton with the installer (--skip-browser)"
# A throwaway HOME: the installer writes a PATH line into ~/.bashrc/.profile and
# publishes its command in ~/.local/bin, and none of that belongs in the real
# root home (or in a runner that is not root).
BUNDLE_HOME="$STAGE/home"
rm -rf -- "$BUNDLE_HOME"
mkdir -p -- "$BUNDLE_HOME"
if [ -n "$INSTALLER_SOURCE" ]; then
  [ -f "$INSTALLER_SOURCE" ] || die "no installer at $INSTALLER_SOURCE"
  cp -- "$INSTALLER_SOURCE" "$STAGE/install.sh"
  log "installer: local copy of $INSTALLER_SOURCE"
else
  curl -fsSL --retry 3 --retry-delay 5 --retry-connrefused \
    --connect-timeout 30 -o "$STAGE/install.sh" "$INSTALLER_URL" \
    || die "could not download the Hermes installer"
fi
sha256sum "$STAGE/install.sh" | tee -a "$LOG_FILE" >"$STAGE/installer.sha256"

# The installer reads HERMES_INSTALL_DIR (or --dir); INSTALL_DIR is just its
# own local variable and is silently ignored, which used to leave the tree in
# $HERMES_HOME/hermes-agent and the command in $HOME/.local/bin. Point both at
# the staging skeleton explicitly.
if ! env HOME="$BUNDLE_HOME" LANG=C.UTF-8 LC_ALL=C.UTF-8 \
     HERMES_HOME="$STAGE/$NAME" HERMES_INSTALL_DIR="$STAGE/$NAME/hermes-agent" \
     bash "$STAGE/install.sh" --skip-browser --non-interactive 2>&1 | tee -a "$LOG_FILE"; then
  die "Hermes installer failed while building the bundle"
fi

# Where the installer puts the executable differs by version: the agent tree
# keeps its launchers in hermes-agent/.hermes/bin, and the installer also
# publishes a command in ~/.local/bin. Find any of them, then give the skeleton
# one relocatable entry point at bin/hermes, because the whole skeleton is
# copied to a different path on the target machine.
found=""
for candidate in "$STAGE/$NAME/bin/hermes" "$STAGE/$NAME/hermes" \
                 "$STAGE/$NAME/hermes-agent/.hermes/bin/hermes" \
                 "$STAGE/$NAME/hermes-agent/hermes" \
                 "$BUNDLE_HOME/.local/bin/hermes"; do
  if [ -x "$candidate" ]; then
    found="$candidate"
    break
  fi
done
[ -n "$found" ] || die "the installer produced no hermes executable under $STAGE/$NAME"
log "hermes executable: $found"

if [ "$found" != "$STAGE/$NAME/bin/hermes" ]; then
  mkdir -p -- "$STAGE/$NAME/bin"
  cat >"$STAGE/$NAME/bin/hermes" <<'WRAPPER'
#!/bin/sh
# LumOS skeleton launcher. The staging tree is copied to ~/.hermes (or used in
# place at /opt/lumos/hermes-skel), so resolve the tree from this script's own
# location instead of the absolute path it was built under.
set -u
self=$0
case "$self" in
  */*) root=$(CDPATH= cd -- "$(dirname -- "$self")/.." 2>/dev/null && pwd) ;;
  *)   root=${HERMES_HOME:-$HOME/.hermes} ;;
esac
: "${HERMES_HOME:=$root}"
export HERMES_HOME
for candidate in \
  "$root/hermes-agent/.hermes/bin/hermes" \
  "$root/hermes-agent/hermes" \
  "$root/hermes"; do
  if [ -x "$candidate" ]; then
    exec "$candidate" "$@"
  fi
done
printf 'lumos: no hermes executable under %s\n' "$root" >&2
exit 127
WRAPPER
  chmod 0755 "$STAGE/$NAME/bin/hermes"
  log "wrote relocatable launcher $STAGE/$NAME/bin/hermes"
fi

if [ "$SKIP_PRUNE" -eq 0 ]; then
  # The same pruning the baked image used to do: developer material a shipped
  # runtime never runs. The tree is verified with `hermes --version` afterwards.
  # The agent tree is hermes-agent/ under the skeleton; older installers put it
  # at the root, so prune whichever tree exists.
  TREE="$STAGE/$NAME/hermes-agent"
  [ -d "$TREE" ] || TREE="$STAGE/$NAME"
  before="$(du -sx --block-size=1 "$STAGE/$NAME" | cut -f1)"
  find "$STAGE/$NAME" -type d -name __pycache__ -prune -exec rm -rf -- {} + 2>/dev/null || true
  find "$STAGE/$NAME" -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete 2>/dev/null || true
  find "$STAGE/$NAME" -type d \( -name .cache -o -name .pytest_cache \
       -o -name .mypy_cache -o -name .ruff_cache -o -name .npm \
       -o -name .yarn -o -name .pnpm-store \) -prune -exec rm -rf -- {} + 2>/dev/null || true
  find "$STAGE/$NAME" -type f \( -name '*.log' -o -name '*.log.[0-9]' -o -name '.DS_Store' \) -delete 2>/dev/null || true
  rm -rf -- "$TREE/tests" "$TREE/website" 2>/dev/null || true
  find "$TREE/tools" -maxdepth 1 -type d -name 'fetch-*' -prune -exec rm -rf -- {} + 2>/dev/null || true
  find "$TREE/tools" -maxdepth 3 -type f -name ffplay -delete 2>/dev/null || true
  find "$TREE/tools" -maxdepth 2 -type d -name 'node-*' \
    -prune -exec sh -c 'rm -rf -- "$1/include"' sh {} \; 2>/dev/null || true
  after="$(du -sx --block-size=1 "$STAGE/$NAME" | cut -f1)"
  log "SIZE hermes bundle pruned $(( (before - after) / 1024 / 1024 )) MB"
fi

chmod -R a+rX "$STAGE/$NAME"
bin="$STAGE/$NAME/bin/hermes"
version="$(env HOME="$BUNDLE_HOME" HERMES_HOME="$STAGE/$NAME" timeout 120 "$bin" --version 2>&1 | tail -1 || true)"
log "bundle hermes version: ${version:-unknown}"

# The agent's own launchers exec the tree's interpreter, which the installer
# writes as an absolute path. That is correct at the one place LumOS installs
# the skeleton (lumos-install-hermes extracts it to $FINAL) and wrong anywhere
# else, so rebase the staging path to the install path before packing. The
# archive is then only valid at $FINAL, which is where it is unpacked.
FINAL=/opt/lumos/hermes-skel
log "rebasing $STAGE/$NAME to $FINAL"
{ grep -rIl -F -- "$STAGE/$NAME" "$STAGE/$NAME" 2>/dev/null || true; } \
  | while IFS= read -r file; do
      sed -i "s|$STAGE/$NAME|$FINAL|g" "$file"
    done
left="$(grep -rIl -F -- "$STAGE" "$STAGE/$NAME" 2>/dev/null | head -5 || true)"
[ -z "$left" ] \
  || die "the bundle still references the build directory: $left"
log "relocated launcher check: no build paths remain"

ARCHIVE="$OUT_DIR/hermes-skel.tar.zst"
log "writing $ARCHIVE (zstd -19)"
tar -C "$STAGE" -cf - "$NAME" | zstd -19 -T0 -q -o "$ARCHIVE"

sha256sum "$ARCHIVE" >"$ARCHIVE.sha256"
cat "$ARCHIVE.sha256" >>"$LOG_FILE"
size="$(stat -c %s "$ARCHIVE")"
log "bundle size: $size bytes"

{
  echo "LumOS v1 offline Hermes bundle"
  echo
  echo "Install it on a LumOS machine that has no network:"
  echo "  pkexec /usr/local/lib/lumos/lumos-install-hermes --component hermes \\"
  echo "    --from-file /media/\$USER/USB/hermes-skel.tar.zst"
  echo
  echo "Or point the Setup Wizard's Hermes step at this file with 'Install from file...'."
  echo "The archive's internal launchers are bound to /opt/lumos/hermes-skel,"
  echo "which is where lumos-install-hermes extracts it. Do not unpack it elsewhere."
  echo
  echo "hermes version: ${version:-unknown}"
  echo "file:           $(basename -- "$ARCHIVE")"
  echo "bytes:          $size"
  echo "sha256:         $(cut -d' ' -f1 "$ARCHIVE.sha256")"
  echo
  echo "After installing, update normally with: hermes update"
} >"$OUT_DIR/BUNDLE.txt"

log "bundle finished: $ARCHIVE"
