"""The index of the n-1 comparison (reference column per element): who creates it, and that it changes no result."""

import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

from app.simulation import integrity, sweeps
from app.simulation.chart_analysis import CACHE, calculate
from app.simulation.chart_data import ChartQuery
from app.simulation.store import ScenarioStore
from tests import large_dataset

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import add_indexes

INDEX = 'result_columns_element'


def has_index(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name=?", (INDEX,)).fetchone() is not None


def drop_index(path):
    """An existing database, written before the index existed."""
    with closing(sqlite3.connect(path)) as db:
        db.execute('DROP INDEX ' + INDEX)
        db.commit()


@pytest.fixture
def database(tmp_path):
    path = tmp_path / 'results.sqlite3'
    large_dataset.build(path, branches=12, cases=2, contingencies=4, window=12)
    return path


def test_a_new_database_has_the_index(tmp_path):
    path = tmp_path / 'new.sqlite3'
    ScenarioStore(str(path)).close()
    assert has_index(path)


def test_opening_an_existing_database_does_not_add_it(database):
    drop_index(database)
    with closing(sqlite3.connect(database)) as db:
        before = db.execute('PRAGMA user_version').fetchone()[0]
    ScenarioStore(str(database)).close()
    assert not has_index(database)
    with closing(sqlite3.connect(database)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == before


def test_the_next_import_into_an_existing_database_creates_it(database):
    drop_index(database)
    large_dataset.build(database, branches=8, cases=1, contingencies=2, window=12)
    assert has_index(database)


def test_the_command_reports_first_and_creates_only_on_request(database, capsys):
    drop_index(database)
    content = database.read_bytes()
    assert add_indexes.main([str(database)]) == 0
    assert 'missing: ' + INDEX in capsys.readouterr().out
    assert not has_index(database) and database.read_bytes() == content
    assert add_indexes.main([str(database), '--apply']) == 0
    assert 'created: ' + INDEX in capsys.readouterr().out
    assert has_index(database)
    assert add_indexes.main([str(database), '--apply']) == 0
    assert 'nothing to do' in capsys.readouterr().out


def test_the_command_refuses_a_file_that_is_not_a_results_database(tmp_path, capsys):
    missing = tmp_path / 'none.sqlite3'
    assert add_indexes.main([str(missing), '--apply']) == 2
    assert not missing.exists()
    other = tmp_path / 'other.sqlite3'
    with closing(sqlite3.connect(other)) as db:
        db.execute('CREATE TABLE something (x)')
    assert add_indexes.main([str(other), '--apply']) == 2


def test_a_missing_index_is_a_warning_of_the_check(database):
    title = 'index missing: ' + INDEX
    assert title not in {item['title'] for item in integrity.check(database)['warnings']}
    drop_index(database)
    found = integrity.check(database)
    assert title in {item['title'] for item in found['warnings']} and found['errors'] == []


def test_the_comparison_looks_up_the_reference_column_without_the_index(database):
    """An existing file may lack the index; reading the whole reference sweep per element took minutes."""
    drop_index(database)
    with closing(sqlite3.connect(database)) as db:
        result = db.execute("SELECT id FROM assessment_results WHERE kind='n-1' LIMIT 1").fetchone()[0]
        plan = [row[3] for row in db.execute('EXPLAIN QUERY PLAN ' + sweeps.COMPARED_COLUMNS_SQL,
                                             (result, 'loading', result, 'loading'))]
    reference = [step for step in plan if step.startswith('SEARCH rc ')]
    assert reference and 'element_id=?' in reference[0], plan


@pytest.mark.parametrize('metric', ['loading', 'voltage'])
@pytest.mark.parametrize('mode', ['maximum', 'delta', 'duration', 'verdict'])
def test_the_comparison_chart_is_the_same_with_and_without_the_index(database, metric, mode):
    def chart():
        CACHE.clear()
        store = ScenarioStore(str(database))
        try:
            scenarios = [row[0] for row in store.db.execute('SELECT id FROM scenarios ORDER BY id')]
            panels = calculate(store, ChartQuery(kind='contingency', scenarios=scenarios, metric=metric, mode=mode))['panels']
        finally:
            store.close()
        return [{**panel, 'rows': sorted(panel['rows'], key=repr)} for panel in panels]

    with_index = chart()
    drop_index(database)
    without = chart()
    assert with_index == without
    assert any(panel['rows'] for panel in with_index)
