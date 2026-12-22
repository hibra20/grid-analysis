"""Looking at existing results without PowerFactory: the launcher behind scripts/start-dashboard.ps1."""

from pathlib import Path
import json
import os
import shutil
import subprocess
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
    (tmp_path / 'configured.sqlite3').touch()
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


def test_without_a_database_at_the_configured_place_the_user_chooses_one(launcher, tmp_path, monkeypatch, capsys):
    import run_dashboard
    (tmp_path / 'configured.sqlite3').unlink()
    asked = []
    monkeypatch.setattr(run_dashboard, 'main', lambda argv: asked.append(argv) or 0)
    assert dashboard_launcher.main(['--no-browser']) == 0
    assert asked == [['--port', '8765', '--no-browser']]
    assert 'database' not in launcher and str(tmp_path / 'configured.sqlite3') in capsys.readouterr().out


@pytest.mark.parametrize('stored', [
    'C:\\Old\\GridLens\\backend\\data\\outage-assessment.sqlite3',
    '/old/gridlens/backend/data/outage-assessment.sqlite3',
])
def test_the_default_database_follows_a_moved_or_copied_project_folder(tmp_path, monkeypatch, stored):
    monkeypatch.delenv('OA_DATABASE', raising=False)
    (tmp_path / appconfig.CONFIG_NAME).write_text(json.dumps({'database': stored}))
    assert appconfig.load(tmp_path)['database'] == tmp_path / 'backend/data/outage-assessment.sqlite3'


def test_a_database_the_user_chose_elsewhere_is_kept(tmp_path, monkeypatch):
    monkeypatch.delenv('OA_DATABASE', raising=False)
    chosen = tmp_path / 'results' / 'outages.sqlite3'
    (tmp_path / appconfig.CONFIG_NAME).write_text(json.dumps({'database': str(chosen)}))
    assert appconfig.load(tmp_path)['database'] == chosen


# ---- scripts/setup.command and start-dashboard.command (macOS, release package) ----------------

STUB = r"""#!/bin/sh
version=@VERSION@
case "$1" in
  -c) [ "$version" = 3.12 ]; exit ;;
  -m)
    if [ "$2" = venv ]; then
      for target; do :; done
      mkdir -p "$target/bin"
      sed "s/^version=.*/version=$version/" "$0" > "$target/bin/python"
      chmod +x "$target/bin/python"
    fi
    echo "$version $*" >> "$LOG" ;;
  *) echo "$version run $*" >> "$LOG" ;;
esac
"""


def stub(path, version):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(STUB.replace('@VERSION@', version))
    path.chmod(0o755)


@pytest.fixture
def package(tmp_path):
    """An unpacked release and a PATH whose Pythons only record how they were called."""
    if os.name == 'nt':
        pytest.skip('POSIX shell script')
    root = tmp_path / 'GridLens'
    (root / 'scripts').mkdir(parents=True)
    (root / 'backend').mkdir()
    (root / 'backend/constraints.txt').write_text('locked 1')
    (root / 'backend/pyproject.toml').write_text('version 1')
    (root / 'release-info.json').write_text('{}')
    for name in ('setup.command', 'start-dashboard.command'):
        shutil.copy(ROOT / 'scripts' / name, root / 'scripts')
    bin_dir, log = tmp_path / 'bin', tmp_path / 'log'

    def start(*args, script='start-dashboard.command'):
        result = subprocess.run(['/bin/sh', str(root / 'scripts' / script), *args],
                                env={'PATH': f'{bin_dir}:/usr/bin:/bin', 'HOME': str(tmp_path), 'LOG': str(log)},
                                capture_output=True, text=True, timeout=30)
        calls = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return result, calls

    return root, bin_dir, start


def test_the_release_uses_python_3_12_even_when_a_newer_one_is_installed(package):
    root, bin_dir, start = package
    for name, version in (('python3', '3.14'), ('python3.14', '3.14'), ('python3.12', '3.12')):
        stub(bin_dir / name, version)
    result, calls = start('--port', '9001')
    assert result.returncode == 0, result.stderr
    assert [call.split()[0] for call in calls] == ['3.12'] * 3
    assert calls[0].startswith('3.12 -m venv') and calls[1].startswith('3.12 -m pip install')
    assert calls[2].endswith('scripts/serve.py --port 9001')
    assert f'-c {root}/backend/constraints.txt' in calls[1]


def test_an_environment_with_another_python_is_rebuilt(package):
    root, bin_dir, start = package
    stub(bin_dir / 'python3.12', '3.12')
    stub(root / 'backend/.venv/bin/python', '3.14')
    result, calls = start()
    assert result.returncode == 0, result.stderr
    assert calls[0].startswith('3.12 -m venv --clear')
    assert not any(call.startswith('3.14') for call in calls)


def test_a_second_start_installs_nothing_until_the_dependencies_change(package):
    root, bin_dir, start = package
    stub(bin_dir / 'python3.12', '3.12')
    assert start()[0].returncode == 0
    result, calls = start()
    assert result.returncode == 0 and len(calls) == 1 and calls[0].endswith('scripts/serve.py')
    (root / 'backend/constraints.txt').write_text('locked 2')
    assert any(' -m pip install ' in call for call in start()[1])
    (root / 'backend/pyproject.toml').write_text('version 2')
    assert any(' -m pip install ' in call for call in start()[1])


def test_without_python_3_12_it_says_what_to_install(package):
    root, bin_dir, start = package
    stub(bin_dir / 'python3', '3.14')
    result, calls = start()
    assert result.returncode != 0 and 'Python 3.12' in result.stderr
    assert calls == [] and not (root / 'backend/.venv').exists()


def test_setup_creates_the_environment_on_this_computer_without_starting_the_dashboard(package):
    root, bin_dir, start = package
    stub(bin_dir / 'python3.12', '3.12')
    assert not (root / 'backend/.venv').exists()
    result, calls = start(script='setup.command')
    assert result.returncode == 0, result.stderr
    assert [call.split()[1:3] for call in calls] == [['-m', 'venv'], ['-m', 'pip']]
    assert (root / 'backend/.venv/bin/python').exists()


def test_the_developer_environment_is_installed_once_and_again_when_dependencies_change(package):
    root, bin_dir, start = package
    shutil.copy(ROOT / 'scripts/dev_env.sh', root / 'scripts')
    stub(bin_dir / 'python3.12', '3.12')
    result, calls = start(script='dev_env.sh')
    assert result.returncode == 0, result.stderr
    assert calls[0].startswith('3.12 -m venv')
    assert f'-m pip install -q -c {root}/backend/constraints.txt -e {root}/backend[dev]' in calls[-1]
    result, calls = start(script='dev_env.sh')
    assert result.returncode == 0 and not any(' install ' in call for call in calls)
    (root / 'backend/constraints.txt').write_text('locked 2')
    assert any(' -m pip install ' in call for call in start(script='dev_env.sh')[1])
