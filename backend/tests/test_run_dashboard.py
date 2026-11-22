"""scripts/run_dashboard.py: without --db the dashboard opens its database dialog instead of asking for a path."""

import importlib.util
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("run_dashboard_starter", ROOT / "scripts/run_dashboard.py")
starter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(starter)


class _Process:
    def wait(self, timeout=None):
        return 0

    def poll(self):
        return 0


def _capture(monkeypatch):
    seen = {}

    def launch(database, port=0, open_browser=True):
        seen["database"] = Path(database)
        seen["tables"] = {r[0] for r in sqlite3.connect(database).execute("SELECT name FROM sqlite_master")}
        return {"url": "http://127.0.0.1:1", "process": _Process(), "log": "x"}

    monkeypatch.setattr(starter, "launch_dashboard", launch)
    monkeypatch.setattr(starter, "open_browser_nonblocking", lambda url: seen.setdefault("browser", url))
    return seen


def test_without_db_a_temporary_empty_store_is_served_and_the_dialog_opens(monkeypatch, capsys, tmp_path):
    seen = _capture(monkeypatch)
    assert starter.main([]) == 0
    assert seen["browser"] == "http://127.0.0.1:1/?openDatabase=1"
    assert seen["database"].name == "empty.sqlite3" and "pf_scenarios" in seen["tables"]
    # The session store lives in a temporary folder that is gone again, never in the user's data directory.
    assert not seen["database"].exists()
    assert "openDatabase=1" in capsys.readouterr().out


def test_with_db_the_checked_database_is_served_without_the_dialog(monkeypatch, tmp_path):
    from app.simulation.store import ScenarioStore

    database = tmp_path / "results.sqlite3"
    ScenarioStore(str(database)).close()
    seen = _capture(monkeypatch)
    assert starter.main(["--db", str(database), "--no-browser"]) == 0
    assert seen["database"] == database.resolve() and "browser" not in seen
