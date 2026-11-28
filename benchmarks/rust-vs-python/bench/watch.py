"""Follow a running benchmark in a terminal: one line per finished measurement. Reads only; Ctrl+C ends the view.

    .venv/bin/python bench/watch.py            # API run (results/api.jsonl)
    .venv/bin/python bench/watch.py browser    # browser run (results/browser.jsonl)
"""

import json
import statistics
import sys
import time

from common import RESULTS

NAMES = {'python': 'Python  ', 'rust': 'Rust    ', 'python-4w': 'Python×4'}


def describe(record):
    phase = record.get('phase', 'browser')
    backend = NAMES.get(record.get('backend'), record.get('backend', ''))
    head = f'{time.strftime("%H:%M:%S")}  Runde {record.get("round", "-")}  {backend}  '
    if phase == 'environment':
        return head + 'Messlauf gestartet'
    if phase == 'startup':
        return head + f'Start           bereit nach {record["ready_ms"]:.0f} ms'
    if 'scenario' in record:
        return head + f'Browser         {record["scenario"]} {record.get("format", "")}/{record.get("impl", "")} {record.get("options", "")}'
    parallel = f'  {record["concurrency"]}× parallel  {1000 * record["requests"] / record["wall_ms"]:.1f}/s' if phase == 'concurrency' else ''
    return head + (f'{phase:<15} {statistics.median(record["ms"]):9.1f} ms  {record["case"]}  '
                   f'[{record["variant"].replace("|-", "")}]{parallel}  {record.get("setting", "")}')


def main():
    path = RESULTS / ('browser.jsonl' if sys.argv[1:] == ['browser'] else 'api.jsonl')
    print(f'Verfolge {path}\nReihenfolge je Runde: Start, erste Anfrage, Antwortzeiten, parallele Last, Einstellungen.\n', flush=True)
    while not path.exists():
        time.sleep(1)
    with open(path) as lines:
        past = lines.readlines()
        print(f'… {len(past)} Messungen liegen schon vor. Die letzten 15:')
        for line in past[-15:]:
            print(describe(json.loads(line)).split('  ', 1)[1])
        pending = ''
        while True:
            pending += lines.readline()
            if pending.endswith('\n'):
                print(describe(json.loads(pending)), flush=True)
                pending = ''
            else:
                time.sleep(1)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
