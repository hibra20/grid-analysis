#!/bin/sh
# Complete release in one command: check, commit, then publish and upload through publish.sh.
#
#   scripts/release_all.sh                          patch release, asks for the commit message
#   scripts/release_all.sh minor -m "message"
#
#   --keep-all   keep older stable releases (they are deleted otherwise)
#   --draft      create the GitHub release as a draft
#
# All questions come first. Nothing is committed unless the quality checks pass.
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
python="$root/backend/.venv/bin/python"

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

part=patch
message=
options=
while [ $# -gt 0 ]; do
  case $1 in
    patch | minor | major) part=$1 ;;
    -m)
      [ $# -ge 2 ] || fail 'Nach -m fehlt die Commit-Nachricht.'
      message=$2
      shift
      ;;
    --keep-all | --draft) options="$options $1" ;;
    -h | --help)
      sed -n '2,10s/^# \{0,1\}//p' "$0"
      exit 0
      ;;
    *) fail "Unbekannte Angabe: $1 (Hilfe: scripts/release_all.sh --help)" ;;
  esac
  shift
done

[ -x "$python" ] || fail 'Backend-Umgebung fehlt. Zuerst das Projekt-Setup ausführen.'

# A PowerShell that cannot even start fails the Windows setup tests. Hiding it makes them skip instead.
if command -v pwsh >/dev/null 2>&1 && ! { pwsh -NoProfile -Command 1; } >/dev/null 2>&1; then
  broken=$(dirname -- "$(command -v pwsh)")
  PATH=$(printf '%s' "$PATH" | tr ':' '\n' | grep -Fvx "$broken" | paste -sd: -)
  export PATH
  printf '%s\n' "Warnung: PowerShell in $broken startet nicht. Die Tests der Windows-Einrichtung werden übersprungen."
fi

for tool in git gh node npm; do
  command -v "$tool" >/dev/null 2>&1 || fail "$tool nicht gefunden."
done
[ "$(git branch --show-current)" = main ] || fail 'Bitte auf dem Branch main starten.'
gh auth status >/dev/null 2>&1 || fail 'gh ist nicht angemeldet: gh auth login'

target=$("$python" -c 'import sys
from pathlib import Path
sys.path.insert(0, "scripts")
from release_version import next_version, read_versions
print(next_version(read_versions(Path(".")), sys.argv[1]))' "$part")

printf '\nRelease %s\n' "$target"
if ! head -n 1 RELEASE_NOTES.md 2>/dev/null | grep -Fq "$target"; then
  printf '%s\n' "Warnung: RELEASE_NOTES.md nennt $target nicht, wird aber der Text des Releases."
fi
case $options in
  *--draft*) printf '%s\n' 'Das Release wird nur als Entwurf angelegt.' ;;
  *--keep-all*) printf '%s\n' 'Ältere Releases bleiben erhalten.' ;;
  *) printf '%s\n' 'Ältere stabile Releases werden GELÖSCHT (behalten: --keep-all).' ;;
esac

changes=$(git status --porcelain)
if [ -n "$changes" ]; then
  printf '\nDiese Änderungen werden committet:\n'
  git status --short
  if [ -z "$message" ]; then
    printf '\nCommit-Nachricht: '
    read -r message || message=
    [ -n "$message" ] || fail 'Ohne Commit-Nachricht abgebrochen. Nichts wurde geändert.'
  fi
fi

printf '\nPrüfen, committen, pushen und auf GitHub veröffentlichen? [j/N] '
read -r answer || answer=
case $answer in
  j | J | ja | Ja | y | Y) ;;
  *) fail 'Abgebrochen. Nichts wurde geändert.' ;;
esac

printf '\n== Prüfungen (vor dem Commit)\n'
"$python" -c 'import sys
sys.path.insert(0, "scripts")
from package_release import run_quality
run_quality()' || fail 'Prüfungen fehlgeschlagen. Nichts wurde committet oder veröffentlicht.'

# Committing here, not inside publish.sh, keeps the work safe: its rollback hint resets to the commit made before it.
if [ -n "$changes" ]; then
  printf '\n== Commit\n'
  git add -A
  git commit -m "$message"
fi

printf '\n== Veröffentlichen\n'
# $options holds only the fixed flags matched above, so splitting it into words is intended.
# shellcheck disable=SC2086
exec "$root/scripts/publish.sh" "$part" --publish $options
