#!/usr/bin/env bash
# The complete benchmark: data (once), equivalence check, API and browser measurements, report tables.
# Takes several hours on the full dataset. Close other applications and connect the power supply first.
#   ./run.sh                full run (50,000 elements, 8,760 hours; about 10 GB, 25 GB while building)
#   ./run.sh --quick        one short round, to see that everything works
# An existing results/*.jsonl is moved aside, never appended to.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
py=.venv/bin/python
rounds=(--rounds 3)
[[ "${1:-}" == "--quick" ]] && rounds=(--rounds 1 --quick)
[[ -f .data/full/manifest.json ]] || $py generate.py
mkdir -p results
stamp="$(date +%Y%m%d-%H%M%S)"
for file in results/api.jsonl results/browser.jsonl; do
  if [[ -f "$file" ]]; then mv "$file" "${file%.jsonl}.$stamp.jsonl"; fi
done
# The excluded line ranges belong to the file that was just moved aside.
if [[ -f results/disturbed.json ]]; then mv results/disturbed.json "results/disturbed.$stamp.json"; fi
# Keep the computer awake while measuring (macOS).
awake=()
command -v caffeinate >/dev/null && awake=(caffeinate -dimsu)
$py bench/equivalence.py
${awake[@]+"${awake[@]}"} $py bench/run_api.py "${rounds[@]}"
${awake[@]+"${awake[@]}"} $py bench/run_browser.py "${rounds[@]}"
$py bench/report.py
