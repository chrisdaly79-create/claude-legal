#!/usr/bin/env bash
# Sets up a local virtualenv for FORGE. Never installs system-level software —
# if a hard dependency (Python) is missing, it tells you exactly what to install.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 not found on PATH. Install Python 3.10+ and re-run this script." >&2
  exit 1
fi

PY_VERSION=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
PY_MAJOR=$(echo "$PY_VERSION" | cut -d. -f1)
PY_MINOR=$(echo "$PY_VERSION" | cut -d. -f2)
if [ "$PY_MAJOR" -lt 3 ] || { [ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -lt 10 ]; }; then
  echo "ERROR: Python $PY_VERSION found, but FORGE requires 3.10+." >&2
  exit 1
fi

if command -v uv >/dev/null 2>&1; then
  echo "Using uv for a fast, reproducible install..."
  uv venv .venv
  uv pip install -e ".[dev]" --python .venv/bin/python
else
  echo "uv not found; falling back to python3 -m venv + pip (slower)."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -e ".[dev]"
fi

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example — edit it to point at your model provider."
fi

echo ""
echo "Install complete. Next steps:"
echo "  source .venv/bin/activate"
echo "  forge doctor     # see what's actually available on this machine"
echo "  forge            # start the interactive REPL"
echo ""
if ! command -v ollama >/dev/null 2>&1; then
  echo "NOTE: Ollama not found on PATH. FORGE defaults to it as the local model backend."
  echo "      Install it from https://ollama.com, then: ollama pull llama3.1"
  echo "      Or set FORGE_PROVIDER in .env to openai_compatible / anthropic / openrouter."
fi
