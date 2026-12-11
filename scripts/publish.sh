#!/bin/sh
set -eu

release_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
release_python="$release_root/backend/.venv/bin/python"
if [ ! -x "$release_python" ]; then
  printf '%s\n' 'Backend-Umgebung fehlt. Zuerst das Projekt-Setup ausführen.' >&2
  exit 1
fi
exec "$release_python" "$release_root/scripts/publish_release.py" "$@"
