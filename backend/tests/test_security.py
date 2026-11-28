"""Local connection, browser-origin and spreadsheet export boundaries."""

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.core.csv import spreadsheet_cell
from app.simulation import settings
from app.simulation.store import ScenarioStore


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    path = tmp_path / "security.sqlite3"
    ScenarioStore(str(path)).close()
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(path))


@pytest.mark.parametrize("host", ["rebind.invalid", "192.168.1.10", "localhost.attacker.invalid"])
def test_foreign_hosts_cannot_read_or_write(host):
    with TestClient(app, base_url="http://" + host) as client:
        assert client.get("/api/simulation/database").status_code == 403
        assert client.post("/api/simulation/criteria/1/activate").status_code == 403


def test_remote_peer_is_denied_even_with_a_spoofed_loopback_host():
    with TestClient(app, client=("192.168.1.10", 50000)) as client:
        assert client.get("/api/health").status_code == 403


@pytest.mark.parametrize("headers", [
    {"Origin": "https://foreign.invalid"},
    {"Origin": "null"},
    {"Sec-Fetch-Site": "cross-site"},
])
def test_foreign_browser_requests_are_denied_before_route_execution(headers):
    with TestClient(app) as client:
        assert client.get("/api/health", headers=headers).status_code == 403
        assert client.post("/api/simulation/criteria/1/activate", headers=headers).status_code == 403


def test_local_health_and_frontend_origin_are_allowed_and_page_has_csp():
    with TestClient(app) as client:
        response = client.get("/api/health", headers={"Origin": "http://127.0.0.1:5186"})
        assert response.status_code == 200
        assert "script-src 'self'" in response.headers["content-security-policy"]
        assert "connect-src 'self'" in response.headers["content-security-policy"]


@pytest.mark.parametrize("value", ["=SUM(A1)", "+1", "-cmd", "@SUM(A1)", " \t=1", "\ttext"])
def test_spreadsheet_formula_text_is_neutralized(value):
    assert spreadsheet_cell(value) == "'" + value


def test_spreadsheet_numbers_and_plain_text_stay_unchanged():
    assert spreadsheet_cell(-12.5) == -12.5
    assert spreadsheet_cell("Line 1") == "Line 1"
