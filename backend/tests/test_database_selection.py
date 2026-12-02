import sqlite3

from fastapi.testclient import TestClient
import pytest

from app.analysis.bootstrap import get_repository
from app.analysis.repository import AnalysisRepository
from app.simulation import settings
from app.simulation.store import ScenarioStore
from tests.test_analysis import bundle


@pytest.fixture
def databases(tmp_path, monkeypatch):
    from app.main import app

    paths = [tmp_path / "first.sqlite3", tmp_path / "second.sqlite3"]
    for index, path in enumerate(paths):
        store = ScenarioStore(str(path))
        store.close()
        result = bundle()
        result.run.name = f"Scenario {index}"
        for sample in result.samples:
            if sample.value is not None:
                sample.value += index * 50
        repo = AnalysisRepository(str(path))
        repo.import_bundle(result)
        repo.close()
    monkeypatch.setattr(settings, "ANALYSIS_MODE", "sqlite")
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(paths[0]))
    with TestClient(app) as client:
        yield client, paths


def test_switch_reads_new_results_and_keeps_existing_requests_alive(databases):
    client, paths = databases
    old_repo = get_repository()
    assert client.get("/api/simulation/facilities").json()[0]["name"] == "Scenario 0"
    response = client.post("/api/simulation/database", json={"path": str(paths[1])})
    assert response.status_code == 200
    assert response.json()["path"] == str(paths[1])
    assert client.get("/api/health/ready").json()["database_path"] == str(paths[1])
    assert client.get("/api/simulation/database").json()["path"] == str(paths[1])
    assert client.get("/api/simulation/facilities").json()[0]["name"] == "Scenario 1"
    identifier = client.get("/api/simulation/facilities/run-a/components").json()[0][
        "id"
    ]
    series = client.get(f"/api/simulation/timeseries/raw/{identifier}/L").json()
    assert [point["value"] for point in series["data"]] == [130, 150, 170, None]
    assert old_repo.runs()[0]["name"] == "Scenario 0"
    assert (
        client.post(
            "/api/simulation/database", json={"path": str(paths[0])}
        ).status_code
        == 200
    )
    assert client.get("/api/simulation/facilities").json()[0]["name"] == "Scenario 0"


def test_invalid_paths_and_foreign_or_future_databases_leave_selection_intact(
    databases, tmp_path
):
    client, paths = databases
    missing = tmp_path / "typo.sqlite3"
    text = tmp_path / "text.sqlite3"
    text.write_text("not SQLite")
    foreign = tmp_path / "foreign.sqlite3"
    with sqlite3.connect(foreign) as db:
        db.execute("CREATE TABLE unrelated (id INTEGER)")
    with sqlite3.connect(paths[1]) as db:
        db.execute("UPDATE schema_migrations SET version=999")
    for path in (missing, text, foreign, paths[1], "relative.sqlite3"):
        response = client.post("/api/simulation/database", json={"path": str(path)})
        assert response.status_code == 422
        assert client.get("/api/simulation/database").json()["path"] == str(paths[0])
        assert (
            client.get("/api/simulation/facilities").json()[0]["name"] == "Scenario 0"
        )
    assert not missing.exists()
    with sqlite3.connect(foreign) as db:
        assert db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall() == [("unrelated",)]


def test_an_unreadable_schema_file_is_named_in_the_error(tmp_path, monkeypatch):
    import sqlite3

    from app.analysis import schema

    broken = tmp_path / "001_analysis.sql"
    broken.write_text("# not sql\n")
    monkeypatch.setattr(schema, "SCHEMA_FILE", broken)
    with pytest.raises(RuntimeError, match="001_analysis.sql"):
        schema.apply(sqlite3.connect(":memory:"))


def test_staging_multiple_databases_does_not_change_the_active_results(databases):
    client, paths = databases
    original = [path.read_bytes() for path in paths]
    for path in paths:
        preview = client.post('/api/simulation/database/preview', json={'path': str(path)})
        assert preview.status_code == 200
        assert preview.json()['path'] == str(path)
        checked = client.post('/api/simulation/database/validate', json={'path': str(path)})
        assert checked.status_code == 200
        assert checked.json()['source'] == str(path)
        assert checked.json()['status'] != 'invalid'
    assert client.get('/api/simulation/database').json()['path'] == str(paths[0])
    assert client.get('/api/simulation/facilities').json()[0]['name'] == 'Scenario 0'
    assert [path.read_bytes() for path in paths] == original


def test_metadata_loading_does_not_scan_values(databases, monkeypatch):
    from app.analysis import validation

    client, paths = databases
    calls = []
    original = validation._inspect_contents

    def inspect(*args):
        if str(args[1]) == str(paths[1]):
            calls.append(True)
        return original(*args)

    validation._reports.clear()
    monkeypatch.setattr(validation, '_inspect_contents', inspect)
    assert client.post('/api/simulation/database/preview', json={'path': str(paths[1])}).status_code == 200
    assert not calls
    assert client.post('/api/simulation/database/validate', json={'path': str(paths[1])}).status_code == 200
    assert calls


def test_staging_rejects_bad_files_and_respects_disabled_access(databases, tmp_path, monkeypatch):
    client, paths = databases
    broken = tmp_path / 'broken.sqlite3'
    broken.write_text('broken')
    for endpoint in ('preview', 'validate'):
        for path in (str(broken), str(tmp_path / 'missing.sqlite3'), 'relative.sqlite3'):
            assert client.post(f'/api/simulation/database/{endpoint}', json={'path': path}).status_code == 422
        monkeypatch.setattr(settings, 'ALLOW_DB_SWITCH', False)
        assert client.post(f'/api/simulation/database/{endpoint}', json={'path': str(paths[1])}).status_code == 403
        monkeypatch.setattr(settings, 'ALLOW_DB_SWITCH', True)
    assert client.get('/api/simulation/database').json()['path'] == str(paths[0])
