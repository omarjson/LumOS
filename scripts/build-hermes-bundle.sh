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
LOG_FILE="$REPO_ROOT/BUNDLE-LOG.txt"
SKIP_PRUNE=0
STAGE="${LUMOS_BUNDLE_STAGE:-/tmp/lumos-hermes-bundle}"
NAME="hermes-skel"
INSTALLER_URL="https://hermes-agent.nousresearch.com/install.sh"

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

log "installing Hermes into the staging skeleton with the official installer (--skip-browser)"
curl -fsSL --retry 3 --retry-delay 5 --retry-connrefused \
  --connect-timeout 30 -o "$STAGE/install.sh" "$INSTALLER_URL" \
  || die "could not download the Hermes installer"
sha256sum "$STAGE/install.sh" | tee -a "$LOG_FILE" >"$STAGE/installer.sha256"

if ! env HOME=/root LANG=C.UTF-8 HERMES_HOME="$STAGE/$NAME" INSTALL_DIR="$STAGE/$NAME" \
     bash "$STAGE/install.sh" --skip-browser 2>&1 | tee -a "$LOG_FILE"; then
  die "Hermes installer failed while building the bundle"
fi

[ -x "$STAGE/$NAME/bin/hermes" ] || [ -x "$STAGE/$NAME/hermes" ] \
  || die "the installer produced no hermes executable"

if [ "$SKIP_PRUNE" -eq 0 ]; then
  # The same pruning the baked image used to do: developer material a shipped
  # runtime never runs. The tree is verified with `hermes --version` afterwards.
  before="$(du -sx --block-size=1 "$STAGE/$NAME" | cut -f1)"
  find "$STAGE/$NAME" -type d -name __pycache__ -prune -exec rm -rf -- {} + 2>/dev/null || true
  find "$STAGE/$NAME" -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete 2>/dev/null || true
  find "$STAGE/$NAME" -type d \( -name .cache -o -name .pytest_cache \
       -o -name .mypy_cache -o -name .ruff_cache -o -name .npm \
       -o -name .yarn -o -name .pnpm-store \) -prune -exec rm -rf -- {} + 2>/dev/null || true
  find "$STAGE/$NAME" -type f \( -name '*.log' -o -name '*.log.[0-9]' -o -name '.DS_Store' \) -delete 2>/dev/null || true
  rm -rf -- "$STAGE/$NAME/hermes-agent/tests" "$STAGE/$NAME/hermes-agent/website" 2>/dev/null || true
  find "$STAGE/$NAME/tools" -maxdepth 1 -type d -name 'fetch-*' -prune -exec rm -rf -- {} + 2>/dev/null || true
  find "$STAGE/$NAME/tools" -maxdepth 3 -type f -name ffplay -delete 2>/dev/null || true
  find "$STAGE/$NAME/tools" -maxdepth 2 -type d -name 'node-*' \
    -prune -exec sh -c 'rm -rf -- "$1/include"' sh {} \; 2>/dev/null || true
  after="$(du -sx --block-size=1 "$STAGE/$NAME" | cut -f1)"
  log "SIZE hermes bundle pruned $(( (before - after) / 1024 / 1024 )) MB"
fi

chmod -R a+rX "$STAGE/$NAME"
bin="$STAGE/$NAME/bin/hermes"
[ -x "$bin" ] || bin="$STAGE/$NAME/hermes"
version="$(env HOME=/root HERMES_HOME="$STAGE/$NAME" timeout 120 "$bin" --version 2>&1 | tail -1 || true)"
log "bundle hermes version: ${version:-unknown}"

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
  echo
  echo "hermes version: ${version:-unknown}"
  echo "file:           $(basename -- "$ARCHIVE")"
  echo "bytes:          $size"
  echo "sha256:         $(cut -d' ' -f1 "$ARCHIVE.sha256")"
  echo
  echo "After installing, update normally with: hermes update"
} >"$OUT_DIR/BUNDLE.txt"

log "bundle finished: $ARCHIVE"
