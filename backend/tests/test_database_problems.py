"""A results file of another schema version is explained (409, code, path, versions, fix) and never touched."""

import hashlib
import sqlite3

from fastapi.testclient import TestClient

from app import database_problems
from app.analysis.schema import SCHEMA_VERSION
from app.simulation import settings


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def old_database(path, version=1):
    db = sqlite3.connect(path)
    db.execute('PRAGMA journal_mode=WAL')  # like the real files: a plain read-only open would leave -wal/-shm behind
    db.executescript(f"CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY); INSERT INTO schema_migrations VALUES ({version});")
    db.close()
    return path


def client_for(path, monkeypatch):
    from app.main import app
    monkeypatch.setattr(settings, 'ANALYSIS_DB_PATH', str(path))
    monkeypatch.setattr(settings, 'ANALYSIS_MODE', 'sqlite')
    return TestClient(app)


def test_an_older_schema_answers_409_with_everything_needed_to_fix_it(tmp_path, monkeypatch):
    path = old_database(tmp_path / 'old.sqlite3')
    before = sha(path)
    with client_for(path, monkeypatch) as client:
        response = client.get('/api/simulation/outage-management')
        again = client.get('/api/simulation/across-scenarios/index')
    assert response.status_code == 409 and again.status_code == 409
    body = response.json()
    assert body['code'] == 'database_outdated' and body['error_code'] == 'DATABASE_OUTDATED'
    assert body['found_version'] == 1 and body['expected_version'] == SCHEMA_VERSION and body['direction'] == 'older'
    assert body['path'] in (str(path), str(path.resolve()))
    assert body['detail'] == body['message']
    # What the user reads stays short: no path, schema number, command or variable name; those are technical details.
    shown = ' '.join([body['message'], *body['fixes']])
    assert not any(word in shown for word in (body['path'], 'Schema', 'scripts/', 'ANALYSIS_DB_PATH'))
    assert 'andere Datenbank' in shown and len(shown) < 200
    technical = ' '.join(body['technical'])
    assert '-DeleteDatabase' in technical and 'ANALYSIS_DB_PATH' in technical
    assert sha(path) == before and sorted(p.name for p in tmp_path.iterdir()) == ['old.sqlite3']


def test_a_newer_schema_asks_for_an_update_not_for_deleting(tmp_path, monkeypatch):
    path = old_database(tmp_path / 'new.sqlite3', SCHEMA_VERSION + 1)
    before = sha(path)
    with client_for(path, monkeypatch) as client:
        response = client.get('/api/simulation/outage-management')
    body = response.json()
    assert response.status_code == 409 and body['code'] == 'database_outdated' and body['direction'] == 'newer'
    assert body['found_version'] == SCHEMA_VERSION + 1 and 'Aktualisieren' in body['fixes'][0]
    assert '-DeleteDatabase' not in ' '.join(body['fixes'] + body['technical'])
    assert sha(path) == before


def test_a_foreign_sqlite_file_is_database_invalid(tmp_path, monkeypatch):
    path = tmp_path / 'foreign.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE notes (text TEXT)')
    before = sha(path)
    with client_for(path, monkeypatch) as client:
        response = client.get('/api/simulation/outage-management')
    body = response.json()
    assert response.status_code == 409 and body['code'] == 'database_invalid' and body['error_code'] == 'DATABASE_INVALID'
    assert body['found_version'] is None and body['expected_version'] == SCHEMA_VERSION
    assert body['message'] == 'Diese Datei ist keine gültige Ergebnisdatenbank.'
    assert sha(path) == before


def test_a_file_that_is_no_database_is_database_invalid(tmp_path, monkeypatch):
    path = tmp_path / 'text.sqlite3'
    path.write_bytes(b'this is not a database' * 200)
    before = sha(path)
    with client_for(path, monkeypatch) as client:
        response = client.get('/api/simulation/outage-management')
    assert response.status_code == 409 and response.json()['code'] == 'database_invalid'
    assert sha(path) == before


def test_a_usable_database_is_not_reported(tmp_path, monkeypatch):
    from app.simulation.store import ScenarioStore
    path = tmp_path / 'current.sqlite3'
    ScenarioStore(str(path)).close()
    assert database_problems.inspect(path) is None
    with client_for(path, monkeypatch) as client:
        assert client.get('/api/simulation/outage-management').status_code == 200


def test_the_startup_check_names_the_problem_in_one_line_and_changes_nothing(tmp_path, capsys):
    path = old_database(tmp_path / 'old.sqlite3')
    before = sha(path)
    assert database_problems.main([str(path)]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1 and lines[0].startswith('WARNING:') and 'Schema 1' in lines[0] and '-DeleteDatabase' in lines[0]
    assert database_problems.main([str(tmp_path / 'missing.sqlite3')]) == 0 and capsys.readouterr().out == ''
    assert sha(path) == before and sorted(p.name for p in tmp_path.iterdir()) == ['old.sqlite3']
