"""scripts/benchmark_pages.py must measure real answers: a request the server answers with nothing is no timing."""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import benchmark_pages

CELLS = ['evaluation: cells of every scenario', 'evaluation: cells, one month']


@pytest.fixture
def dashboard():
    """A stand-in server whose cells route behaves like the real one: repeated `ids`, at most 50, null if unknown."""
    state = {'listed': 60, 'known': 60, 'asked': []}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            route = url.path.removeprefix('/api/simulation/')
            status, answer = 200, {}
            if route == 'across-scenarios/index':
                answer = {'scenarios': [{'id': f's{i}'} for i in range(state['listed'])]}
            elif route == 'across-scenarios/cells':
                ids = parse_qs(url.query).get('ids', [])
                state['asked'].append(ids)
                known = {f's{i}' for i in range(state['known'])}
                status = 422 if len(ids) > 50 else 200
                answer = {'cells': {i: {} if i in known else None for i in ids}}
            elif route == 'scenarios/s0/times':
                answer = {'critical': [1_000_000]}
            elif route == 'network/timeline':
                answer = {'analysis': 'a'}
            body = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state['url'] = f'http://127.0.0.1:{server.server_port}'
    yield state
    server.shutdown()
    server.server_close()


def run(dashboard, monkeypatch, tmp_path):
    out = tmp_path / 'report.json'
    monkeypatch.setattr(sys, 'argv', ['benchmark_pages.py', '--base-url', dashboard['url'], '--repeats', '1',
                                      '--out', str(out)])
    benchmark_pages.main()
    return json.loads(out.read_text())['requests']


def test_the_cells_of_every_scenario_are_asked_for(dashboard, monkeypatch, tmp_path):
    report = run(dashboard, monkeypatch, tmp_path)
    assert [name for name in CELLS if 'error' in report[name]] == []
    assert {i for ids in dashboard['asked'] for i in ids} == {f's{i}' for i in range(60)}
    assert max(len(ids) for ids in dashboard['asked']) <= 50


def test_a_scenario_without_values_is_reported_not_timed(dashboard, monkeypatch, tmp_path):
    dashboard['known'] = 59
    report = run(dashboard, monkeypatch, tmp_path)
    assert all('s59' in report[name]['error'] for name in CELLS)
