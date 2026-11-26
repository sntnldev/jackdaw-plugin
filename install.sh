#!/bin/sh
set -eu

CALLER_DIR="$PWD"
BUNDLE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
INSTALL_ROOT="$DATA_HOME/jackdaw-agent-plugin"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is required for the Jackdaw helper." >&2
  exit 1
fi
HAS_CLAUDE=0; HAS_CODEX=0
command -v claude >/dev/null 2>&1 && HAS_CLAUDE=1
command -v codex >/dev/null 2>&1 && HAS_CODEX=1
if [ "$HAS_CLAUDE" = 0 ] && [ "$HAS_CODEX" = 0 ]; then
  echo "Neither Claude Code nor Codex is on your PATH. Install one, then run this again." >&2
  exit 1
fi

if [ "$BUNDLE_DIR" != "$INSTALL_ROOT" ]; then
  mkdir -p "$DATA_HOME"
  STAGING="$(mktemp -d "$DATA_HOME/jackdaw-agent-plugin.install.XXXXXX")"
  trap 'rm -rf "$STAGING"' EXIT HUP INT TERM
  cp -R "$BUNDLE_DIR"/. "$STAGING"/
  if [ -e "$INSTALL_ROOT" ]; then
    BACKUP="$DATA_HOME/jackdaw-agent-plugin.backup.$(date +%Y%m%d%H%M%S)"
    mv "$INSTALL_ROOT" "$BACKUP"
    echo "Previous bundle preserved at $BACKUP"
  fi
  mv "$STAGING" "$INSTALL_ROOT"
  trap - EXIT HUP INT TERM
fi

if [ "$HAS_CLAUDE" = 1 ]; then
  if ! claude plugin marketplace list 2>/dev/null | grep -q "jackdaw"; then
    claude plugin marketplace add "$INSTALL_ROOT"
  else
    claude plugin marketplace update jackdaw || true
  fi
  claude plugin install jackdaw@jackdaw
  echo "Installed in Claude Code."
fi

if [ "$HAS_CODEX" = 1 ]; then
  MARKETPLACE_STATE="$(codex plugin marketplace list --json 2>/dev/null | python3 -c '
import json, os, sys
target = os.path.realpath(sys.argv[1])
data = json.load(sys.stdin)
entry = next((item for item in data.get("marketplaces", []) if item.get("name") == "jackdaw"), None)
if entry is None:
    print("missing")
elif os.path.realpath(str(entry.get("root") or "")) == target:
    print("same")
else:
    print("conflict:" + str(entry.get("root") or "unknown"))
' "$INSTALL_ROOT")"
  case "$MARKETPLACE_STATE" in
    missing) codex plugin marketplace add "$INSTALL_ROOT" ;;
    same) ;;
    conflict:*)
      echo "A different Codex marketplace named jackdaw is configured at ${MARKETPLACE_STATE#conflict:}; skipping Codex." >&2
      HAS_CODEX=0 ;;
    *) echo "Could not read Codex's marketplaces; skipping Codex." >&2; HAS_CODEX=0 ;;
  esac
  [ "$HAS_CODEX" = 1 ] && codex plugin add jackdaw@jackdaw && echo "Installed in Codex."
fi

cd "$CALLER_DIR"
python3 "$INSTALL_ROOT/plugins/jackdaw/scripts/jackdaw-cli" setup

echo
echo "Start a new Claude Code or Codex session to switch Jackdaw on. In another repository,"
echo "run: python3 $INSTALL_ROOT/plugins/jackdaw/scripts/jackdaw-cli setup"
