"""Folder listing behind the "Open SQLite" file browser."""

import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.simulation import files, settings
from app.simulation.store import ScenarioStore

URL = "/api/simulation/database/files"


@pytest.fixture
def tree(tmp_path, monkeypatch):
    root = tmp_path / "root"
    (root / "projects").mkdir(parents=True)
    (root / "Archive").mkdir()
    (root / ".secret").mkdir()
    for name in ("b.sqlite3", "A.db", "notes.txt", ".hidden.sqlite3"):
        (root / name).write_bytes(b"1234")
    database = root / "projects" / "open.sqlite3"
    ScenarioStore(str(database)).close()
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(database))
    monkeypatch.setattr(settings, "ALLOW_DB_SWITCH", True)
    return root


def names(listing):
    return [entry["name"] for entry in listing["entries"]]


def test_folders_come_first_then_database_files_without_hidden_entries(tree):
    with TestClient(app) as client:
        listing = client.get(URL, params={"path": str(tree)}).json()
    assert names(listing) == ["Archive", "projects", "A.db", "b.sqlite3"]
    assert [entry["kind"] for entry in listing["entries"]] == ["folder", "folder", "file", "file"]
    file = listing["entries"][-1]
    assert file["path"] == str(tree / "b.sqlite3") and file["size"] == 4 and file["modified"] > 0
    assert listing["path"] == str(tree) and listing["parent"] == str(tree.parent) and listing["selected"] is None


def test_all_files_and_hidden_entries_on_request(tree):
    with TestClient(app) as client:
        everything = client.get(URL, params={"path": str(tree), "all_files": 1, "hidden": 1}).json()
    assert {"notes.txt", ".hidden.sqlite3", ".secret"} <= set(names(everything))


def test_without_a_path_the_folder_of_the_open_database_is_shown(tree):
    with TestClient(app) as client:
        listing = client.get(URL).json()
    assert listing["path"] == str(tree / "projects") and names(listing) == ["open.sqlite3"]
    places = {place["label"]: place["path"] for place in listing["places"]}
    assert places["Current database folder"] == str(tree / "projects")
    assert places["Home"] == str(Path.home())


def test_a_file_path_opens_its_folder_with_the_file_selected(tree):
    with TestClient(app) as client:
        listing = client.get(URL, params={"path": str(tree / "b.sqlite3")}).json()
    assert listing["path"] == str(tree) and listing["selected"] == str(tree / "b.sqlite3")


def test_breadcrumbs_lead_from_the_root_to_the_folder(tree):
    with TestClient(app) as client:
        crumbs = client.get(URL, params={"path": str(tree / "projects")}).json()["crumbs"]
    assert crumbs[0]["path"] == tree.anchor
    assert [crumb["name"] for crumb in crumbs[-2:]] == ["root", "projects"]
    assert crumbs[-1]["path"] == str(tree / "projects")


def test_the_file_system_root_has_no_parent(tree):
    assert files.listing(tree.anchor)["parent"] is None


@pytest.mark.parametrize("path, status", [("relative/folder", 422), ("/does/not/exist/anywhere", 404)])
def test_unusable_paths_are_explained(tree, path, status):
    with TestClient(app) as client:
        response = client.get(URL, params={"path": path})
    assert response.status_code == status and response.json()["detail"]


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs a folder the user cannot read")
def test_a_folder_without_permission_is_reported_not_shown_as_empty(tree):
    locked = tree / "locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        with TestClient(app) as client:
            assert client.get(URL, params={"path": str(locked)}).status_code == 403
    finally:
        locked.chmod(0o700)


def test_listing_is_disabled_where_switching_the_database_is(tree, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_DB_SWITCH", False)
    with TestClient(app) as client:
        assert client.get(URL, params={"path": str(tree)}).status_code == 403


def test_foreign_sites_cannot_list_folders(tree):
    with TestClient(app) as client:
        assert client.get(URL, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
