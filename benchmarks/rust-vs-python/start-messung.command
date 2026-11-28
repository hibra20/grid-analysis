#!/usr/bin/env bash
# Start the benchmark measurement: check that the computer is ready, then run ./run.sh and keep its output in
# results/. On macOS a double click works as well.
#   ./start-messung.command            full measurement (several hours)
#   ./start-messung.command --quick    one short round, to see that everything works
#   ./start-messung.command --check    only the checks, start nothing
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd -P)"
cd "$here" || exit 1

mode=full
case "${1:-}" in
  '') ;;
  --quick) mode=quick ;;
  --check) mode=check ;;
  *) echo "Unbekannte Option: $1 (erlaubt: --quick, --check)"; exit 2 ;;
esac

problems=0
problem() { echo "FEHLT    $*"; problems=$((problems + 1)); }
fine() { echo "ok       $*"; }
ask() {  # yes only for an explicit j or y; no input counts as no
  local answer=''
  read -r -p "$1 [j/N] " answer || true
  [[ "$answer" == [jJyY]* ]]
}

# ---- setup ------------------------------------------------------------------
for file in .venv/bin/python rust_backend/target/release/bench-backend web/dist/index.html; do
  [[ -e "$file" ]] || problem "$file (einmal ausführen: bash setup.sh)"
done
command -v node >/dev/null || problem "node ist nicht im Suchpfad"
playwright="${PLAYWRIGHT_MODULE:-/opt/homebrew/lib/node_modules/playwright/index.mjs}"
[[ -f "$playwright" ]] || problem "Playwright nicht gefunden: $playwright (PLAYWRIGHT_MODULE setzen)"
if [[ -f .data/full/manifest.json ]]; then
  fine "Testdaten vorhanden"
else
  free_gb=$(($(df -Pk . | awk 'NR==2 {print $4}') / 1024 / 1024))
  if ((free_gb < 30)); then problem "Platz für die Testdaten: ${free_gb} GB frei, gebraucht werden etwa 25 GB"
  else echo "Hinweis  Testdaten werden zuerst erzeugt (etwa 6 Minuten, ${free_gb} GB frei)"; fi
fi
((problems == 0)) && fine "Programme gebaut und vorhanden"

# ---- a measurement that is still running ------------------------------------
# Python processes of the measurement scripts that were started in this folder.
measuring() {
  local pid
  for pid in $(ps -Ao pid=,command= |
      awk 'tolower($2) ~ /python[0-9.]*$/ && $0 ~ /bench\/(equivalence|run_api|run_browser)\.py/ {print $1}'); do
    [[ "$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')" == "$here" ]] && echo "$pid"
  done
}
tree() {  # a process and everything it started (servers, load generator, browser)
  local child
  echo "$1"
  for child in $(pgrep -P "$1"); do tree "$child"; done
}
running="$(measuring | tr '\n' ' ')"
if [[ -n "$running" ]]; then
  echo "ACHTUNG  Es läuft bereits eine Messung (Prozess $running). Zwei gleichzeitig verfälschen sich."
  if [[ $mode == check ]]; then
    problems=$((problems + 1))
  elif ask "Die laufende Messung abbrechen und neu beginnen?"; then
    # The whole list first: after the parent is gone its children can no longer be found.
    all=()
    for pid in $running; do for each in $(tree "$pid"); do all+=("$each"); done; done
    kill "${all[@]}" 2>/dev/null
    for _ in $(seq 50); do [[ -z "$(measuring)" ]] && break; sleep 0.2; done
    [[ -z "$(measuring)" ]] || { echo "Die laufende Messung ließ sich nicht beenden."; exit 1; }
    sleep 1
    fine "laufende Messung beendet"
  else
    echo "Nichts verändert."; exit 1
  fi
fi

# The ports of the measured backends and of the test page must be free.
for port in 8801 8802 8803 $(sed -n 's/^PAGE_PORT *= *\([0-9]*\).*/\1/p' bench/*.py); do
  if [[ -z "$(measuring)" ]] && lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    problem "Port $port ist belegt: $(lsof -nP -t -iTCP:"$port" -sTCP:LISTEN | tr '\n' ' ')(Prozess beenden)"
  fi
done

if ((problems > 0)); then echo; echo "Nicht gestartet: bitte zuerst die Punkte oben beheben."; exit 1; fi

# ---- quiet computer ----------------------------------------------------------
doubts=0
if command -v pmset >/dev/null; then
  if pmset -g batt | grep -q "Battery Power"; then
    echo "ACHTUNG  Der Rechner läuft auf Akku. Bitte das Netzteil anschließen."; doubts=1
  else
    fine "Netzteil angeschlossen"
  fi
fi
if pgrep -f 'scripts/run_dashboard\.py' >/dev/null; then
  echo "ACHTUNG  Das Dashboard läuft noch. Bitte mit Ctrl+C beenden und den Browser-Tab schließen."; doubts=1
fi
if [[ $mode == check ]]; then
  echo; ((doubts == 0)) && echo "Alles bereit." || echo "Startklar, aber die Hinweise oben beeinflussen die Werte."
  exit 0
fi
if ((doubts > 0)) && ! ask "Trotzdem messen?"; then echo "Nicht gestartet."; exit 1; fi

# ---- measure -----------------------------------------------------------------
mkdir -p results
log="results/messung-$(date +%Y%m%d-%H%M%S).log"
echo
echo "Start $(date '+%d.%m.%Y %H:%M'). Während der Messung den Rechner nicht benutzen; Abbruch mit Ctrl+C."
echo "Ausgabe auch in: $here/$log"
echo
if [[ $mode == quick ]]; then ./run.sh --quick 2>&1 | tee "$log"; else ./run.sh 2>&1 | tee "$log"; fi
code=${PIPESTATUS[0]}
echo
if ((code == 0)); then
  echo "Fertig $(date '+%d.%m.%Y %H:%M'). Messwerte: $here/results/MESSWERTE.md"
else
  echo "Abgebrochen mit Fehler $code. Details: $here/$log"
fi
exit "$code"
