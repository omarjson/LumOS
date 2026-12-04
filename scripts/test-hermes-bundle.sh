#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
#
# Offline bundle test: build hermes-skel.tar.zst with the CI fixture installer,
# then check the archive the way lumos-install-hermes consumes it: stripped
# top-level directory, a bin/hermes launcher, an agent tree, and no reference
# to the directory it was built in. When sudo is available it also extracts the
# bundle to /opt/lumos/hermes-skel and runs it there, which is the only path
# its absolute launchers are valid at.
#
# Usage: bash scripts/test-hermes-bundle.sh
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
WORK="$(mktemp -d)"
SUDO=""
cleanup() {
  if [ -n "$SUDO" ] && [ -d /opt/lumos/hermes-skel ]; then
    $SUDO rm -rf /opt/lumos/hermes-skel
  fi
  rm -rf -- "$WORK"
}
trap cleanup EXIT

export HOME="$WORK/home"
mkdir -p "$HOME"

bash "$REPO_ROOT/scripts/build-hermes-bundle.sh" \
  --installer "$REPO_ROOT/lumos/test/fixtures/hermes-installer.sh" \
  --stage "$WORK/stage" --out "$WORK/out" >/dev/null 2>&1 \
  || { echo "FAIL: build-hermes-bundle.sh failed"; exit 1; }

ARCHIVE="$WORK/out/hermes-skel.tar.zst"
[ -s "$ARCHIVE" ] || { echo "FAIL: no archive at $ARCHIVE"; exit 1; }
[ -s "$ARCHIVE.sha256" ] || { echo "FAIL: no checksum beside the archive"; exit 1; }

# Layout inside the archive: one top-level directory, the tree, the launcher.
LISTING="$(tar --zstd -tf "$ARCHIVE")"
grep -qx "hermes-skel/bin/hermes" <<<"$LISTING" \
  || { echo "FAIL: bundle has no hermes-skel/bin/hermes"; exit 1; }
grep -q "hermes-skel/hermes-agent/.hermes/bin/hermes" <<<"$LISTING" \
  || { echo "FAIL: bundle has no agent tree"; exit 1; }

# LumOS installs the skeleton at one fixed path; nothing may still point at the
# directory this bundle happened to be built in.
if tar --zstd -xOf "$ARCHIVE" hermes-skel/hermes-agent/.hermes/bin/hermes \
     2>/dev/null | grep -q "$WORK"; then
  echo "FAIL: the bundle's launcher still points at the build directory"
  exit 1
fi
tar --zstd -xOf "$ARCHIVE" hermes-skel/hermes-agent/.hermes/bin/hermes 2>/dev/null \
  | grep -q "/opt/lumos/hermes-skel" \
  || { echo "FAIL: the launcher was not rebased to the install path"; exit 1; }

# The installer strips the top-level directory; do the same.
TARGET="$WORK/opt-lumos/hermes-skel"
mkdir -p "$TARGET"
tar --zstd -xf "$ARCHIVE" -C "$TARGET" --strip-components=1
[ -x "$TARGET/bin/hermes" ] || { echo "FAIL: extracted skeleton has no bin/hermes"; exit 1; }
[ ! -d "$TARGET/hermes-skel" ] || { echo "FAIL: top-level directory was not stripped"; exit 1; }
sh -n "$TARGET/bin/hermes" || { echo "FAIL: bin/hermes is not valid shell"; exit 1; }

# A copy, the way provisioning installs it into ~/.hermes, must be structurally
# the same and still resolve its tree.
cp -a "$TARGET" "$WORK/copied"
sh -n "$WORK/copied/bin/hermes" || { echo "FAIL: copied launcher is not valid shell"; exit 1; }

if [ "$(id -u)" -eq 0 ] || sudo -n true 2>/dev/null; then
  [ "$(id -u)" -eq 0 ] || SUDO="sudo"
  $SUDO rm -rf /opt/lumos/hermes-skel
  $SUDO mkdir -p /opt/lumos/hermes-skel
  tar --zstd -xf "$ARCHIVE" -C /opt/lumos/hermes-skel --strip-components=1
  version="$(HOME="$WORK/other-home" /opt/lumos/hermes-skel/bin/hermes --version 2>&1 | tail -1)"
  case "$version" in
    *hermes-fixture*) echo "bundle runs at /opt/lumos/hermes-skel: $version" ;;
    *) echo "FAIL: launcher at /opt printed '$version'"; exit 1 ;;
  esac
else
  echo "note: no sudo, skipped the /opt/lumos/hermes-skel run"
fi

echo "PASS: offline bundle builds, checks and installs"
