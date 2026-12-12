"""The optional table of native connections: its schema, and that reading never creates it."""

import sqlite3

import pytest

from app.simulation.store import LAYOUT_VERSION, ScenarioStore


@pytest.fixture
def native_store(tmp_path):
    store = ScenarioStore(tmp_path / 'terminals.sqlite3')
    store.db.execute(
        'INSERT INTO assessments (id,native_run_id,project,study_case,engine_version,created_at,settings,'
        "configuration,mode) VALUES ('a','r','p','s','1','2026-01-01','{}','{}','calculated')")
    yield store
    store.close()


def test_schema_has_bus_lookup_index_and_no_monitored_bus_foreign_key(native_store):
    db = native_store.db
    columns = [row['name'] for row in db.execute('PRAGMA table_info(element_terminals)')]
    assert columns == ['assessment_id', 'element_id', 'terminal', 'bus_id', 'bus_name', 'bus_path', 'nominal_kv']
    indexes = list(db.execute('PRAGMA index_info(element_terminals_bus)'))
    assert [row['name'] for row in indexes] == ['assessment_id', 'bus_id']
    assert all(row['table'] != 'elements' for row in db.execute('PRAGMA foreign_key_list(element_terminals)'))
    db.execute("INSERT INTO element_terminals VALUES('a','line','bus1','unmonitored','Bus','BusPath',NULL)")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO element_terminals VALUES('a','line','bus1','other','Bus','OtherPath',110)")


def test_layout24_read_does_not_create_persistent_terminal_table(tmp_path):
    path = tmp_path / 'layout24.sqlite3'
    store = ScenarioStore(path)
    store.db.executescript('DROP TABLE element_terminals; PRAGMA user_version=24;')
    store.close()
    before = path.read_bytes()
    store = ScenarioStore(path)
    try:
        assert store.db.execute('PRAGMA user_version').fetchone()[0] == 24
        assert not store.db.execute("SELECT 1 FROM main.sqlite_master WHERE name='element_terminals'").fetchone()
        assert path.read_bytes() == before
        store.ensure_current_layout()
        assert store.db.execute('PRAGMA user_version').fetchone()[0] == LAYOUT_VERSION
        assert store.db.execute("SELECT 1 FROM main.sqlite_master WHERE name='element_terminals'").fetchone()
        assert store.db.execute('SELECT COUNT(*) FROM element_terminals').fetchone()[0] == 0
    finally:
        store.close()
