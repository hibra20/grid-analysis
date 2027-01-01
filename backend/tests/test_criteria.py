"""Versioned criteria profiles: every change a new immutable version, earlier versions can be made active again."""

import pytest
from fastapi.testclient import TestClient

from app.simulation import criteria, settings


def test_every_change_is_a_new_version_and_nothing_is_overwritten(tmp_path):
    database = tmp_path / "results.sqlite3"
    first = criteria.profile(database)
    assert first["active"] == 0 and first["current"]["values"] == criteria.DEFAULTS
    saved = criteria.save(database, {"overload": 105.0, "clear": 115.0, "severe": 125.0}, "Winter")
    assert saved["active"] == 1 and saved["current"]["values"]["overload"] == 105.0 and saved["current"]["name"] == "Winter"
    again = criteria.save(database, {"aggravationPp": 3.0})
    assert again["active"] == 2 and [v["version"] for v in again["versions"]] == [2, 1, 0]
    assert next(v for v in again["versions"] if v["version"] == 1)["values"]["overload"] == 105.0, "unchanged"
    assert criteria.activate(database, 1)["current"]["values"]["severe"] == 125.0
    with pytest.raises(KeyError):
        criteria.activate(database, 9)


def test_a_value_nobody_chose_follows_the_default_of_today(tmp_path):
    import json
    database = tmp_path / "results.sqlite3"
    values = {**criteria.DEFAULTS, "overload": 105.0, "aggravationPp": 2.0, "voltageMargin": 0.03}
    file = criteria.path_for(database)
    file.write_text(json.dumps({"active": 1, "versions": [
        {"version": 1, "name": "Winter", "created_at": None, "rules_version": "1", "values": values}]}), encoding="utf-8")
    before = file.read_text(encoding="utf-8")
    current = criteria.profile(database)["current"]["values"]
    assert (current["aggravationPp"], current["voltageMargin"], current["overload"]) == (0.1, 0.03, 105.0)
    assert file.read_text(encoding="utf-8") == before
    # Saved under the rules of today, the same number is a choice.
    assert criteria.save(database, {"aggravationPp": 2.0})["current"]["values"]["aggravationPp"] == 2.0


def test_invalid_criteria_are_refused_with_every_reason():
    with pytest.raises(ValueError, match="rise from warning"):
        criteria.validate({"warning": 120.0})
    with pytest.raises(ValueError, match="lower voltage limit"):
        criteria.validate({"voltageLower": 1.2})
    with pytest.raises(ValueError, match="unknown criterion"):
        criteria.validate({"loadingMax": 1.0})


def test_the_api_saves_and_refuses_on_a_read_only_server(tmp_path, monkeypatch):
    from tests import large_dataset
    path = tmp_path / "criteria.sqlite3"
    large_dataset.build(path, branches=5, cases=1, contingencies=0, window=6)
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))
    monkeypatch.setattr(settings, "ALLOW_DB_SWITCH", True)
    from app.main import app
    client = TestClient(app)
    assert client.get("/api/simulation/criteria").json()["active"] == 0
    saved = client.post("/api/simulation/criteria", json={"values": {"overload": 102}, "name": "Test"})
    assert saved.status_code == 200 and saved.json()["active"] == 1
    assert client.post("/api/simulation/criteria", json={"values": {"warning": 200}}).status_code == 422
    monkeypatch.setattr(settings, "ALLOW_DB_SWITCH", False)
    assert client.post("/api/simulation/criteria", json={"values": {}}).status_code == 403
