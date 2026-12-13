#!/bin/sh
# macOS start script. In a release package it runs setup.command (Python 3.12) and serves the
# built dashboard; in the repository it hands over to start_dashboard.sh. Leave this terminal open while using it.
#   scripts/start-dashboard.command [--db /path/to/results.sqlite3] [--port 8765]
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
if [ ! -f "$ROOT/release-info.json" ]; then
    exec bash "$ROOT/scripts/start_dashboard.sh" "$@"
fi

# Creates backend/.venv on this computer on the first start; afterwards it only checks it.
sh "$ROOT/scripts/setup.command"

echo 'Starting the dashboard (default: http://127.0.0.1:8765). Press Ctrl+C to stop.'
exec "$ROOT/backend/.venv/bin/python" "$ROOT/scripts/serve.py" "$@"
