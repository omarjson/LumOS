#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
#
# Learning queue test: prove that a learn pass writes the digest and queue,
# registers the pre_llm_call hook in the profile's config.yaml (verified against
# the agent), and that the hook hands the queue to the next session exactly
# once. Runs unprivileged in a temporary home tree; no network, no real Hermes.
#
# Usage: bash scripts/test-learning-queue.sh
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf -- "$WORK"' EXIT

USER_NAME="$(id -un)"
PROFILE_HOME="$WORK/home/$USER_NAME"
mkdir -p "$PROFILE_HOME/.lumos/notes" "$PROFILE_HOME/.lumos/journal" \
         "$PROFILE_HOME/.hermes" "$PROFILE_HOME/.local/bin"

cat >"$PROFILE_HOME/.local/bin/hermes" <<'HERMES'
#!/bin/sh
# Test stand-in: the real command answers --version and `hooks list`, and fails
# for a config it cannot parse.
case "${1:-} --" in
  "--version --") echo "hermes-test 0.0.0" ;;
  "hooks --") echo "hooks: pre_llm_call -> $LUMOS_LEARNING_HOOK" ;;
  *) echo "hermes-test: $*" ;;
esac
exit 0
HERMES
chmod 0755 "$PROFILE_HOME/.local/bin/hermes"

cat >"$PROFILE_HOME/.hermes/config.yaml" <<'CONFIG'
# A profile the user has already edited.
model: qwen3.5
hooks:
  post_tool_call:
    - command: /home/example/bin/format.py
    - matcher: "write_file"
      command: /home/example/bin/lint.py
CONFIG

printf '# Monday\n\nWrote the shopping list and planned the garden fence.\n' \
  >"$PROFILE_HOME/.lumos/notes/2026-12-03.md"

export LUMOS_STATE="$WORK/state"
export LUMOS_AUTOPILOT_CONF="$WORK/autopilot.conf"
export LUMOS_HOME_ROOT="$WORK/home"
export LUMOS_LOG_DIR="$WORK/log"
export LUMOS_ALLOW_UNPRIVILEGED=1
export LUMOS_LEARNING_HOOK="$REPO_ROOT/lumos/system/lumos-learning-hook"

python3 "$REPO_ROOT/lumos/system/lumos-autopilot" learn >"$WORK/learn.out" 2>&1 \
  || { echo "FAIL: learn pass failed"; cat "$WORK/learn.out"; exit 1; }

[ -f "$PROFILE_HOME/.lumos/learning/next-session.md" ] \
  || { echo "FAIL: no next-session queue was written"; exit 1; }
[ -n "$(ls "$PROFILE_HOME"/.lumos/learning/digest-*.md 2>/dev/null)" ] \
  || { echo "FAIL: no digest was written"; exit 1; }

grep -q "lumos-learning-hook" "$PROFILE_HOME/.hermes/config.yaml" \
  || { echo "FAIL: hook was not added to config.yaml"; cat "$PROFILE_HOME/.hermes/config.yaml"; exit 1; }
grep -q "^hooks_auto_accept: true" "$PROFILE_HOME/.hermes/config.yaml" \
  || { echo "FAIL: hooks_auto_accept was not set"; exit 1; }
grep -q "post_tool_call" "$PROFILE_HOME/.hermes/config.yaml" \
  || { echo "FAIL: the user's existing hooks were dropped"; exit 1; }

# The merged file must still be YAML the agent can read.
if python3 -c "import yaml" 2>/dev/null; then
  python3 - "$PROFILE_HOME/.hermes/config.yaml" <<'PY'
import sys, yaml
config = yaml.safe_load(open(sys.argv[1]))
hooks = config.get("hooks", {})
assert any("lumos-learning-hook" in str(item.get("command", ""))
           for item in hooks.get("pre_llm_call", [])), hooks
assert hooks.get("post_tool_call"), hooks
assert config.get("hooks_auto_accept") is True
print("config.yaml parses with the hook and the user's hooks intact")
PY
fi

# Deliver the queue the way Hermes would: one shell-hook call, first turn.
HOOK_OUT="$WORK/hook.json"
printf '%s' '{"hook_event_name":"pre_llm_call","extra":{"is_first_turn":true},"profile":"default"}' \
  | HOME="$PROFILE_HOME" HERMES_HOME="$PROFILE_HOME/.hermes" \
    python3 "$REPO_ROOT/lumos/system/lumos-learning-hook" >"$HOOK_OUT" 2>"$WORK/hook.err"

python3 - "$HOOK_OUT" <<'PY'
import json, sys
answer = json.load(open(sys.argv[1]))
context = answer.get("context", "")
assert "learning queue" in context.lower(), context[:200]
assert "shopping list" in context, context[:400]
print("hook injected the queue and the digest (%d chars)" % len(context))
PY

[ ! -e "$PROFILE_HOME/.lumos/learning/next-session.md" ] \
  || { echo "FAIL: the queue was injected but not archived"; exit 1; }
[ -n "$(ls "$PROFILE_HOME"/.lumos/learning/delivered-*.md 2>/dev/null)" ] \
  || { echo "FAIL: no delivered-*.md record"; exit 1; }
grep -q '"delivered"' "$PROFILE_HOME/.lumos/learning/delivered.jsonl" \
  || { echo "FAIL: delivered.jsonl has no record"; exit 1; }

# A second session must not be handed the same material again.
SECOND="$(printf '%s' '{"hook_event_name":"pre_llm_call","extra":{"is_first_turn":true}}' \
  | HOME="$PROFILE_HOME" HERMES_HOME="$PROFILE_HOME/.hermes" \
    python3 "$REPO_ROOT/lumos/system/lumos-learning-hook")"
[ -z "$SECOND" ] || { echo "FAIL: the queue was delivered twice: $SECOND"; exit 1; }

# A no-hook config, a flow list and an empty list must all merge cleanly.
python3 - "$REPO_ROOT/lumos/system/lumos-autopilot" <<'PY'
import importlib.util, sys
from importlib.machinery import SourceFileLoader
loader = SourceFileLoader("autopilot", sys.argv[1])
spec = importlib.util.spec_from_loader("autopilot", loader)
module = importlib.util.module_from_spec(spec)
loader.exec_module(module)
command = "/usr/local/lib/lumos/lumos-learning-hook"
cases = {
    "empty": "",
    "elsewhere": "model: x\n",
    "empty list": "hooks:\n  pre_llm_call: []\n",
    "flow list": 'hooks:\n  pre_llm_call: [{command: "/bin/true"}]\n',
    "block list": 'hooks:\n  pre_llm_call:\n    - command: "/bin/true"\n',
    "hooks at end": "model: x\nhooks:\n  post_tool_call:\n    - command: /bin/true\n",
}
for name, text in cases.items():
    merged = module.merge_hooks(text, command)
    assert command in merged, (name, merged)
    assert "hooks_auto_accept: true" in merged, (name, merged)
    assert merged.count("hooks:") == 1, (name, merged)
    if text and "post_tool_call" in text:
        assert "post_tool_call" in merged, (name, merged)
    print("merge_hooks ok: %s" % name)
PY

echo "PASS: learning queue is written, registered and consumed once"
