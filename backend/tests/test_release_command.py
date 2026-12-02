"""Release orchestration uses explicit publication and preserves recoverable Git state."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import release
from release_version import read_versions


def git(root, *args):
    return subprocess.check_output(['git', *args], cwd=root, text=True, stderr=subprocess.PIPE).strip()


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / 'product with spaces'
    root.mkdir()
    (root / 'backend').mkdir()
    (root / 'frontend').mkdir()
    (root / 'backend/pyproject.toml').write_text('[project]\nname = "gridlens-backend"\nversion = "1.2.3"\n')
    (root / 'backend/uv.lock').write_text('version = 1\n[[package]]\nname = "gridlens-backend"\nversion = "1.2.3"\n')
    (root / 'frontend/package.json').write_text(json.dumps({'version': '1.2.3'}))
    (root / 'frontend/package-lock.json').write_text(json.dumps({'version': '1.2.3', 'packages': {'': {'version': '1.2.3'}}}))
    git(root, 'init', '-b', 'main')
    git(root, 'config', 'user.name', 'Release Test')
    git(root, 'config', 'user.email', 'release@example.invalid')
    git(root, 'add', '--', *release.VERSION_FILES)
    git(root, 'commit', '-m', 'Initial product')
    remote = tmp_path / 'remote.git'
    git(tmp_path, 'init', '--bare', str(remote))
    git(root, 'remote', 'add', 'origin', str(remote))
    return root, remote


def test_default_is_a_plan_without_git_or_version_changes(repository, monkeypatch):
    root, remote = repository
    head = git(root, 'rev-parse', 'HEAD')
    monkeypatch.setattr(release, 'run_quality', lambda _: pytest.fail('A preview must not run checks.'))
    assert release.release(root) == '1.2.4'
    assert read_versions(root) == '1.2.3'
    assert git(root, 'rev-parse', 'HEAD') == head
    assert not git(root, 'status', '--porcelain')
    assert not git(root, 'ls-remote', str(remote))


def test_publish_checks_then_commits_four_version_files_and_pushes_tag(repository, monkeypatch):
    root, remote = repository
    checked = []
    monkeypatch.setattr(release, 'run_quality', lambda path: checked.append(read_versions(path)))
    assert release.release(root, 'patch', True) == '1.2.4'
    assert checked == ['1.2.3']
    assert read_versions(root) == '1.2.4'
    assert set(git(root, 'diff-tree', '--no-commit-id', '--name-only', '-r', 'HEAD').splitlines()) == set(release.VERSION_FILES)
    assert not git(root, 'status', '--porcelain')
    head = git(root, 'rev-parse', 'HEAD')
    assert git(remote, 'rev-parse', 'refs/heads/main') == head
    assert git(remote, 'rev-parse', 'v1.2.4^{}') == head
    assert git(root, 'cat-file', '-t', 'refs/tags/v1.2.4') == 'tag'


@pytest.mark.parametrize('state', ['modified', 'staged', 'untracked', 'branch'])
def test_uncommitted_work_or_another_branch_blocks_publication(repository, monkeypatch, state):
    root, remote = repository
    if state == 'branch':
        git(root, 'switch', '-c', 'feature')
    elif state == 'untracked':
        (root / 'new.py').write_text('value = 1\n')
    else:
        (root / 'frontend/package.json').write_text(json.dumps({'version': '1.2.3', 'private': True}))
        if state == 'staged':
            git(root, 'add', 'frontend/package.json')
    monkeypatch.setattr(release, 'run_quality', lambda _: pytest.fail('Preflight must stop first.'))
    with pytest.raises(ValueError):
        release.release(root, publish=True)
    assert read_versions(root) == '1.2.3'
    assert not git(root, 'tag')
    assert not git(root, 'ls-remote', str(remote))


@pytest.mark.parametrize('location', ['local', 'remote'])
def test_existing_release_tags_are_never_overwritten(repository, monkeypatch, location):
    root, _ = repository
    git(root, 'tag', 'v1.2.4')
    if location == 'remote':
        git(root, 'push', 'origin', 'refs/tags/v1.2.4')
        git(root, 'tag', '-d', 'v1.2.4')
    monkeypatch.setattr(release, 'run_quality', lambda _: pytest.fail('Tag collision must stop first.'))
    with pytest.raises(ValueError, match='existiert bereits'):
        release.release(root, publish=True)
    assert read_versions(root) == '1.2.3'


def test_failed_quality_checks_leave_version_and_git_untouched(repository, monkeypatch):
    root, remote = repository
    head = git(root, 'rev-parse', 'HEAD')

    def failed(_):
        raise subprocess.CalledProcessError(1, ['quality-check'])

    monkeypatch.setattr(release, 'run_quality', failed)
    with pytest.raises(subprocess.CalledProcessError):
        release.release(root, publish=True)
    assert read_versions(root) == '1.2.3'
    assert git(root, 'rev-parse', 'HEAD') == head
    assert not git(root, 'status', '--porcelain')
    assert not git(root, 'ls-remote', str(remote))


def test_failed_push_keeps_local_release_and_prints_retry_command(repository, monkeypatch, capsys):
    root, remote = repository
    monkeypatch.setattr(release, 'run_quality', lambda _: None)
    original = subprocess.run

    def fail_push(command, *args, **kwargs):
        if command[:3] == ['git', 'push', '--atomic']:
            raise subprocess.CalledProcessError(1, command)
        return original(command, *args, **kwargs)

    monkeypatch.setattr(release.subprocess, 'run', fail_push)
    with pytest.raises(subprocess.CalledProcessError):
        release.release(root, publish=True)
    assert read_versions(root) == '1.2.4'
    assert git(root, 'rev-parse', 'v1.2.4^{}') == git(root, 'rev-parse', 'HEAD')
    assert not git(root, 'ls-remote', str(remote))
    error = capsys.readouterr().err
    assert 'git push --atomic origin HEAD:refs/heads/main refs/tags/v1.2.4:refs/tags/v1.2.4' in error
    assert 'nicht erneut mit patch ausführen' in error
