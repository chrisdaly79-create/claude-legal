#!/usr/bin/env bash
# Thin wrapper so `./scripts/doctor.sh` works before you've activated the venv.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ ! -d .venv ]; then
  echo "No .venv found — run ./scripts/install.sh first." >&2
  exit 1
fi

exec .venv/bin/forge doctor
