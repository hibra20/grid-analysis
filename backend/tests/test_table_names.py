"""Files that still carry the earlier, software-prefixed table names."""

import json
import sqlite3
from contextlib import closing

import pytest

from app.analysis.validation import inspect_database
from app.simulation import dbgraph, gridlens_store
from app.simulation.integrity import check
from app.simulation.names import RENAMED, RENAMED_INDEXES
from app.simulation.store import LAYOUT_VERSION, ScenarioStore
from tests import large_dataset
from tests.qds_fixture import create_dummy_database

SOFTWARE_PREFIXES = ('gl_', 'pf_', 'rd_')


def objects(path, kind='table'):
    with closing(sqlite3.connect(path)) as db:
        return {row[0] for row in db.execute('SELECT name FROM sqlite_master WHERE type=?', (kind,))}


def with_earlier_names(path):
    """Turn a current file into one as layout 25 wrote it."""
    with closing(sqlite3.connect(path)) as db:
        present = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for old, new in RENAMED.items():
            if new in present:
                db.execute(f'ALTER TABLE "{new}" RENAME TO "{old}"')
        indexes = db.execute("SELECT name, sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL").fetchall()
        for old, new in RENAMED_INDEXES.items():
            for name, sql in indexes:
                if name == new:
                    db.execute(f'DROP INDEX "{new}"')
                    db.execute(sql.replace(new, old, 1))
        db.execute('PRAGMA user_version=25')
        db.commit()
    return path


@pytest.fixture
def earlier(tmp_path):
    return with_earlier_names(create_dummy_database(tmp_path / 'earlier.sqlite3'))


def read(store):
    # The view of an earlier file also carries the rowid its readers order by.
    return {table: sorted(repr({key: row[key] for key in row.keys() if key != 'rowid'})
                          for row in store.db.execute(f'SELECT * FROM {table}'))
            for table in ('assessments', 'study_catalog', 'scenarios', 'scenario_runs', 'run_values')}


def test_a_new_file_names_no_table_or_index_after_a_software(tmp_path):
    path = create_dummy_database(tmp_path / 'new.sqlite3')
    for kind in ('table', 'index', 'view'):
        assert not [name for name in objects(path, kind) if name.startswith(SOFTWARE_PREFIXES)]


def test_a_file_with_earlier_names_is_read_without_being_changed(earlier):
    assert 'gl_assessments' in objects(earlier) and 'assessments' not in objects(earlier)
    before = earlier.read_bytes()
    store = ScenarioStore(earlier)
    try:
        rows = read(store)
        assert rows['assessments'] or rows['scenarios']
        nodes = {node['id']: node for node in dbgraph.graph(store.db, earlier)['nodes']}
        assert 'assessments' in nodes and not [name for name in nodes if name.startswith(SOFTWARE_PREFIXES)]
    finally:
        store.close()
    report = inspect_database(earlier, all_analyses=True)
    assert not report['errors'], report
    assert check(earlier)['errors'] == []
    assert earlier.read_bytes() == before


def test_the_first_write_renames_the_tables_and_keeps_every_row(earlier):
    store = ScenarioStore(earlier)
    before = read(store)
    store.ensure_current_layout()
    try:
        assert store.db.execute('PRAGMA user_version').fetchone()[0] == LAYOUT_VERSION
        assert read(store) == before
        assert store.db.execute('PRAGMA foreign_key_check').fetchall() == []
        assert not gridlens_store.missing_indexes(store.db)
    finally:
        store.close()
    for kind in ('table', 'index'):
        assert not [name for name in objects(earlier, kind) if name.startswith(SOFTWARE_PREFIXES)]


def test_a_file_and_an_archive_with_earlier_names_are_exported_and_restored(tmp_path):
    pytest.importorskip('pyarrow')
    from app.archive import parquet

    source = tmp_path / 'source.sqlite3'
    analysis = large_dataset.build(source, model=large_dataset.Model(12, 2, 4, 24))['assessment_id']
    # Export reads a file that still has the earlier names.
    archive = parquet.export_analysis(with_earlier_names(source), analysis, tmp_path / 'archives')
    assert parquet.verify_archive(archive) == []
    # An archive written before the tables were renamed lists the earlier names in its manifest.
    manifest = archive / 'manifest.json'
    content = json.loads(manifest.read_text(encoding='utf-8'))
    earlier_name = {new: old for old, new in RENAMED.items()}
    for entry in content['files']:
        entry['table'] = earlier_name.get(entry['table'], entry['table'])
    manifest.chmod(0o600)  # archives are written read-only
    manifest.write_text(json.dumps(content), encoding='utf-8')
    assert parquet.verify_archive(archive) == []
    restored = tmp_path / 'restored.sqlite3'
    parquet.import_analysis(archive, restored)
    assert not [name for name in objects(restored) if name.startswith(SOFTWARE_PREFIXES)]
    with closing(sqlite3.connect(restored)) as db:
        assert db.execute('SELECT id FROM assessments').fetchall() == [(analysis,)]
