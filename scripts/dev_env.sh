#!/bin/sh
# Developer environment on macOS/Linux: backend/.venv with Python 3.12 and the tested package versions.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
VENV="$ROOT/backend/.venv"
PYTHON="$VENV/bin/python"

if [ ! -x "$PYTHON" ]; then
    command -v python3.12 >/dev/null 2>&1 || { echo 'Python 3.12 is required. Install it (brew install python@3.12), then run this again.' >&2; exit 1; }
    python3.12 -m venv "$VENV"
fi

# Installed again only when the dependencies change, so that a normal start needs no internet.
MARKER="$VENV/.gridlens-dev-installed"
STATE=$(cat "$ROOT/backend/constraints.txt" "$ROOT/backend/pyproject.toml" | shasum -a 256 | cut -d ' ' -f 1)
if [ ! -f "$MARKER" ] || [ "$(cat "$MARKER")" != "$STATE" ]; then
    "$PYTHON" -m pip --version >/dev/null 2>&1 || "$PYTHON" -m ensurepip --upgrade
    "$PYTHON" -m pip install -q -c "$ROOT/backend/constraints.txt" -e "$ROOT/backend[dev]"
    printf '%s\n' "$STATE" > "$MARKER"
fi
