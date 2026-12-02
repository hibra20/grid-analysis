"""Product version updates preserve dependency versions and reject inconsistent inputs."""

import json
from pathlib import Path
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from release_version import bump, read_versions


@pytest.fixture
def product_versions(tmp_path):
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend").mkdir()
    (tmp_path / "backend/pyproject.toml").write_text('[project]\nname = "gridlens-backend"\nversion = "1.2.3"\n')
    (tmp_path / "backend/uv.lock").write_text('version = 1\n[[package]]\nname = "dependency"\nversion = "1.2.3"\n[[package]]\nname = "gridlens-backend"\nversion = "1.2.3"\n')
    (tmp_path / "frontend/package.json").write_text(json.dumps({"name":"gridlens-dashboard","version":"1.2.3"}))
    (tmp_path / "frontend/package-lock.json").write_text(json.dumps({"version":"1.2.3","packages":{"":{"version":"1.2.3"},"node_modules/dependency":{"version":"1.2.3"}}}))
    return tmp_path


@pytest.mark.parametrize("part,expected", [("patch","1.2.4"),("minor","1.3.0"),("major","2.0.0")])
def test_bump_synchronizes_product_without_changing_dependencies(product_versions, part, expected):
    assert bump(product_versions, part) == ("1.2.3", expected)
    assert read_versions(product_versions) == expected
    assert 'name = "dependency"\nversion = "1.2.3"' in (product_versions / "backend/uv.lock").read_text()
    lock=json.loads((product_versions / "frontend/package-lock.json").read_text())
    assert lock["packages"]["node_modules/dependency"]["version"]=="1.2.3"


def test_mismatched_metadata_is_not_partially_rewritten(product_versions):
    path=product_versions / "frontend/package.json"
    path.write_text('{"version":"9.0.0"}')
    before={p:p.read_bytes() for p in product_versions.rglob('*') if p.is_file()}
    with pytest.raises(ValueError,match="versions differ"):
        bump(product_versions,"patch")
    assert before=={p:p.read_bytes() for p in before}


@pytest.mark.parametrize("target", ["1.2.3","1.0.0","01.3.0","v2.0.0","2.0.0-dev"])
def test_version_must_advance_to_a_numeric_release(product_versions,target):
    with pytest.raises(ValueError,match="greater"):
        bump(product_versions,target=target)
    assert read_versions(product_versions)=="1.2.3"
