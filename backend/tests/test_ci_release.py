"""Commit, artifact and run identity checks for the cross-platform release handoff."""

import hashlib
import json
from pathlib import Path
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import ci_release
import package_release as release
from release_policy import PRODUCT_FILES


@pytest.fixture
def handoff(tmp_path, monkeypatch):
    root = tmp_path / "repository"
    for name in PRODUCT_FILES:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture")
    (root / "backend/pyproject.toml").write_text('[project]\nversion = "1.2.3"\n')
    (root / "powerfactory/outage_assessment/version.py").write_text(
        "PUBLISHER_VERSION='8.2.0'\n"
    )
    (root / "backend/app").mkdir(parents=True)
    (root / "backend/app/main.py").write_text("APP=True\n")
    folder = tmp_path / "handoff"
    (folder / "frontend/dist").mkdir(parents=True)
    (folder / "frontend/dist/index.html").write_text("<html>production</html>")
    notices = b"Dependency license terms\n"
    (folder / "THIRD_PARTY_NOTICES.txt").write_bytes(notices)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_SHA", "a" * 40)
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_REF_TYPE", "branch")
    monkeypatch.setattr(
        release,
        "git_output",
        lambda root, *args: "" if args[0] == "status" else "a" * 40,
    )
    proof = {
        "schema": 1,
        "commit": "a" * 40,
        "product_version": "1.2.3",
        "run_id": "123",
        "quality_checks_passed": True,
        "quality_source_sha256": ci_release.fingerprint(release.source_state(root)),
        "frontend": ci_release.frontend_inventory(folder / "frontend/dist"),
        "notices_sha256": hashlib.sha256(notices).hexdigest(),
    }
    (folder / "quality.json").write_text(json.dumps(proof))
    return root, folder


def test_same_run_and_commit_accepts_verified_handoff(handoff):
    root, folder = handoff
    source, notices = ci_release.check_handoff(root, folder)
    assert source == release.source_state(root)
    assert notices == "Dependency license terms\n"


@pytest.mark.parametrize(
    "field,value",
    [
        ("commit", "b" * 40),
        ("run_id", "other"),
        ("product_version", "9.9.9"),
        ("quality_checks_passed", False),
        ("schema", 0),
    ],
)
def test_handoff_cannot_be_reused_for_another_run_or_commit(handoff, field, value):
    root, folder = handoff
    target = folder / "quality.json"
    proof = json.loads(target.read_text())
    proof[field] = value
    target.write_text(json.dumps(proof))
    with pytest.raises(SystemExit, match="different commit"):
        ci_release.check_handoff(root, folder)


def test_modified_frontend_is_not_packaged_as_the_tested_build(handoff):
    root, folder = handoff
    (folder / "frontend/dist/index.html").write_text("modified")
    with pytest.raises(SystemExit, match="Frontend artifact differs"):
        ci_release.check_handoff(root, folder)


def test_modified_source_is_not_packaged_under_earlier_quality_result(handoff):
    root, folder = handoff
    (root / "backend/app/main.py").write_text("APP=False\n")
    with pytest.raises(SystemExit, match="Product sources differ"):
        ci_release.check_handoff(root, folder)


def test_modified_dependency_notices_are_rejected(handoff):
    root, folder = handoff
    (folder / "THIRD_PARTY_NOTICES.txt").write_text("changed")
    with pytest.raises(SystemExit, match="notices differ"):
        ci_release.check_handoff(root, folder)


def test_no_documentation_can_hide_inside_frontend_artifact(handoff):
    _, folder = handoff
    (folder / "frontend/dist/README.md").write_text("Internal notes")
    with pytest.raises(SystemExit, match="Unexpected frontend artifact"):
        ci_release.frontend_inventory(folder / "frontend/dist")


def test_tag_version_and_checked_out_commit_must_match(handoff, monkeypatch):
    root, _ = handoff
    monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
    monkeypatch.setenv("GITHUB_REF_NAME", "v9.9.9")
    with pytest.raises(SystemExit, match="Version tag"):
        ci_release.check_context(root)
    monkeypatch.setenv("GITHUB_REF_NAME", "v1.2.3")
    assert ci_release.check_context(root) == ("a" * 40, "1.2.3")
    monkeypatch.setenv("GITHUB_SHA", "b" * 40)
    with pytest.raises(SystemExit, match="commit differ"):
        ci_release.check_context(root)
