"""Grid/voltage scopes of a run's course: combined from per-group figures, identical to filtering the raw values."""

import json
import sqlite3

import pytest

from app.simulation import grids, network, timepoint, values
from app.simulation.store import ScenarioStore


@pytest.fixture
def store(ieee39_example, tmp_path):
    path = tmp_path / 'results.sqlite3'
    with sqlite3.connect(ieee39_example) as original, sqlite3.connect(path) as target:
        original.backup(target)
    if values.folder(ieee39_example).is_dir():
        values.folder(path).symlink_to(values.folder(ieee39_example), target_is_directory=True)
    opened = ScenarioStore(path)
    yield opened
    opened.close()


def _filtered(store, run, grid, kv, scope):
    members = timepoint._run_groups(store, run)
    elements = [e for e, g, k in members if (grid is None or g == grid) and (kv is None or k == kv) and grids.in_scope(g, k, scope)]
    if not elements:
        return {}
    sql = timepoint._FALLBACK_SQL.replace('GROUP BY v.t', 'AND e.id IN ' + values.IDS + ' GROUP BY v.t')
    return {r[0]: tuple(r[1:]) for r in values.query(store.db, run, sql, (run, values.IdList(elements)))}


def test_every_scope_equals_filtering_the_raw_values(store):
    analysis = network.timeline(store)['analysis']
    runs = [r['OUTAGE'] for _row, r in network._scenarios(store, analysis)]
    assert values.file_of(store.db, values.database_of(store.db), runs[0]) is not None, 'fixture must use Parquet'
    members = timepoint._run_groups(store, runs[0])
    names = sorted({g for _e, g, _k in members})
    levels = sorted({k for _e, _g, k in members if k is not None})
    scopes = [(None, None, grids.parse_scope(json.dumps([names[0]]), None)), (names[-1], None, grids.FULL_SCOPE),
              (None, levels[0], grids.FULL_SCOPE), (None, None, grids.parse_scope(json.dumps(names), None)),
              (None, None, grids.parse_scope(None, json.dumps(levels[:1])))]
    for run in runs[:2]:
        for grid, kv, scope in scopes:
            combined = timepoint.run_times(store, run, grid, kv, scope)['rows']
            assert combined == _filtered(store, run, grid, kv, scope), (grid, kv, scope)
    # Everything excluded: no time steps at all, not zeros.
    assert timepoint.run_times(store, runs[0], None, None, grids.parse_scope(json.dumps(names), None))['rows'] == {}


def test_id_lists_bind_as_one_parameter_on_both_engines(store):
    analysis = network.timeline(store)['analysis']
    run = next(r['OUTAGE'] for _row, r in network._scenarios(store, analysis))
    ids = [row[0] for row in store.db.execute('SELECT id FROM analysis_elements WHERE run_id=?', (run,))]
    sql = f'SELECT COUNT(*) FROM analysis_elements WHERE run_id=? AND id IN {values.IDS}'
    assert store.db.execute(*values._bind_id_lists(sql, (run, values.IdList(ids)), True)).fetchone()[0] == len(ids)
    assert values.query(store.db, run, sql, (run, values.IdList(ids[:3])))[0][0] == 3  # DuckDB engine of the run
    with pytest.raises(ValueError):
        values._bind_id_lists('SELECT 1', (values.IdList(ids),), True)
