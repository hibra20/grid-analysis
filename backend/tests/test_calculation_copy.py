"""powerfactory/outage_assessment is the unchanged calculation package of GridLensAssessment, shipped and usable alone."""

import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'powerfactory'))
sys.path.insert(0, str(ROOT / 'scripts'))

import gridlens_runtime as gl
import sync_calculation
from app.simulation import gridlens_store as raw
from app.simulation.store import ScenarioStore
from outage_assessment.runtime.dashboard import DashboardProblem, EXPORTER, database_target, export_to_dashboard
from release_policy import admitted
from tests.test_gridlens_dashboard import listed_warnings, native  # noqa: F401  (native is a fixture)
from tests.test_shared_equipment import begin_earlier_file


def test_the_copy_is_unchanged_since_it_was_taken_over():
    recorded = json.loads(sync_calculation.MANIFEST.read_text(encoding='utf-8'))
    assert sync_calculation.describe(sync_calculation.COPY) == recorded, \
        'Never edit the copy: change GridLensAssessment and run scripts/sync_calculation.py'
    assert recorded['version'] == gl.PUBLISHER_VERSION


def test_every_file_of_the_copy_is_shipped():
    names = ['powerfactory/outage_assessment/' + name for name in sync_calculation.package_files(sync_calculation.COPY)]
    assert names and all(admitted(name) for name in names)


def test_a_changed_or_added_file_is_noticed(tmp_path, capsys):
    source = tmp_path / 'outage-assessment/outage_assessment'
    sync_calculation.synchronise(sync_calculation.COPY, source, tmp_path / 'manifest.json')
    assert sync_calculation.main(['--check', '--source', str(tmp_path)]) == 0
    (source / 'version.py').write_text("PUBLISHER_VERSION = '99.0.0'\n")
    (source / 'new.py').write_text('')
    assert sync_calculation.main(['--check', '--source', str(tmp_path)]) == 1
    told = capsys.readouterr().out
    assert '99.0.0' in told and 'new.py' in told and '2 file(s)' in told


def test_every_name_of_the_runtime_that_the_dashboard_uses_exists():
    used = set()
    for file in (ROOT / 'powerfactory').glob('*.py'):
        used |= set(re.findall(r'\bengine\.([A-Za-z_]\w*)', file.read_text(encoding='utf-8')))
    assert used and not [name for name in sorted(used) if not hasattr(gl, name)]


def test_the_import_needs_no_package_that_powerfactory_lacks():
    """Inside PowerFactory only pyarrow is certain: DuckDB and numpy load when results are read, not when they are stored."""
    code = ("import sys; sys.path[:0] = {!r}; import gridlens_dashboard, export_results; "
            "print(sorted({{'duckdb', 'numpy', 'fastapi', 'uvicorn'}} & set(sys.modules)))")
    result = subprocess.run([sys.executable, '-c', code.format([str(ROOT / 'backend'), str(ROOT / 'powerfactory')])],
                            capture_output=True, text=True)
    assert result.stdout.strip() == '[]', result.stdout + result.stderr


def exported(found, folder=ROOT, database=''):
    """The results of `found` handed over as Outage Assessment does it, with the places chosen in its case manager."""
    request = dict(found['request'], dashboard_folder=str(folder), dashboard_database=str(database))
    return export_to_dashboard(dict(found, request=request), found['logger'])


@pytest.fixture
def modules_as_before(monkeypatch):
    """The export loads the modules of this project anew; the other tests keep theirs. Compiled packages such as pyarrow
    stay loaded, as they do in PowerFactory: a second copy in one process crashes."""
    monkeypatch.setattr(sys, 'path', list(sys.path))
    modules = dict(sys.modules)
    yield
    for name in set(sys.modules) - set(modules):
        if str(getattr(sys.modules[name], '__file__', None) or '').startswith(tuple(
                str(ROOT / folder) for folder in ('backend/app', 'powerfactory', 'scripts'))):
            del sys.modules[name]
    sys.modules.update(modules)


def test_a_chosen_database_is_created_and_takes_a_second_study(native, monkeypatch, tmp_path, modules_as_before):
    app, own = native
    monkeypatch.setenv('OA_DATABASE', str(own))
    chosen = tmp_path / 'new folder' / 'winter.sqlite3'
    assert database_target(str(ROOT), '')[0] == str(own)
    assert database_target(str(ROOT), str(chosen)) == (
        str(chosen), 'New database, created by the first export together with its folder.')
    for number, studies in enumerate(('1 study', '2 studies')):
        assert gl.execute_outage_assessment(app, lambda found: exported(found, database=chosen))
        beside = sorted(path.name for path in chosen.parent.iterdir())
        assert database_target(str(ROOT), str(chosen))[1] == \
            'Existing database, {}. This run is added as a new one.'.format(studies)
        assert sorted(path.name for path in chosen.parent.iterdir()) == beside, 'looking creates no files'
    assert not own.exists()
    with closing(ScenarioStore(chosen)) as store:
        assessments = raw.assessments(store.db)
    assert len(assessments) == 2
    stamp = assessments[0]['native_run_id']
    assert 'already in it' in database_target(str(ROOT), str(chosen), stamp)[1]
    told = ''.join(''.join(line.split()) for line in app.messages)
    assert ('-Database' if sys.platform == 'win32' else '--db') in told, 'the log names the command that opens this file'


def test_a_database_still_being_written_is_read_with_its_latest_study(tmp_path, modules_as_before):
    path = tmp_path / 'open.sqlite3'
    with closing(ScenarioStore(path)) as store:
        with store.db:
            store.db.execute("INSERT INTO assessments(id,native_run_id,project,study_case,engine_version,created_at,settings,"
                             "configuration,mode) VALUES('a','261230-101500','P','S','1','now','{}','{}','calculated')")
        assert Path(str(path) + '-wal').stat().st_size
        assert database_target(str(ROOT), str(path))[1].startswith('Existing database, 1 study.')


@pytest.mark.parametrize('earlier', [False, True])
def test_a_database_is_described_in_a_python_that_does_not_know_the_backend(tmp_path, earlier):
    """The case manager looks into the file before anything of this project is loaded; the tests always know `app`."""
    path = tmp_path / 'results.sqlite3'
    if earlier:
        begin_earlier_file(path)
    else:
        ScenarioStore(path).close()
    code = ("import sys; sys.path.insert(0, {!r}); from outage_assessment.runtime.dashboard import database_target; "
            "print(database_target({!r}, {!r})[1])")
    # -S: without the installed packages, among which the backend itself can be.
    result = subprocess.run([sys.executable, '-S', '-c', code.format(str(ROOT / 'powerfactory'), str(ROOT), str(path))],
                            capture_output=True, text=True, cwd=tmp_path)
    assert result.stdout.startswith('Existing database, 0 studies.'), result.stdout + result.stderr


@pytest.mark.parametrize('content', [b'no database at all, only text' * 10, None])
def test_a_file_of_something_else_is_refused_and_unchanged(tmp_path, modules_as_before, content):
    path = tmp_path / 'other.sqlite3'
    if content:
        path.write_bytes(content)
    else:
        with closing(sqlite3.connect(path)) as db:
            db.execute('CREATE TABLE notes(text)')
            db.commit()
    before = path.read_bytes()
    with pytest.raises(DashboardProblem, match='cannot be used'):
        database_target(str(ROOT), str(path))
    assert path.read_bytes() == before and [item.name for item in tmp_path.iterdir()] == ['other.sqlite3']


@pytest.mark.parametrize('disk_free', [True, False])
def test_outage_assessment_stores_its_results_here_and_goes_on(native, monkeypatch, modules_as_before, disk_free):
    app, path = native
    monkeypatch.setenv('OA_DATABASE', str(path))
    if not disk_free:
        monkeypatch.setattr('shutil.disk_usage', lambda _folder: type('Usage', (), {'free': 1e6})())
    running = sys.modules['outage_assessment.app.run']
    assert (ROOT / EXPORTER).is_file()
    stored = gl.execute_outage_assessment(app, exported)
    assert sys.modules['outage_assessment.app.run'] is running, 'the running calculation is not loaded anew'
    assert stored is disk_free
    if not disk_free:
        assert any('Not enough free space' in line for line in listed_warnings(app)) and not path.exists()
        return
    assert any(str(path) in ''.join(line.split()) for line in app.messages)
    with closing(ScenarioStore(path)) as store:
        [assessment] = raw.assessments(store.db)
        assert assessment['status'] == 'complete' and len(store.overview()['scenarios']) == 1
