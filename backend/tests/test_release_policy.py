"""Release inventory, archive integrity and Git-index boundary regressions."""

import json
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import package_release as release
from release_policy import PRODUCT_FILES, admitted, instruction_path
from check_repository_policy import violations


@pytest.fixture
def product(tmp_path):
    root = tmp_path / "source"
    for name in PRODUCT_FILES:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("Product fixture\n")
    (root / "backend/pyproject.toml").write_text('[project]\nversion = "1.2.3"\n')
    (root / "powerfactory/outage_assessment/version.py").write_text(
        "PUBLISHER_VERSION='8.2.0'\n"
    )
    for name, text in {
        "backend/app/main.py": "APP=True\n",
        "backend/app/analysis/migrations/002.sql": "SELECT 1;\n",
        "frontend/dist/index.html": '<html><script src="/assets/app.js"></script></html>',
        "frontend/dist/assets/app.js": 'console.log("application");',
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


@pytest.mark.parametrize(
    "path",
    [
        "custom-charts.md",
        "RELEASE.md",
        "ERRORs.md",
        "ISSUEs.md",
        "RELEASE_OPEN_ITEMS.md",
        ".agents/local/SKILL.md",
        ".codex/config.toml",
        ".claude/settings.json",
        "skills/a.py",
        "prompts/task.md",
        "docs/superpowers/specs/design.md",
        "AGENTS.md",
        "nested/CLAUDE.md",
        "nested/SKILL.md",
        "frontend/dist/assets/system-prompt.txt",
        "PROMPT.md",
    ],
)
def test_instruction_files_cannot_enter_git_policy_or_archive(path):
    assert instruction_path(path)
    assert not admitted(path)


@pytest.mark.parametrize(
    "path",
    [
        "backend/app/.env",
        "backend/app/private.key",
        "backend/app/results.sqlite3",
        "backend/app/tests/test_x.py",
        "frontend/dist/source.js.map",
        "frontend/dist/data.zip",
        "powerfactory/SOURCE.md",
        "frontend/src/App.tsx",
        ".git/config",
        "../backend/app/main.py",
    ],
)
def test_nonproduct_paths_are_not_admitted(path):
    assert not admitted(path)


def test_candidate_manifest_matches_actual_zip_and_retains_migrations(
    product, tmp_path
):
    for name in (
        "powerfactory/SKILL.md",
        "powerfactory/extra.py",
        "backend/app/system-prompt.py",
        "frontend/dist/task-prompt.txt",
        "frontend/dist/source.js.map",
    ):
        path = product / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("local instruction")
    archive = release.build(product, tmp_path / "out", candidate=True)
    manifest = archive.with_suffix(".manifest.json")
    assert archive.name == "gridlens-v1.2.3-candidate.zip"
    metadata = json.loads(manifest.read_text())
    assert metadata["status"] == "local-candidate"
    assert not metadata["quality_checks_passed"]
    assert (
        release.validate_package(product, archive, manifest) == metadata["file_count"]
    )
    names = {f["path"] for f in metadata["files"]}
    assert "backend/app/analysis/migrations/002.sql" in names
    assert "powerfactory/extra.py" not in names
    assert all(
        "prompt" not in name.lower() and "skill" not in name.lower() for name in names
    )
    assert archive.with_suffix(".sha256").read_text().split()[0] == release.sha256(
        archive
    )
    with pytest.raises(SystemExit, match="already exist"):
        release.build(product, tmp_path / "out", candidate=True)


def test_missing_required_file_leaves_no_final_zip(product, tmp_path):
    (product / "powerfactory/first_run.py").unlink()
    with pytest.raises(SystemExit, match="Missing release inputs"):
        release.build(product, tmp_path / "out")
    assert not list((tmp_path / "out").glob("*.zip"))


def test_symlink_input_is_refused(product, tmp_path):
    target = tmp_path / "private"
    target.write_text("private")
    (product / "backend/app/linked.py").symlink_to(target)
    with pytest.raises(SystemExit, match="Symlinks"):
        release.build(product, tmp_path / "out")


def test_manifest_tampering_is_detected(product, tmp_path):
    archive = release.build(product, tmp_path / "out", candidate=True)
    path = archive.with_suffix(".manifest.json")
    meta = json.loads(path.read_text())
    meta["files"][0]["sha256"] = "0" * 64
    path.write_text(json.dumps(meta))
    with pytest.raises(SystemExit, match="content mismatch"):
        release.validate_package(product, archive, path)


@pytest.mark.parametrize(
    "entry",
    [
        "GridLens/../private.py",
        "GridLens/backend/app/prompt.md",
        "Other/main.py",
        "GridLens/.git/config",
    ],
)
def test_untrusted_zip_paths_are_rejected_before_extraction(product, tmp_path, entry):
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr(entry, "payload")
    with pytest.raises(SystemExit):
        release.validate_package(product, archive)


def test_wheels_are_inside_archive_only_when_explicitly_selected(product, tmp_path):
    wheelhouse = tmp_path / "wheels"
    wheelhouse.mkdir()
    (wheelhouse / "sample-1-py3-none-any.whl").write_bytes(b"wheel fixture")
    archive = release.build(
        product, tmp_path / "out", candidate=True, offline_dir=wheelhouse
    )
    with zipfile.ZipFile(archive) as handle:
        assert "GridLens/wheelhouse/sample-1-py3-none-any.whl" in handle.namelist()


def test_index_guard_detects_forced_instructions_but_allows_engineering_docs(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name in (
        "docs/RELEASE.md",
        "docs/CUSTOM_CHARTS.md",
        "docs/TODOs.md",
        "AGENTS.md",
        "skills/example/SKILL.md",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture")
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    assert sorted(violations(tmp_path)) == ["AGENTS.md", "skills/example/SKILL.md"]


def test_changed_source_aborts_before_final_artifacts(product, tmp_path, monkeypatch):
    original = release.third_party_notices

    def change(root):
        (root / "backend/app/main.py").write_text("APP=False\n")
        return original(root)

    monkeypatch.setattr(release, "third_party_notices", change)
    with pytest.raises(SystemExit, match="Source changed"):
        release.build(product, tmp_path / "out", candidate=True)
    assert not list((tmp_path / "out").glob("*.zip"))


def test_unverified_candidate_cannot_trigger_remote_publish(
    product, tmp_path, monkeypatch
):
    archive = release.build(product, tmp_path / "out", candidate=True)
    monkeypatch.setattr(release, "repository_policy", lambda root: None)
    monkeypatch.setattr(
        release, "git_output", lambda root, *args: "" if args[0] == "status" else "abc"
    )
    with pytest.raises(SystemExit, match="license|candidates|snapshots"):
        release.publish(product, archive)


@pytest.fixture
def publication(product, tmp_path, monkeypatch):
    head = "a" * 40
    monkeypatch.setattr(release, "repository_policy", lambda root: None)
    monkeypatch.setattr(
        release,
        "git_output",
        lambda root, *args: (
            "" if args[0] == "status" else "unknown" if args[0] == "rev-list" else head
        ),
    )
    monkeypatch.setattr(release, "verify_extracted_runtime", lambda *args: None)
    archive = release.build(
        product,
        tmp_path / "out",
        verified=True,
        quality_source=release.source_state(product),
    )
    calls = []
    state = {"existing": "", "fail_lookup": False}

    def run(command, **kwargs):
        calls.append(command)
        if command[:3] == ["gh", "api", "repos/{owner}/{repo}/releases"]:
            if state["fail_lookup"]:
                raise subprocess.CalledProcessError(1, command)
            return subprocess.CompletedProcess(command, 0, stdout=state["existing"])
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(release.subprocess, "run", run)
    return product, archive, calls, state


def test_new_release_tags_the_tested_commit_using_github_token(publication):
    root, archive, calls, _ = publication
    release.publish(root, archive, skip_existing=True)
    assert [
        "gh",
        "api",
        "repos/{owner}/{repo}/git/refs",
        "-f",
        "ref=refs/tags/v1.2.3",
        "-f",
        "sha=" + "a" * 40,
    ] in calls
    create = next(
        command for command in calls if command[:3] == ["gh", "release", "create"]
    )
    assert create[3:7] == [
        "v1.2.3",
        str(archive),
        str(archive.with_suffix(".sha256")),
        str(archive.with_suffix(".manifest.json")),
    ]
    assert "--verify-tag" in create
    assert all(command[0] == "gh" for command in calls)


def test_new_release_includes_the_checked_ieee_example(publication):
    root, archive, calls, _ = publication
    example = archive.parent / "ieee39-example.zip"
    example.write_bytes(b"IEEE test data")
    checksum = archive.parent / "ieee39-example.sha256"
    checksum.write_text(f"{release.sha256(example)}  {example.name}\n", encoding="ascii")

    release.publish(root, archive, skip_existing=True)

    create = next(
        command for command in calls if command[:3] == ["gh", "release", "create"]
    )
    assert str(example) in create
    assert str(checksum) in create


def test_release_rejects_an_ieee_example_with_a_bad_checksum(publication):
    root, archive, calls, _ = publication
    example = archive.parent / "ieee39-example.zip"
    example.write_bytes(b"IEEE test data")
    (archive.parent / "ieee39-example.sha256").write_text(
        f"{'0' * 64}  {example.name}\n", encoding="ascii"
    )

    with pytest.raises(SystemExit, match="IEEE example checksum"):
        release.publish(root, archive, skip_existing=True)
    assert calls == []


def test_existing_version_is_reported_without_any_remote_write(
    publication, tmp_path, monkeypatch
):
    root, archive, calls, state = publication
    state["existing"] = json.dumps(
        {"draft": False, "html_url": "https://example.test/v1.2.3"}
    )
    summary = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    release.publish(root, archive, skip_existing=True)
    assert len(calls) == 2
    assert "already published" in summary.read_text()
    assert "Bump the product version" in summary.read_text()


@pytest.mark.parametrize("draft,skip_existing", [(True, True), (False, False)])
def test_existing_release_is_never_overwritten(publication, draft, skip_existing):
    root, archive, calls, state = publication
    state["existing"] = json.dumps(
        {"draft": draft, "html_url": "https://example.test/release"}
    )
    with pytest.raises(SystemExit, match="Refusing to overwrite"):
        release.publish(root, archive, skip_existing=skip_existing)
    assert len(calls) == 2


def test_remote_lookup_error_aborts_before_creating_tag(publication):
    root, archive, calls, state = publication
    state["fail_lookup"] = True
    with pytest.raises(subprocess.CalledProcessError):
        release.publish(root, archive, skip_existing=True)
    assert len(calls) == 2


def test_unreleased_tag_at_another_commit_cannot_be_published(publication, monkeypatch):
    root, archive, calls, _ = publication
    original = release.git_output
    monkeypatch.setattr(
        release,
        "git_output",
        lambda root, *args: (
            "b" * 40 if args[0] == "rev-list" else original(root, *args)
        ),
    )
    with pytest.raises(SystemExit, match="different commit"):
        release.publish(root, archive, skip_existing=True)
    assert len(calls) == 2


def test_same_inputs_produce_identical_zip_bytes(product, tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1735689600")
    first = release.build(product, tmp_path / "a", candidate=True)
    second = release.build(product, tmp_path / "b", candidate=True)
    assert release.sha256(first) == release.sha256(second)


def test_all_documentation_is_excluded_from_runtime_archive(product, tmp_path):
    for name in (
        "README.md",
        "RELEASE_NOTES.md",
        "BACKEND_DATA_CONTRACT.md",
        "LICENSE_NOTICES.md",
        "docs/USER_GUIDE.md",
        "docs/database-graph.html",
        "docs/data-contract/schema.sql",
        "frontend/dist/docs/index.html",
        "frontend/dist/README.txt",
        "backend/app/readme.md",
    ):
        path = product / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("Development documentation")
    archive = release.build(product, tmp_path / "out", candidate=True)
    with zipfile.ZipFile(archive) as handle:
        names = handle.namelist()
        assert not any("/docs/" in name or name.endswith(".md") for name in names)
        assert not any(
            "README" in name
            or "RELEASE_NOTES" in name
            or "BACKEND_DATA_CONTRACT" in name
            for name in names
        )
        assert "GridLens/THIRD_PARTY_NOTICES.txt" in names


def test_markdown_project_license_is_packaged_as_license_text(product, tmp_path):
    (product / "LICENSE.md").write_text("Project license terms")
    archive = release.build(product, tmp_path / "out", candidate=True)
    with zipfile.ZipFile(archive) as handle:
        assert handle.read("GridLens/LICENSE") == b"Project license terms"
        assert not any(name.endswith(".md") for name in handle.namelist())
