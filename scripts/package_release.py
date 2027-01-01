"""Build allowlisted Multi-Source Intelligence Dashboard archives, inspect them independently, and publish verified commits."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from release_policy import (
    OPTIONAL_FILES,
    PRODUCT_FILES,
    PRODUCT_TREES,
    admitted,
    prohibited,
)

ROOT = Path(__file__).resolve().parents[1]
PRODUCT_NAME = "gridlens"
PRODUCT_TITLE = "Multi-Source Intelligence Dashboard"
ARCHIVE_ROOT = "GridLens"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def version(root=ROOT):
    match = re.search(
        r'^version\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"',
        (root / "backend/pyproject.toml").read_text(),
        re.M,
    )
    if not match:
        raise SystemExit("A numeric backend product version is required.")
    return match.group(1)


def versions(root=ROOT):
    product = version(root)
    for name in ("frontend/package.json", "frontend/package-lock.json"):
        path = root / name
        if path.is_file():
            metadata = json.loads(path.read_text())
            values = [metadata["version"]]
            if name.endswith("package-lock.json"):
                values.append(metadata["packages"][""]["version"])
            if any(v != product for v in values):
                raise SystemExit("Inconsistent product versions: " + name)
    if (root / "frontend/package.json").is_file():
        from release_version import read_versions

        try:
            read_versions(root)
        except (ValueError, KeyError) as error:
            raise SystemExit(str(error)) from error
    runtime = re.search(
        r"^PUBLISHER_VERSION\s*=\s*['\"]([^'\"]+)['\"]",
        (root / "powerfactory/outage_assessment/version.py").read_text(),
        re.M,
    )
    return product, runtime.group(1) if runtime else "unknown"


def files(root=ROOT):
    """Directories never broaden the policy: every child must pass its extension and deny rules."""
    root = root.resolve()
    found = {}
    for entry in (*PRODUCT_FILES, *sorted(OPTIONAL_FILES)):
        path = root / entry
        if entry == "LICENSE" and not path.exists() and (root / "LICENSE.md").is_file():
            path = root / "LICENSE.md"
        if path.is_file():
            found[entry] = path
    for entry in PRODUCT_TREES:
        for path in (root / entry).rglob("*"):
            relative = path.relative_to(root).as_posix()
            if path.is_file() and admitted(relative):
                found[relative] = path
    for relative, path in sorted(found.items()):
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise SystemExit("Symlinks are not release inputs: " + relative)
        if not admitted(relative):
            raise SystemExit("Release policy rejects: " + relative)
        yield path, Path(relative)


def git_output(root, *args):
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def repository_policy(root):
    from check_repository_policy import violations

    found = violations(root)
    if found:
        raise SystemExit(
            "Git index contains local instructions/notes: " + ", ".join(found)
        )


def backend_python(root):
    return root / (
        "backend/.venv/Scripts/python.exe"
        if os.name == "nt"
        else "backend/.venv/bin/python"
    )


def source_state(root):
    selected = {
        relative.as_posix(): path
        for path, relative in files(root)
        if not relative.as_posix().startswith("frontend/dist/")
    }
    for folder in ("frontend/src", "powerfactory", "scripts"):
        for path in (root / folder).rglob("*"):
            if (
                path.is_file()
                and path.suffix in {".py", ".tsx", ".ts", ".css", ".ps1", ".cmd", ".sh", ".command"}
                and "__pycache__" not in path.parts
            ):
                selected[path.relative_to(root).as_posix()] = path
    for name in (
        "frontend/package.json",
        "frontend/package-lock.json",
        "frontend/vite.config.ts",
        "frontend/index.html",
    ):
        if (root / name).is_file():
            selected[name] = root / name
    return {name: sha256(path) for name, path in sorted(selected.items())}


def run_quality(root=ROOT):
    repository_policy(root)
    before = source_state(root)
    interpreter = backend_python(root)
    if not interpreter.is_file():
        raise SystemExit(
            "Backend environment missing. Create backend/.venv and install backend[dev] with backend/constraints.txt."
        )
    npm = "npm.cmd" if os.name == "nt" else "npm"
    checks = [
        (
            [
                str(interpreter),
                "-m",
                "ruff",
                "check",
                "--config",
                "pyproject.toml",
                "app",
                "tests",
                "../scripts",
                "../powerfactory",
            ],
            root / "backend",
        ),
        ([str(interpreter), "-m", "pytest", "-q"], root / "backend"),
        ([npm, "run", "check"], root / "frontend"),
        ([str(interpreter), "scripts/smoke_production.py"], root),
    ]
    for command, cwd in checks:
        print("+", " ".join(command), flush=True)
        subprocess.run(command, cwd=cwd, check=True)
    if before != source_state(root):
        raise SystemExit(
            "Product sources changed during quality checks. Retry after the edits finish."
        )
    return before


def third_party_notices(root):
    """Ship the installed license texts for the production frontend dependency closure."""
    lock = root / "frontend/package-lock.json"
    if not lock.exists():
        return "No frontend dependency inventory supplied.\n"
    output = [
        "Multi-Source Intelligence Dashboard frontend dependency notices",
        "Generated from frontend/package-lock.json.",
        "",
    ]
    for name, metadata in sorted(
        json.loads(lock.read_text()).get("packages", {}).items()
    ):
        if not name or metadata.get("dev"):
            continue
        output.extend(
            [
                "=" * 72,
                name.split("node_modules/")[-1]
                + " "
                + metadata.get("version", "unknown"),
                "License metadata: " + str(metadata.get("license", "not specified")),
            ]
        )
        directory = root / "frontend" / name
        licenses = (
            sorted(
                p
                for p in directory.iterdir()
                if p.is_file()
                and p.name.lower().startswith(
                    ("license", "licence", "copying", "notice")
                )
            )
            if directory.is_dir()
            else []
        )
        for path in licenses:
            if path.is_symlink():
                raise SystemExit("License symlink rejected: " + name + "/" + path.name)
            output.extend(
                [path.name, path.read_text(encoding="utf-8", errors="replace")]
            )
        if not licenses:
            output.append(
                "No separate license text in the installed package. Consult the package license metadata before distribution."
            )
        output.append("")
    return "\n".join(output) + "\n"


def _inspect(archive):
    names = set()
    for info in archive.infolist():
        if info.filename.endswith("/"):
            raise SystemExit(
                "Directory entries are not part of the product inventory: "
                + info.filename
            )
        prefix = ARCHIVE_ROOT + "/"
        if not info.filename.startswith(prefix):
            raise SystemExit("Unexpected archive root: " + info.filename)
        name = info.filename[len(prefix) :]
        if name in names or prohibited(name) or not admitted(name, offline=True):
            raise SystemExit("Forbidden or duplicate ZIP entry: " + name)
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise SystemExit("ZIP symlink rejected: " + name)
        names.add(name)
    required = set(PRODUCT_FILES) | {
        "backend/app/main.py",
        "frontend/dist/index.html",
        "release-info.json",
        "THIRD_PARTY_NOTICES.txt",
    }
    if required - names:
        raise SystemExit(
            "Release package is incomplete: " + ", ".join(sorted(required - names))
        )
    return names


def validate_package(root, zip_path, manifest_path=None):
    """Inspect before extraction; compare the actual bytes to the external manifest."""
    with zipfile.ZipFile(zip_path) as archive:
        names = _inspect(archive)
        if archive.testzip():
            raise SystemExit("Corrupt release ZIP.")
        if manifest_path:
            manifest = json.loads(Path(manifest_path).read_text())
            if manifest["sha256"] != sha256(zip_path):
                raise SystemExit("Release ZIP checksum differs from manifest.")
            expected = {f["path"]: f for f in manifest["files"]}
            if set(expected) != names or len(expected) != manifest["file_count"]:
                raise SystemExit("Manifest inventory differs from archive.")
            for name in names:
                data = archive.read(ARCHIVE_ROOT + "/" + name)
                if (
                    len(data) != expected[name]["size"]
                    or hashlib.sha256(data).hexdigest() != expected[name]["sha256"]
                ):
                    raise SystemExit("Manifest content mismatch: " + name)
        html = archive.read(ARCHIVE_ROOT + "/frontend/dist/index.html").decode()
        for asset in re.findall(r'(?:src|href)=["\']/?(assets/[^"\']+)["\']', html):
            if "frontend/dist/" + asset not in names:
                raise SystemExit("Frontend build references a missing asset: " + asset)
    return len(names)


def verify_extracted_runtime(zip_path, interpreter):
    """Load the unpacked application with the installed runtime, outside the development tree."""
    with tempfile.TemporaryDirectory(prefix="gridlens-release-smoke-") as folder:
        with zipfile.ZipFile(zip_path) as archive:
            _inspect(archive)
            archive.extractall(folder)
        base = Path(folder) / ARCHIVE_ROOT
        code = """import sys
from pathlib import Path
root=Path(sys.argv[1]); sys.path[:0]=[str(root/'backend'),str(root/'powerfactory'),str(root/'scripts')]
import app.main, appconfig, dashboard_launcher, first_run
assert Path(app.main.__file__).resolve().is_relative_to(root.resolve())
from fastapi.testclient import TestClient
with TestClient(app.main.app,base_url='http://127.0.0.1',client=('127.0.0.1',50000)) as client:
    response=client.get('/')
    assert response.status_code==200 and 'assets/' in response.text
    assert client.get('/api/health/ready').status_code==200
print('Unpacked runtime import, SPA and readiness passed.')
"""
        env = dict(
            os.environ,
            PYTHONPATH="",
            PYTHONNOUSERSITE="1",
            ANALYSIS_DB_PATH=str(Path(folder) / "smoke.sqlite3"),
        )
        subprocess.run(
            [str(interpreter.absolute()), "-c", code, str(base)],
            cwd=folder,
            env=env,
            check=True,
        )


def wheelhouse(root=ROOT, out_dir=None):
    target = Path(out_dir or root / "release") / "wheelhouse"
    target.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "download",
            "--dest",
            str(target),
            "--platform",
            "win_amd64",
            "--python-version",
            "3.12",
            "--only-binary=:all:",
            "-c",
            str(root / "backend/constraints.txt"),
            str(root / "backend"),
            "PyQt6>=6.7,<7",
        ],
        check=True,
    )
    return target


def build(
    root=ROOT,
    out_dir=None,
    force=False,
    *,
    candidate=False,
    offline_dir=None,
    verified=False,
    quality_source=None,
    notices_text=None,
):
    if not (root / "frontend/dist/index.html").is_file():
        raise SystemExit("frontend/dist is missing. Build it first.")
    product, publisher = versions(root)
    if verified and (quality_source is None or quality_source != source_state(root)):
        raise SystemExit(
            "Verified build needs unchanged product sources from quality checks."
        )
    required_missing = [p for p in PRODUCT_FILES if not (root / p).is_file()]
    if required_missing:
        raise SystemExit("Missing release inputs: " + ", ".join(required_missing))
    if root == ROOT:
        repository_policy(root)
    out = Path(out_dir or root / "release")
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{PRODUCT_NAME}-v{product}" + ("-candidate" if candidate else "")
    paths = [out / (stem + suffix) for suffix in (".zip", ".sha256", ".manifest.json")]
    if any(p.exists() for p in paths) and not force:
        raise SystemExit(
            "Release artifacts already exist. Refusing to overwrite: " + stem
        )
    commit = git_output(root, "rev-parse", "HEAD")
    dirty = git_output(root, "status", "--porcelain") not in ("", "unknown")
    inputs = list(files(root))
    before = {relative.as_posix(): sha256(path) for path, relative in inputs}
    # Stage the exact input bytes before generating a ZIP, so parallel edits cannot silently mix versions.
    with tempfile.TemporaryDirectory(prefix=".gridlens-package-", dir=out) as directory:
        stage = Path(directory)
        for source, relative in inputs:
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
            if sha256(target) != before[relative.as_posix()]:
                raise SystemExit(
                    "Source changed while packaging: " + relative.as_posix()
                )
        (stage / "THIRD_PARTY_NOTICES.txt").write_text(
            third_party_notices(root) if notices_text is None else notices_text,
            encoding="utf-8",
        )
        epoch = os.environ.get("SOURCE_DATE_EPOCH") or git_output(
            root, "show", "-s", "--format=%ct", "HEAD"
        )
        epoch = int(epoch) if str(epoch).isdigit() else 0
        info = {
            "product_version": product,
            "powerfactory_runtime_version": publisher,
            "git_commit": commit,
            "dirty": dirty,
            "status": "local-candidate"
            if candidate or not verified
            else "verified-local-build",
            "quality_checks_passed": verified,
            "project_license_present": any(
                (root / name).is_file() and (root / name).stat().st_size > 0
                for name in ("LICENSE", "LICENSE.md", "LICENSE.txt")
            ),
            "quality_source_sha256": hashlib.sha256(
                json.dumps(quality_source, sort_keys=True).encode()
            ).hexdigest()
            if quality_source is not None
            else None,
            "source_epoch_utc": datetime.fromtimestamp(epoch, timezone.utc).isoformat(),
            "dependency_mode": "offline-wheels" if offline_dir else "online-setup",
            "source_inventory_sha256": hashlib.sha256(
                json.dumps(before, sort_keys=True).encode()
            ).hexdigest(),
        }
        (stage / "release-info.json").write_text(json.dumps(info, indent=2) + "\n")
        if offline_dir:
            (stage / "wheelhouse").mkdir()
            for source in Path(offline_dir).iterdir():
                if source.is_file():
                    if source.is_symlink() or source.suffix != ".whl":
                        raise SystemExit(
                            "Wheelhouse must contain wheels only: " + source.name
                        )
                    shutil.copyfile(source, stage / "wheelhouse" / source.name)
        archive_path = stage / (stem + ".zip")
        inventory = []
        with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(stage.rglob("*")):
                if not path.is_file() or path == archive_path:
                    continue
                relative = path.relative_to(stage).as_posix()
                if not admitted(relative, offline=bool(offline_dir)):
                    raise SystemExit("Unexpected staged file: " + relative)
                data = path.read_bytes()
                entry = zipfile.ZipInfo(
                    ARCHIVE_ROOT + "/" + relative, date_time=(1980, 1, 1, 0, 0, 0)
                )
                entry.compress_type = zipfile.ZIP_DEFLATED
                # Unix permissions, so that the macOS start script can be run right after unzipping.
                entry.create_system = 3
                entry.external_attr = (0o100755 if relative.endswith(".command") else 0o100644) << 16
                archive.writestr(entry, data)
                inventory.append(
                    {
                        "path": relative,
                        "size": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                )
        digest = sha256(archive_path)
        manifest = {
            **info,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "product": PRODUCT_TITLE,
            "product_name": PRODUCT_NAME,
            "git": {
                "commit": commit,
                "branch": git_output(root, "rev-parse", "--abbrev-ref", "HEAD"),
                "dirty": dirty,
            },
            "sha256": digest,
            "file_count": len(inventory),
            "files": inventory,
        }
        manifest_temp = stage / (stem + ".manifest.json")
        manifest_temp.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        )
        validate_package(root, archive_path, manifest_temp)
        if verified:
            verify_extracted_runtime(archive_path, backend_python(root))
        if any(not p.exists() or sha256(p) != before[r.as_posix()] for p, r in inputs):
            raise SystemExit(
                "Source changed during packaging. Retry after the edits finish."
            )
        if verified and quality_source != source_state(root):
            raise SystemExit("Product sources changed after quality checks.")
        if before != {
            r.as_posix(): sha256(p) for p, r in files(root)
        } or commit != git_output(root, "rev-parse", "HEAD"):
            raise SystemExit("Source inventory changed during packaging.")
        # Failed builds leave no final ZIP. Published names are assigned only after all validation succeeds.
        checksum_temp = stage / (stem + ".sha256")
        checksum_temp.write_text(f"{digest}  {paths[0].name}\n", encoding="ascii")
        for source, destination in zip(
            (archive_path, checksum_temp, manifest_temp), paths
        ):
            os.replace(source, destination)
    for path in paths:
        print(path)
    return paths[0]


def publish(root=ROOT, target=None, *, skip_existing=False):
    repository_policy(root)
    product, _ = versions(root)
    if git_output(root, "status", "--porcelain") != "":
        raise SystemExit("Publishing requires a clean, committed worktree.")
    archive = Path(target or root / "release" / f"{PRODUCT_NAME}-v{product}.zip")
    manifest_path = archive.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text())
    if (
        manifest.get("dirty")
        or not manifest.get("quality_checks_passed")
        or manifest.get("status") != "verified-local-build"
    ):
        raise SystemExit(
            "Unverified candidates or dirty snapshots cannot be published."
        )
    if (
        manifest["git"]["commit"] != git_output(root, "rev-parse", "HEAD")
        or manifest["product_version"] != product
    ):
        raise SystemExit("Artifacts belong to a different commit/version.")
    validate_package(root, archive, manifest_path)
    if not archive.with_suffix(".sha256").is_file() or archive.with_suffix(
        ".sha256"
    ).read_text().split()[0] != sha256(archive):
        raise SystemExit("Missing or mismatched checksum file.")
    example_archive = archive.parent / "ieee39-example.zip"
    example_checksum = archive.parent / "ieee39-example.sha256"
    if example_archive.is_file() != example_checksum.is_file():
        raise SystemExit("IEEE example archive and checksum must be published together.")
    example_assets = []
    if example_archive.is_file():
        checksum_parts = example_checksum.read_text(encoding="ascii").split()
        if (
            len(checksum_parts) != 2
            or checksum_parts[0] != sha256(example_archive)
            or checksum_parts[1] != example_archive.name
        ):
            raise SystemExit("Missing or mismatched IEEE example checksum.")
        example_assets = [str(example_archive), str(example_checksum)]
    tag = "v" + product
    head = git_output(root, "rev-parse", "HEAD")
    subprocess.run(["gh", "auth", "status"], cwd=root, check=True)
    existing = subprocess.run(
        [
            "gh",
            "api",
            "repos/{owner}/{repo}/releases",
            "--paginate",
            "--jq",
            f'.[] | select(.tag_name == "{tag}")',
        ],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    if existing.stdout.strip():
        published = json.loads(existing.stdout)
        if skip_existing and not published["draft"]:
            message = (
                f"{tag} is already published: {published['html_url']}. "
                "Existing assets are unchanged. Bump the product version for a new release."
            )
            print(message)
            if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
                with Path(summary).open("a", encoding="utf-8") as stream:
                    stream.write(message + "\n")
            return
        raise SystemExit("GitHub Release already exists. Refusing to overwrite.")
    tag_commit = git_output(root, "rev-list", "-n", "1", tag)
    if tag_commit not in ("unknown", head):
        raise SystemExit("Version tag belongs to a different commit.")
    if tag_commit == "unknown":
        subprocess.run(
            [
                "gh",
                "api",
                "repos/{owner}/{repo}/git/refs",
                "-f",
                f"ref=refs/tags/{tag}",
                "-f",
                f"sha={head}",
            ],
            cwd=root,
            check=True,
        )
    command = [
        "gh",
        "release",
        "create",
        tag,
        str(archive),
        str(archive.with_suffix(".sha256")),
        str(manifest_path),
        *example_assets,
        "--verify-tag",
        "--title",
        f"{PRODUCT_TITLE} v{product}",
    ]
    notes = root / "RELEASE_NOTES.md"
    if notes.is_file():
        command.extend(["--notes-file", str(notes)])
    else:
        command.extend(
            [
                "--generate-notes",
                "--notes",
                f"Download {archive.name} for the application. GitHub source archives contain the development repository.",
            ]
        )
    subprocess.run(command, cwd=root, check=True)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(
                f"Published **{tag}** with runtime ZIP, checksum and inventory.\n"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    for flag in (
        "validate",
        "build",
        "publish",
        "build-publish",
        "candidate",
        "inventory",
    ):
        action.add_argument("--" + flag, action="store_true")
    parser.add_argument("--wheelhouse", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()
    if args.skip_existing and not args.publish:
        parser.error("--skip-existing requires --publish")
    if args.inventory:
        versions(ROOT)
        repository_policy(ROOT)
        print("\n".join(str(relative) for _, relative in files(ROOT)))
        return
    if args.publish:
        publish(ROOT, skip_existing=args.skip_existing)
        return
    if args.build_publish and git_output(ROOT, "status", "--porcelain") != "":
        raise SystemExit(
            "Build & Publish requires a clean committed worktree before building."
        )
    quality_source = None
    if not args.candidate:
        quality_source = run_quality(ROOT)
    else:
        print(
            "Local candidate: quality checks are not asserted; publication is disabled."
        )
    if args.validate:
        versions(ROOT)
        print(
            "Version and quality checks passed. Use --build to verify the actual archive."
        )
        return
    offline = wheelhouse(ROOT, args.out_dir) if args.wheelhouse else None
    target = build(
        ROOT,
        args.out_dir,
        args.force,
        candidate=args.candidate,
        offline_dir=offline,
        verified=not args.candidate,
        quality_source=quality_source,
    )
    if args.build_publish:
        publish(ROOT, target)


if __name__ == "__main__":
    main()
