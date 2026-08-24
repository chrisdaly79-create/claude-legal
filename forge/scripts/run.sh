#!/usr/bin/env bash
# Launch the FORGE REPL (or forward args to `forge` for non-interactive use,
# e.g. `./scripts/run.sh ask "..."`).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ ! -d .venv ]; then
  echo "No .venv found — run ./scripts/install.sh first." >&2
  exit 1
fi

exec .venv/bin/forge "$@"
