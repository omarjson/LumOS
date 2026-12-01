#!/bin/sh
# SPDX-License-Identifier: MIT
# CI fixture: stands in for the official Hermes installer so the QEMU selftest
# can exercise lumos-install-hermes end to end (download -> hash -> run ->
# verify -> record) without a 2 GB network fetch. Installed only with
# --test-hooks and pointed at by /etc/lumos/install.conf inside the guest.
#
# It creates the same shape the real installer leaves behind: an executable at
# $HERMES_HOME/bin/hermes that answers --version and doctor.
set -eu

: "${HERMES_HOME:?the caller must set HERMES_HOME}"
mkdir -p "$HERMES_HOME/bin"

cat >"$HERMES_HOME/bin/hermes" <<'INNER'
#!/bin/sh
# LumOS CI fixture, not Hermes.
case "${1:-}" in
  --version) echo "hermes-fixture 0.0.0-ci" ;;
  doctor) echo "fixture doctor: all checks passed"; exit 0 ;;
  update) echo "fixture update: nothing to do"; exit 0 ;;
  "profile") echo "fixture profile ${2:-create} ${3:-}"; exit 0 ;;
  "gateway") echo "fixture gateway ${2:-status}: installed"; exit 0 ;;
  "skills") echo "fixture skills ${2:-tap}: ok"; exit 0 ;;
  *) echo "fixture hermes: ${*:-no arguments}"; exit 0 ;;
esac
INNER
chmod 0755 "$HERMES_HOME/bin/hermes"

# A little ballast so the copy/prune paths have something to walk.
mkdir -p "$HERMES_HOME/tools/bin" "$HERMES_HOME/hermes-agent/tests"
dd if=/dev/zero of="$HERMES_HOME/tools/bin/blob" bs=1024 count=64 2>/dev/null || true
printf 'fixture\n' >"$HERMES_HOME/hermes-agent/tests/test_fixture.py"

echo "LumOS CI fixture installer: Hermes skeleton written to $HERMES_HOME"
