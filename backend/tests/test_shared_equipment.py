"""Equipment stored once (layout 28): the views behave like the tables they replaced, earlier files keep their tables."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.analysis import metadata
from app.archive.parquet import export_analysis, import_analysis
from app.simulation import integrity, settings
from app.simulation.store import LAYOUT_VERSION, ScenarioStore
from tests import large_dataset
from tests.stored_values import add_series

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import compact_database

SMALL = dict(branches=12, cases=2, contingencies=4, window=12)


@pytest.fixture
def db(tmp_path):
    store = ScenarioStore(str(tmp_path / 'views.sqlite3'))
    for run in ('one', 'two'):
        store.db.execute('INSERT INTO analysis_runs VALUES(?,?,?,?,?,?)', (run, run, 'p', 's', 'test', 'completed'))
        store.db.execute("INSERT INTO analysis_metrics VALUES(?,'loading','loading','%',NULL,100)", (run,))
    store.db.commit()
    yield store.db
    store.close()


def element(db, run, name='Line', path='Grid/Line'):
    db.execute("INSERT INTO analysis_elements VALUES(?,'L',?,'ElmLne','line',?)", (run, name, path))


def begin_earlier_file(path):
    """An empty file as layout 27 created it: the four names are tables."""
    with closing(sqlite3.connect(path)) as db:
        db.executescript('''
            CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY); INSERT INTO schema_migrations VALUES(2);
            CREATE TABLE analysis_runs (id TEXT PRIMARY KEY, name TEXT NOT NULL, project TEXT NOT NULL,
                study_case TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL);
            CREATE TABLE analysis_metrics (run_id TEXT NOT NULL REFERENCES analysis_runs(id), id TEXT NOT NULL,
                name TEXT NOT NULL, unit TEXT NOT NULL, lower REAL, upper REAL, PRIMARY KEY (run_id, id));
            CREATE TABLE analysis_values (series_id INTEGER NOT NULL REFERENCES analysis_series(id), t INTEGER NOT NULL,
                value REAL, PRIMARY KEY (series_id, t)) WITHOUT ROWID;''')
        for name in ('analysis_elements', 'analysis_series'):
            db.execute(metadata.LOGICAL[name])
        db.commit()
    ScenarioStore(str(path), migrate=True).close()


def kinds(path):
    with closing(sqlite3.connect(path)) as db:
        return {name: kind for name, kind in db.execute('SELECT name,type FROM sqlite_master')
                if name in (*metadata.LOGICAL, *metadata.STORED)}


@pytest.fixture(scope='module')
def earlier(tmp_path_factory):
    path = tmp_path_factory.mktemp('earlier') / 'earlier.sqlite3'
    begin_earlier_file(path)
    large_dataset.build(path, **SMALL)
    return path


@pytest.fixture(scope='module')
def compacted(earlier, tmp_path_factory):
    path = tmp_path_factory.mktemp('compacted') / 'new.sqlite3'
    before = earlier.read_bytes()
    assert compact_database.main([str(earlier), str(path)]) == 0
    assert earlier.read_bytes() == before
    return path


def test_equipment_of_two_runs_is_stored_once(db):
    element(db, 'one')
    element(db, 'two')
    assert db.execute('SELECT COUNT(*) FROM equipment').fetchone()[0] == 1
    assert [tuple(row) for row in db.execute('SELECT * FROM analysis_elements ORDER BY run_id')] == [
        (run, 'L', 'Line', 'ElmLne', 'line', 'Grid/Line') for run in ('one', 'two')]


def test_a_run_keeps_the_name_it_was_saved_with(db):
    element(db, 'one')
    element(db, 'two', name='Renamed', path=None)
    assert [tuple(row) for row in db.execute('SELECT name,path FROM analysis_elements ORDER BY run_id')] == [
        ('Line', 'Grid/Line'), ('Renamed', None)]
    # The same id twice in one run is refused, also under another name.
    with pytest.raises(sqlite3.IntegrityError, match='UNIQUE constraint failed: analysis_elements'):
        element(db, 'one', name='Renamed')


def test_series_and_limits_need_their_run_element_and_metric(db):
    element(db, 'one')
    series = add_series(db, 'one', 'loading', 'L')
    assert tuple(db.execute('SELECT * FROM analysis_series').fetchone()) == (series, 'one', 'loading', 'L')
    db.execute("INSERT INTO element_limits VALUES('one','L','loading',NULL,80.5)")
    assert metadata.limits(db, 'one') == {('L', 'loading'): (None, 80.5)} and metadata.limits(db, 'two') == {}
    for run, metric, name in (('two', 'loading', 'L'), ('one', 'voltage', 'L'), ('one', 'loading', 'X'), ('none', 'loading', 'L'),
                              ('one', 'loading', 'L')):
        with pytest.raises(sqlite3.IntegrityError):
            add_series(db, run, metric, name)
    for run, name in (('two', 'L'), ('one', 'X'), ('one', 'L')):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO element_limits VALUES(?,?,'loading',0,1)", (run, name))


def test_deleting_through_the_views_leaves_other_runs_alone(db):
    for run in ('one', 'two'):
        element(db, run)
        add_series(db, run, 'loading', 'L')
        db.execute("INSERT INTO element_limits VALUES(?,'L','loading',0,1)", (run,))
    for name in ('element_limits', 'analysis_series', 'analysis_elements', 'analysis_metrics'):
        db.execute(f"DELETE FROM {name} WHERE run_id='one'")
        assert db.execute(f'SELECT run_id FROM {name}').fetchall()[0][0] == 'two'
    db.execute("DELETE FROM analysis_runs WHERE id='one'")
    assert [tuple(row) for row in db.execute('SELECT run_id FROM run_keys')] == [('two',)]
    assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_result_columns_are_checked_like_the_table(db):
    db.execute('PRAGMA foreign_keys=OFF')  # a result without its analysis
    db.execute("INSERT INTO assessment_results(id,assessment_id,case_id,kind,native_name,native_path,status,reason,metadata) "
               "VALUES('r','a','C1','n-1','','','CALCULATED','','{}')")
    row = ('r', 0, 'L', 'Line', 'Grid/Line', 'ElmLne', 'c:loading', 'loading', '%')
    insert = 'INSERT INTO result_columns VALUES(?,?,?,?,?,?,?,?,?)'
    db.execute(insert, row)
    assert tuple(db.execute('SELECT * FROM result_columns').fetchone()) == row
    for wrong in (row, ('none', *row[1:]), ('r', 1, *row[2:7], None, '%')):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(insert, wrong)
    db.execute("DELETE FROM result_columns WHERE result_id='r'")
    assert db.execute('SELECT COUNT(*) FROM result_equipment').fetchone()[0] == 0


def test_a_new_file_finds_an_element_of_a_run_by_key_before_its_first_import(db):
    plan = ' '.join(row[3] for row in db.execute(
        "EXPLAIN QUERY PLAN SELECT id FROM analysis_series WHERE run_id='one' AND element_id='L'"))
    assert 'SCAN' not in plan and 'equipment_id (id=?)' in plan and '(run=? AND equipment=?' in plan, plan


@pytest.mark.parametrize('kind', ['earlier', 'compacted'])
def test_an_import_measures_the_metadata_and_not_the_values(request, kind):
    """Sampled figures of the large value tables led to plans that read all cells once per branch."""
    with closing(sqlite3.connect(request.getfixturevalue(kind))) as db:
        rows = dict(db.execute('SELECT tbl, stat FROM sqlite_stat1').fetchall())
        names = metadata.LOGICAL if kind == 'earlier' else metadata.STORED
        assert set(names) <= set(rows) and not {'analysis_values', 'result_values'} & set(rows)
        name = 'analysis_series' if kind == 'earlier' else 'run_series'
        assert rows[name].split()[0] == str(db.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0])


def test_an_earlier_file_keeps_its_tables_when_it_is_written(earlier):
    assert kinds(earlier) == dict.fromkeys(metadata.LOGICAL, 'table')
    with closing(sqlite3.connect(earlier)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == LAYOUT_VERSION
    assert integrity.check(earlier)['errors'] == []


def test_the_compact_copy_answers_like_the_original(earlier, compacted, monkeypatch):
    assert kinds(compacted) == {**dict.fromkeys(metadata.LOGICAL, 'view'), **dict.fromkeys(metadata.STORED, 'table')}
    assert integrity.check(compacted)['errors'] == []
    with closing(sqlite3.connect(compacted)) as db:
        stored, used = (db.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0] for name in ('equipment', 'analysis_elements'))
        assert 0 < stored < used
    from app.main import app

    def answers(path):
        monkeypatch.setattr(settings, 'ANALYSIS_MODE', 'sqlite')
        monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
        with TestClient(app) as client:
            def get(url, **params):
                response = client.get('/api/simulation' + url, params=params)
                assert response.status_code == 200, (url, response.text[:300])
                return response.json()
            index = get('/across-scenarios/index')
            scenario = index['scenarios'][-1]['id']
            t = get(f'/scenarios/{scenario}/times')['period'][0]
            snapshot = get(f'/scenarios/{scenario}/snapshot', t=t, metric='voltage')
            with closing(sqlite3.connect(path)) as db:
                name = db.execute("SELECT element_id FROM elements WHERE class_name='ElmTerm' ORDER BY element_id").fetchone()[0]
            return [index, snapshot, get('/across-scenarios', scenarios=scenario), get('/grids'), get('/facilities'),
                    get('/network/equipment-at-time', t=t, element=name), get('/network/equipment-availability', element=name),
                    *(get(f'/scenarios/{scenario}/{view}', kind=kind) for view in ('n1-pairs', 'n1-course') for kind in ('n-1', "(n-1)'")),
                    get(f'/scenarios/{scenario}/n1-states'), get('/across-scenarios/distribution')]

    for before, after in zip(answers(earlier), answers(compacted), strict=True):
        assert json.dumps(after, sort_keys=True) == json.dumps(before, sort_keys=True)


def test_the_copy_never_replaces_a_file_or_reads_a_foreign_one(earlier, tmp_path, capsys):
    target = tmp_path / 'there.sqlite3'
    target.write_bytes(b'mine')
    assert compact_database.main([str(earlier), str(target)]) == 2 and target.read_bytes() == b'mine'
    foreign = tmp_path / 'foreign.sqlite3'
    with closing(sqlite3.connect(foreign)) as db:
        db.execute('CREATE TABLE something (x)')
    assert compact_database.main([str(foreign), str(tmp_path / 'new.sqlite3')]) == 2
    assert compact_database.main([str(tmp_path / 'none.sqlite3'), str(tmp_path / 'new.sqlite3')]) == 2
    assert not (tmp_path / 'new.sqlite3').exists() and not list(tmp_path.glob('.compact-*'))


def test_a_copy_that_differs_is_not_published(earlier, tmp_path, monkeypatch):
    monkeypatch.setattr(compact_database, '_digest', lambda db, table, columns, seen=[]: seen.append(1) or len(seen))
    assert compact_database.main([str(earlier), str(tmp_path / 'new.sqlite3')]) == 1
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('kind', ['earlier', 'compacted'])
def test_an_archive_of_either_kind_of_file_is_restored(request, tmp_path, kind):
    source, target = request.getfixturevalue(kind), tmp_path / 'target.sqlite3'
    with closing(sqlite3.connect(source)) as db:
        analysis = db.execute('SELECT id FROM assessments').fetchone()[0]
    import_analysis(export_analysis(str(source), analysis, tmp_path / 'archive'), str(target))
    assert kinds(target)['analysis_series'] == 'view'
    with closing(sqlite3.connect(source)) as a, closing(sqlite3.connect(target)) as b:
        for name in ('analysis_elements', 'element_limits', 'result_columns'):
            query = f'SELECT * FROM {name}'
            assert sorted(a.execute(query), key=repr) == sorted(b.execute(query), key=repr) != []
        query = 'SELECT run_id,metric_id,element_id FROM analysis_series'
        assert sorted(a.execute(query)) == sorted(b.execute(query)) != []
    assert integrity.check(target)['errors'] == []
