"""Browser measurements (benchmarks B and C): starts one backend at a time and runs web/drive.mjs against it.

    ../../frontend/node_modules/.bin/vite build --config web/vite.config.mjs
    .venv/bin/python bench/run_browser.py [--rounds 3] [--quick]
Needs Playwright for Node with Chromium (PLAYWRIGHT_MODULE points to its index.mjs).
"""

import argparse
import json
import subprocess
import sys
import time

from common import BACKENDS, RESULTS, ROOT, base, fetch, server

PAGE_PORT = 8810


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--out', default=str(RESULTS / 'browser.jsonl'))
    args = parser.parse_args()
    RESULTS.mkdir(exist_ok=True)
    pages = subprocess.Popen([sys.executable, '-m', 'http.server', str(PAGE_PORT), '--bind', '127.0.0.1',
                              '--directory', str(ROOT / 'web/dist')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    started = time.time()
    try:
        page = f'http://127.0.0.1:{PAGE_PORT}/index.html'
        for _ in range(100):
            try:
                fetch(page, timeout=1)
                break
            except OSError:
                time.sleep(0.05)
        for round_ in range(1, args.rounds + 1):
            for backend in (BACKENDS if round_ % 2 else BACKENDS[::-1]):
                with server(backend) as (_info, sampler):
                    sampler.reset()
                    command = ['node', str(ROOT / 'web/drive.mjs'), backend, base(backend), page, str(round_), args.out]
                    subprocess.run(command + (['quick'] if args.quick else []), check=True, timeout=3600)
                    usage = sampler.reading()
                    with open(args.out, 'a') as out:
                        out.write(json.dumps({'backend': backend, 'round': round_, 'scenario': 'server', 'result': usage}) + '\n')
                print(f'[{(time.time() - started) / 60:6.1f} min] round {round_} {backend} done', flush=True)
    finally:
        pages.terminate()
        pages.wait()


if __name__ == '__main__':
    main()
