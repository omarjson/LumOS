#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
#
# Offline bundle test: build hermes-skel.tar.zst with the CI fixture installer,
# then extract it the way lumos-install-hermes does and run the launcher from
# the new path. No network and no 2 GB install.
#
# Usage: bash scripts/test-hermes-bundle.sh
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf -- "$WORK"' EXIT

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
tar --zstd -tf "$ARCHIVE" | grep -qx "hermes-skel/bin/hermes" \
  || { echo "FAIL: bundle has no hermes-skel/bin/hermes"; exit 1; }
tar --zstd -tf "$ARCHIVE" | grep -q "hermes-skel/hermes-agent/.hermes/bin/hermes" \
  || { echo "FAIL: bundle has no agent tree"; exit 1; }

# The installer strips the top-level directory; do the same and run it.
TARGET="$WORK/opt-lumos/hermes-skel"
mkdir -p "$TARGET"
tar --zstd -xf "$ARCHIVE" -C "$TARGET" --strip-components=1
[ -x "$TARGET/bin/hermes" ] || { echo "FAIL: extracted skeleton has no bin/hermes"; exit 1; }
[ ! -d "$TARGET/hermes-skel" ] || { echo "FAIL: top-level directory was not stripped"; exit 1; }

version="$(HOME="$WORK/other-home" HERMES_HOME="$TARGET" "$TARGET/bin/hermes" --version 2>&1 | tail -1)"
case "$version" in
  *hermes-fixture*) echo "bundle launcher runs after extraction: $version" ;;
  *) echo "FAIL: launcher printed '$version'"; exit 1 ;;
esac

# And from a copy somewhere else, the way provisioning copies it to ~/.hermes.
cp -a "$TARGET" "$WORK/copied"
version="$(HOME="$WORK/other-home" "$WORK/copied/bin/hermes" --version 2>&1 | tail -1)"
case "$version" in
  *hermes-fixture*) echo "bundle launcher runs from a per-user copy: $version" ;;
  *) echo "FAIL: copied launcher printed '$version'"; exit 1 ;;
esac

echo "PASS: offline bundle builds, extracts and runs"
