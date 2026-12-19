#!/bin/sh
# SPDX-License-Identifier: MIT
# Fail the build when a first-run pin no longer resolves upstream.
#
# lumos-install-hermes only runs an installer whose SHA256 and byte size match
# its pin, so an ISO whose pin drifted can never install that component over the
# network. This check runs before the ISO is built and prints the replacement
# values, so a shipped image always carries live pins.
#
# Usage: bash scripts/check-install-pins.sh [--quiet]
set -eu

REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
HELPER="$REPO_ROOT/lumos/installer/lumos-install-hermes"
QUIET=0
[ "${1:-}" = "--quiet" ] && QUIET=1

say() { [ "$QUIET" -eq 1 ] || printf '%s\n' "$*"; }
fail=0

pin() {
  # pin NAME: read a quoted value out of the helper, its single source of truth.
  sed -n "s/^$1=\"\\(.*\\)\"\$/\\1/p" "$HELPER" | head -n 1
}

check_asset() {
  label=$1
  name=$2
  pin_sha=$3
  pin_bytes=$4
  url=$(pin "$5")
  if [ -z "$url" ]; then
    say "::error::$label has no URL in the helper"
    fail=1
    return
  fi
  tmp=$(mktemp)
  if ! curl -fsSL --max-time 300 -o "$tmp" "$url"; then
    say "::error::$label is not reachable at $url"
    rm -f "$tmp"
    fail=1
    return
  fi
  bytes=$(stat -c %s "$tmp")
  sha=$(sha256sum "$tmp" | cut -d' ' -f1)
  rm -f "$tmp"

  if [ "$sha" = "$pin_sha" ] && [ "$bytes" = "$pin_bytes" ]; then
    say "$label pin is current: $bytes bytes, sha256 $sha"
    return
  fi
  fail=1
  say "::error::$label changed upstream; the ISO would refuse to install it."
  say "    $name=\"$sha\""
  say "    ${name}_BYTES=\"$bytes\""
  say "    url: $url"
}

check_asset "Hermes installer" HERMES_INSTALLER_SHA256 \
  "$(pin HERMES_INSTALLER_SHA256)" "$(pin HERMES_INSTALLER_BYTES)" HERMES_INSTALLER_URL
check_asset "Ollama tarball" OLLAMA_TARBALL_SHA256 \
  "$(pin OLLAMA_TARBALL_SHA256)" "$(pin OLLAMA_TARBALL_BYTES)" OLLAMA_TARBALL_URL
check_asset "Ollama fallback installer" OLLAMA_INSTALL_SHA256 \
  "$(pin OLLAMA_INSTALL_SHA256)" "$(pin OLLAMA_INSTALL_BYTES)" OLLAMA_INSTALL_URL

# The Hermes pin also names the commit the installer must check out. A bump that
# drops --commit/--skip-browser would silently install an unpinned agent.
hermes_tmp=$(mktemp)
if curl -fsSL --max-time 300 -o "$hermes_tmp" "$(pin HERMES_INSTALLER_URL)"; then
  for flag in --commit --skip-browser; do
    if ! grep -q -- "$flag" "$hermes_tmp"; then
      say "::error::the pinned Hermes installer no longer supports $flag"
      fail=1
    fi
  done
fi
rm -f "$hermes_tmp"

commit=$(pin HERMES_PIN_COMMIT)
commit_ok=0
for _ in 1 2 3; do
  if curl -fsSL --max-time 60 -o /dev/null \
       "https://api.github.com/repos/NousResearch/hermes-agent/commits/$commit"; then
    commit_ok=1
    break
  fi
  sleep 5
done
if [ "$commit_ok" -ne 1 ]; then
  say "::error::the pinned Hermes commit $commit does not exist upstream"
  fail=1
fi

if [ "$fail" -ne 0 ]; then
  say "Pins are stale. Update lumos/installer/lumos-install-hermes and rebuild."
  exit 1
fi
say "All first-run pins resolve and match."
