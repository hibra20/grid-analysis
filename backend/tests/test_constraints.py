"""backend/constraints.txt: the tested version of every package, read by plain pip."""

from importlib import metadata
from pathlib import Path
import re
import sys
import tomllib

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import package_release
import release_policy


def project():
    return tomllib.loads((ROOT / 'backend/pyproject.toml').read_text(encoding='utf-8'))['project']


def pinned():
    text = (ROOT / 'backend/constraints.txt').read_text(encoding='utf-8')
    return {canonicalize_name(name): version
            for name, version in re.findall(r'^([A-Za-z0-9_.-]+)==([^\s;]+)', text, re.M)}


def declared():
    extras = project()['optional-dependencies'].values()
    return [Requirement(text) for text in [*project()['dependencies'], *(item for extra in extras for item in extra)]]


def test_every_declared_dependency_is_pinned_within_its_range():
    versions = pinned()
    for requirement in declared():
        assert versions.get(canonicalize_name(requirement.name)) is not None, requirement.name
        assert versions[canonicalize_name(requirement.name)] in requirement.specifier, requirement.name


def test_everything_the_installed_dependencies_need_is_pinned():
    pending, seen = declared(), set()
    while pending:
        requirement = pending.pop()
        key = (canonicalize_name(requirement.name), frozenset(requirement.extras))
        if key in seen:
            continue
        seen.add(key)
        try:
            needed = metadata.requires(requirement.name) or []
        except metadata.PackageNotFoundError:
            continue  # not installed here, such as the desktop extra
        for item in map(Requirement, needed):
            if not item.marker or any(item.marker.evaluate({'extra': extra}) for extra in requirement.extras or {''}):
                pending.append(item)
    assert {name for name, _ in seen} - set(pinned()) == set()


def test_the_release_ships_the_constraints():
    assert 'backend/constraints.txt' in release_policy.PRODUCT_FILES
    assert release_policy.admitted('backend/constraints.txt')


def test_the_offline_wheels_are_the_locked_versions(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(package_release.subprocess, 'run', lambda command, **options: commands.append(command))
    package_release.wheelhouse(ROOT, tmp_path)
    command = commands[0]
    assert command[command.index('-c') + 1] == str(ROOT / 'backend/constraints.txt')


@pytest.mark.parametrize('name', sorted(name for name in release_policy.PRODUCT_FILES
                                        if name.endswith(('.ps1', '.cmd', '.command'))))
def test_shipped_scripts_neither_download_nor_run_uv(name):
    text = (ROOT / name).read_text(encoding='utf-8-sig')
    text = text.replace("Join-Path $Tools 'uv'", '')  # removing the download of an earlier setup is allowed
    assert not re.findall(r'(?i)\buv\b|astral', text)


def test_every_3_14_patch_release_can_install_the_backend():
    allowed = SpecifierSet(project()['requires-python'])
    assert all(allowed.contains(version) for version in ('3.12.0', '3.13.9', '3.14.0', '3.14.6'))
    assert not allowed.contains('3.11.9') and not allowed.contains('3.15.0')


def test_install_hints_name_only_extras_that_exist():
    paths = [ROOT / 'README.md', *(ROOT / 'docs').glob('*.md'), *(ROOT / 'scripts').glob('*'),
             *(ROOT / 'frontend/src').rglob('*.tsx')]
    hinted = {extra for path in paths if path.is_file()
              for extra in re.findall(r'backend\[([a-z]+)\]', path.read_text(encoding='utf-8', errors='ignore'))}
    assert hinted <= set(project()['optional-dependencies'])
