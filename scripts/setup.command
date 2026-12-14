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
    if ! is_312 python3.12; then
        echo 'Python 3.12 is required. Install it (python.org or brew install python@3.12), then run this again.' >&2
        exit 1
    fi
    echo 'Creating the Python 3.12 environment (first setup, or the existing one uses another Python) ...'
    python3.12 -m venv --clear "$VENV"
fi

# Installed once, and again when the locked dependencies change; later runs need no internet.
MARKER="$VENV/.gridlens-installed"
LOCK=$(cat "$ROOT/backend/constraints.txt" "$ROOT/backend/pyproject.toml" | shasum -a 256 | cut -d ' ' -f 1)
if [ ! -f "$MARKER" ] || [ "$(cat "$MARKER")" != "$LOCK" ]; then
    "$PYTHON" -m pip install -c "$ROOT/backend/constraints.txt" "$ROOT/backend"
    printf '%s\n' "$LOCK" > "$MARKER"
fi
echo "The environment is ready: $VENV"
