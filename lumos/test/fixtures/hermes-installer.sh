#!/bin/sh
# SPDX-License-Identifier: MIT
# CI fixture: stands in for the official Hermes installer so the QEMU selftest
# can exercise lumos-install-hermes end to end (download -> hash -> run ->
# verify -> record) without a 2 GB network fetch. Installed only with
# --test-hooks and pointed at by /etc/lumos/install.conf inside the guest.
#
# It copies the layout the real installer leaves behind, not a convenient one:
# the agent tree under HERMES_INSTALL_DIR ($HERMES_HOME/hermes-agent by
# default), its launchers in .hermes/bin with the tree's location baked in as
# an absolute path, and a published command in ~/.local/bin. Nothing is written
# to $HERMES_HOME/bin: the LumOS installer has to create that entry point
# itself, and this fixture is what catches it if it stops doing so.
set -eu

: "${HERMES_HOME:?the caller must set HERMES_HOME}"
INSTALL_DIR="${HERMES_INSTALL_DIR:-$HERMES_HOME/hermes-agent}"

mkdir -p "$INSTALL_DIR/.hermes/bin" "$INSTALL_DIR/.hermes/libexec"

# The tree launcher resolves the tree by the absolute path the installer was
# given, exactly like the real one: that is why scripts/build-hermes-bundle.sh
# has to rebase it before packing the skeleton.
cat >"$INSTALL_DIR/.hermes/bin/hermes" <<INNER
#!/bin/sh
TREE="$INSTALL_DIR"
exec "\$TREE/.hermes/libexec/hermes-real" "\$@"
INNER
chmod 0755 "$INSTALL_DIR/.hermes/bin/hermes"

cat >"$INSTALL_DIR/.hermes/libexec/hermes-real" <<'REAL'
#!/bin/sh
# LumOS CI fixture, not Hermes.
case "${1:-}" in
  --version) echo "hermes-fixture 0.0.0-ci" ;;
  doctor) echo "fixture doctor: all checks passed"; exit 0 ;;
  update) echo "fixture update: nothing to do"; exit 0 ;;
  hooks) echo "fixture hooks ${2:-list}: no hooks configured"; exit 0 ;;
  "profile") echo "fixture profile ${2:-create} ${3:-}"; exit 0 ;;
  "gateway") echo "fixture gateway ${2:-status}: installed"; exit 0 ;;
  "skills") echo "fixture skills ${2:-tap}: ok"; exit 0 ;;
  *) echo "fixture hermes: ${*:-no arguments}"; exit 0 ;;
esac
REAL
chmod 0755 "$INSTALL_DIR/.hermes/libexec/hermes-real"

# The real installer exposes the command on PATH; the skeleton must not need it.
mkdir -p "$HOME/.local/bin"
cat >"$HOME/.local/bin/hermes" <<EOF
#!/bin/sh
exec "$INSTALL_DIR/.hermes/bin/hermes" "\$@"
EOF
chmod 0755 "$HOME/.local/bin/hermes"

# A little ballast so the copy/prune paths have something to walk.
mkdir -p "$INSTALL_DIR/tools/bin" "$INSTALL_DIR/tests"
dd if=/dev/zero of="$INSTALL_DIR/tools/bin/blob" bs=1024 count=64 2>/dev/null || true
printf 'fixture\n' >"$INSTALL_DIR/tests/test_fixture.py"

echo "LumOS CI fixture installer: Hermes tree written to $INSTALL_DIR"
