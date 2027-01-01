"""What a start of the dashboard need not calculate again: the raw scan of the value files and the prepared evaluation."""

import json
import os
import random
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pyarrow as pa
import pytest
from fastapi.testclient import TestClient

from app.analysis import checked, validation
from app.main import app
from app.simulation import across, settings, sweeps, values
from app.simulation.store import ScenarioStore
from tests import large_dataset

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import refresh_summaries


def restart():
    validation._reports.clear()
    validation._raw.clear()
    across._CELLS_CACHE.clear()


def report_of(path):
    restart()
    return {key: value for key, value in validation.inspect_database(path).items() if key != 'checked_at'}


@pytest.fixture
def database(tmp_path):
    path = tmp_path / 'results.sqlite3'
    large_dataset.build(path, branches=12, cases=2, contingencies=4, window=12)
    restart()
    return path


@pytest.fixture
def scans(monkeypatch):
    """Which checks read a value file."""
    done, faults, scan = [], sweeps.faults, checked.remembered
    monkeypatch.setattr(sweeps, 'faults', lambda db, result: done.append('sweep') or faults(db, result))
    monkeypatch.setattr(checked, 'remembered', lambda database, parts, run: scan(
        database, parts, lambda: (parts[0] == 'run' and done.append('run')) or run()))
    return done


def test_the_next_start_does_not_scan_unchanged_files_again(database, scans):
    before = database.read_bytes()
    first = report_of(database)
    assert scans.count('run') == 3 and scans.count('sweep') == 4
    scans.clear()
    assert report_of(database) == first and scans == []
    assert database.read_bytes() == before


def test_a_changed_file_is_scanned_and_reported_although_size_and_time_are_the_same(database, scans):
    report_of(database)
    with closing(sqlite3.connect(database)) as db:
        file = values.folder(database) / db.execute('SELECT path FROM run_values LIMIT 1').fetchone()[0]
    stat, content = file.stat(), bytearray(file.read_bytes())
    content[len(content) // 3] ^= 0xFF
    file.chmod(0o644)
    file.write_bytes(content)
    os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    scans.clear()
    found = report_of(database)
    assert scans == ['run']
    assert {'checksum_mismatch', 'invalid_parquet'} & {item['code'] for item in found['issues']}


@pytest.mark.parametrize('content', ['', '{', '[]', '{"version": 0, "results": {}}', '{"version": 1, "results": 3}'])
def test_a_damaged_shortcut_is_ignored(database, scans, content):
    first = report_of(database)
    checked.file_of(database).write_text(content)
    scans.clear()
    assert report_of(database) == first and len(scans) == 7


def test_a_folder_without_write_access_only_costs_the_shortcut(database, scans, monkeypatch):
    def refused(*_args, **_kwargs):
        raise PermissionError
    monkeypatch.setattr(checked.tempfile, 'mkstemp', refused)
    first = report_of(database)
    assert report_of(database) == first and len(scans) == 14 and not checked.file_of(database).exists()


def test_outdated_evaluations_are_prepared_on_request_only(database, capsys):
    def stored():
        with closing(sqlite3.connect(database)) as db:
            return {name: json.loads(payload) for name, payload in db.execute('SELECT scenario_id,payload FROM scenario_cells')}
    original = stored()
    assert refresh_summaries.main([str(database)]) == 0 and 'nothing to do' in capsys.readouterr().out
    with closing(sqlite3.connect(database)) as db:
        db.execute("UPDATE scenario_cells SET payload=json_remove(payload,'$.cells_version')")
        db.commit()
    old = stored()
    assert refresh_summaries.main([str(database)]) == 0 and capsys.readouterr().out.count('outdated: ') == 2
    assert stored() == old
    assert refresh_summaries.main([str(database), '--apply']) == 0
    fresh = stored()
    store = ScenarioStore(str(database))
    try:
        for name, cells in fresh.items():
            assert cells == json.loads(json.dumps(across._scenario_cells(store, name, across.DEFAULT_LIMITS)))
            assert cells.keys() == original[name].keys()
            assert across._prepared_cells(store.db, name, across.DEFAULT_LIMITS) is not None
    finally:
        store.close()
    assert refresh_summaries.main([str(database)]) == 0 and 'nothing to do' in capsys.readouterr().out


def test_refresh_refuses_a_file_that_is_not_a_results_database(tmp_path):
    missing = tmp_path / 'none.sqlite3'
    assert refresh_summaries.main([str(missing), '--apply']) == 2 and not missing.exists()
    with closing(sqlite3.connect(tmp_path / 'other.sqlite3')) as db:
        db.execute('CREATE TABLE something (x)')
    assert refresh_summaries.main([str(tmp_path / 'other.sqlite3'), '--apply']) == 2


def test_the_default_analysis_is_checked_once_for_both_ways_to_ask(database, monkeypatch):
    runs, inspect = [], validation._inspect_contents
    monkeypatch.setattr(validation, '_inspect_contents', lambda *args: runs.append(1) or inspect(*args))
    unnamed = validation.inspect_database(database)
    assert unnamed['analysis'] and validation.inspect_database(database, unnamed['analysis']) == unnamed and len(runs) == 1


def test_kept_answers_follow_a_change_of_the_database(database, monkeypatch):
    monkeypatch.setattr(settings, 'ANALYSIS_MODE', 'sqlite')
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(database))
    with closing(sqlite3.connect(database)) as db:
        scenario = db.execute('SELECT id FROM scenarios ORDER BY rowid LIMIT 1').fetchone()[0]
    with TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000)) as client:
        for url, sql in (('/api/simulation/scenarios/%s/n1-states' % scenario, "DELETE FROM assessment_results WHERE kind LIKE '%n-1%'"),
                         ('/api/simulation/across-scenarios/quality-strip', 'DELETE FROM scenario_runs')):
            first = client.get(url)
            assert first.status_code == 200 and client.get(url).content == first.content
            with closing(sqlite3.connect(database)) as db:
                assert db.execute(sql).rowcount
                db.commit()
            changed = client.get(url)
            assert changed.status_code == 200 and changed.content != first.content


@pytest.mark.parametrize('group', [1, 3, 256])
@pytest.mark.parametrize('seed', range(4))
def test_the_summaries_of_a_sweep_equal_a_plain_count(tmp_path, monkeypatch, seed, group):
    """Independent of how many columns are summarised at once; the reference goes through the cells one by one."""
    monkeypatch.setattr(sweeps, 'COLUMNS_PER_GROUP', group)
    rng, faults, times = random.Random(seed), ['a', 'b', 'c', 'd'], [0, 3600, 7200]
    limits = [('loading', None, 100.0), ('loading', None, None), ('voltage', .9, 1.1), ('voltage', None, 1.1),
              ('voltage', .9, None), ('voltage', None, None), ('loading', None, 80.0)]
    columns = dict(enumerate(limits))
    # A number, -inf (inside the recording limits) or +inf (no value); column 6 has no value at all.
    cells = {(k, n, t): float('-inf') if k == 6 or (draw := rng.random()) < .3 else float('inf') if draw < .4 else
             rng.choice([80.0, 100.0, 100.5, 130.0] if limits[k][0] == 'loading' else [.85, .9, 1.0, 1.1, 1.2])
             for k in columns for n in range(4) for t in times}
    writer = sweeps.SweepWriter(tmp_path / 'r.sqlite3', 'r', columns, faults, times)
    writer.rows([(t, [0, 1, 2, 3], {3}) for t in times])
    for k in columns:
        bad = [(n, t, None, 'read_error') for n in range(4) for t in times if cells[k, n, t] == float('inf')]
        writer.cells(k, [(t, pa.array(range(4), pa.int32()), pa.array([cells[k, n, t] for n in range(4)], pa.float64())) for t in times], bad)
    writer._flush()
    writer.writer.close()

    def outside(k, v):
        _metric, low, high = limits[k]
        return (high is not None and v > high) or (low is not None and v < low)
    real = {key: v for key, v in cells.items() if abs(v) != float('inf')}
    column_rows, pair_rows = [], []
    for k, (metric, low, high) in columns.items():
        own = [(v, t, n) for (c, n, t), v in real.items() if c == k]
        if not own:
            continue
        least, most = min(own), min(own, key=lambda cell: (-cell[0], cell[1], cell[2]))
        over = [t for v, t, _n in own if outside(k, v)]
        excess = ([most[0] - high] if high is not None else []) + ([low - least[0]] if low is not None else [])
        column_rows.append(('r', k, metric, least[0], least[1], faults[least[2]], most[0], most[1], faults[most[2]], low, high,
                            max(excess) if excess else None, len(set(over)), len(over)))
        for n in range(4):
            above = [(-v, t) for v, t, m in own if m == n and v > (100.0 if high is None else high)]
            if metric == 'loading' and above:
                pair_rows.append(('r', faults[n], k, -min(above)[0], min(above)[1], len(above), high))
    assert sorted(writer.column_rows) == column_rows
    assert sorted(writer.pair_rows, key=lambda row: (row[2], row[1])) == pair_rows
    time_rows = []
    for metric in ('loading', 'voltage'):
        for t in times:
            own = [(v, k, n) for (k, n, at), v in real.items() if at == t and limits[k][0] == metric]
            low, high = (min(own), min(own, key=lambda c: (-c[0], c[1], c[2]))) if own else (None, None)
            over = [(k, n) for v, k, n in own if outside(k, v)]
            edges = [x for cell in (low, high) for x in ((cell[0], cell[1], faults[cell[2]]) if cell else (None,) * 3)]
            time_rows.append(('r', metric, t, *edges, len(over), len({k for k, _ in over}), len({n for _, n in over}), 4, 1))
    assert writer._time_rows() == time_rows
