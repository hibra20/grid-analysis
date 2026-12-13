#!/bin/sh
# macOS setup: create backend/.venv with Python 3.12 on this computer and install the dashboard's packages.
# The release ships no environment. start-dashboard.command runs this when needed; running it again is harmless.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
VENV="$ROOT/backend/.venv"
PYTHON="$VENV/bin/python"

is_312() {
    "$1" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' >/dev/null 2>&1
}

if ! is_312 "$PYTHON"; then
    if is_312 python3.12; then
        BASE=python3.12
    elif command -v uv >/dev/null 2>&1; then
        BASE=$(uv python find 3.12 2>/dev/null) || { uv python install 3.12 && BASE=$(uv python find 3.12); }
    else
        echo 'Python 3.12 is required. Install it (brew install python@3.12) or install uv, then run this again.' >&2
        exit 1
    fi
    echo 'Creating the Python 3.12 environment (first setup, or the existing one uses another Python) ...'
    "$BASE" -m venv --clear "$VENV"
fi

# Installed once, and again when the locked dependencies change; later runs need no internet.
MARKER="$VENV/.gridlens-installed"
LOCK=$(shasum -a 256 "$ROOT/backend/uv.lock" | cut -d ' ' -f 1)
if [ ! -f "$MARKER" ] || [ "$(cat "$MARKER")" != "$LOCK" ]; then
    "$PYTHON" -m pip install "$ROOT/backend"
    printf '%s\n' "$LOCK" > "$MARKER"
fi
echo "The environment is ready: $VENV"
