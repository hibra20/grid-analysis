"""Looking at existing results without PowerFactory: the launcher behind scripts/start-dashboard.ps1."""

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import appconfig
import dashboard_launcher


@pytest.fixture
def launcher(monkeypatch, tmp_path):
    """The command line with the server start replaced by a record of how it was asked for."""
    calls = {}
    config = {'database': tmp_path / 'configured.sqlite3', 'host': '127.0.0.1', 'port': 8765, 'production': False}
    monkeypatch.setattr(appconfig, 'load', lambda root: config)

    def start(database, **options):
        calls.update(database=Path(database), **options)
        return {'handle': True}

    def wait(handle, open_browser=True):
        calls['open_browser'] = open_browser
        return {'url': 'http://127.0.0.1:8765', 'reused': False, 'notes': ['Port 8765 is in use.']}

    monkeypatch.setattr(dashboard_launcher, 'start_dashboard', start)
    monkeypatch.setattr(dashboard_launcher, 'wait_for_dashboard', wait)
    return calls


def test_serves_the_configured_database_opens_the_browser_and_reuses_a_running_server(launcher, tmp_path, capsys):
    assert dashboard_launcher.main([]) == 0
    assert launcher['database'] == tmp_path / 'configured.sqlite3'
    assert (launcher['port'], launcher['reuse'], launcher['open_browser']) == (8765, True, True)
    shown = capsys.readouterr().out
    assert 'http://127.0.0.1:8765' in shown and 'Port 8765 is in use.' in shown


def test_database_port_and_browser_can_be_chosen(launcher, tmp_path):
    other = tmp_path / 'other.sqlite3'
    assert dashboard_launcher.main(['--db', str(other), '--port', '9001', '--no-browser']) == 0
    assert (launcher['database'], launcher['port'], launcher['open_browser']) == (other, 9001, False)


def test_a_missing_database_is_reported_and_never_created(monkeypatch, tmp_path, capsys):
    missing = tmp_path / 'absent.sqlite3'
    monkeypatch.setattr(dashboard_launcher, 'validate_installation', lambda root, python=None: Path(sys.executable))
    assert dashboard_launcher.main(['--db', str(missing), '--no-browser']) == 1
    assert 'does not exist' in capsys.readouterr().err
    assert not missing.exists()
