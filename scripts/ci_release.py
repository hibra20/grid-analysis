"""Carry a commit-bound Linux quality result into Windows packaging."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil

import package_release as release
from release_policy import admitted


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def check_context(root):
    if os.getenv("GITHUB_ACTIONS") != "true":
        raise SystemExit("This handoff is available inside GitHub Actions only.")
    commit = release.git_output(root, "rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or commit != os.getenv("GITHUB_SHA"):
        raise SystemExit("Checkout and GitHub Actions commit differ.")
    if release.git_output(root, "status", "--porcelain") != "":
        raise SystemExit("CI packaging requires an unchanged checkout.")
    product, _ = release.versions(root)
    if (
        os.getenv("GITHUB_REF_TYPE") == "tag"
        and os.getenv("GITHUB_REF_NAME") != "v" + product
    ):
        raise SystemExit(
            "Version tag must match the backend and frontend product version."
        )
    return commit, product


def frontend_inventory(directory):
    found = {}
    for path in directory.rglob("*"):
        if path.is_file():
            relative = path.relative_to(directory).as_posix()
            if path.is_symlink() or not admitted("frontend/dist/" + relative):
                raise SystemExit("Unexpected frontend artifact: " + relative)
            found[relative] = release.sha256(path)
    if "index.html" not in found:
        raise SystemExit("Frontend production artifact is missing index.html.")
    return dict(sorted(found.items()))


def prepare(root, output):
    commit, product = check_context(root)
    source = release.run_quality(root)
    if check_context(root) != (commit, product):
        raise SystemExit("CI source changed during quality checks.")
    if output.exists():
        raise SystemExit("CI handoff output already exists.")
    (output / "frontend").mkdir(parents=True)
    shutil.copytree(root / "frontend/dist", output / "frontend/dist")
    notices = release.third_party_notices(root)
    (output / "THIRD_PARTY_NOTICES.txt").write_text(notices, encoding="utf-8")
    proof = {
        "schema": 1,
        "commit": commit,
        "product_version": product,
        "run_id": os.environ["GITHUB_RUN_ID"],
        "quality_source_sha256": fingerprint(source),
        "quality_checks_passed": True,
        "frontend": frontend_inventory(output / "frontend/dist"),
        "notices_sha256": hashlib.sha256(notices.encode()).hexdigest(),
    }
    (output / "quality.json").write_text(json.dumps(proof, indent=2) + "\n")
    print("Quality and frontend artifact prepared for commit " + commit)


def check_handoff(root, folder):
    commit, product = check_context(root)
    proof = json.loads((folder / "quality.json").read_text())
    if (
        proof.get("schema") != 1
        or proof.get("commit") != commit
        or proof.get("product_version") != product
        or proof.get("run_id") != os.environ.get("GITHUB_RUN_ID")
        or proof.get("quality_checks_passed") is not True
    ):
        raise SystemExit(
            "Quality artifact belongs to a different commit, run or version."
        )
    source = release.source_state(root)
    if proof.get("quality_source_sha256") != fingerprint(source):
        raise SystemExit("Product sources differ from the tested source inventory.")
    if proof.get("frontend") != frontend_inventory(folder / "frontend/dist"):
        raise SystemExit("Frontend artifact differs from the tested inventory.")
    notices = (folder / "THIRD_PARTY_NOTICES.txt").read_bytes()
    if hashlib.sha256(notices).hexdigest() != proof.get("notices_sha256"):
        raise SystemExit("Dependency notices differ from the quality artifact.")
    return source, notices.decode("utf-8")


def package(root, folder):
    release.repository_policy(root)
    source, notices = check_handoff(root, folder)
    target = root / "frontend/dist"
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(folder / "frontend/dist", target)
    archive = release.build(
        root, verified=True, quality_source=source, notices_text=notices
    )
    print("Windows package verified:", archive)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "package", "check"))
    parser.add_argument("--handoff", type=Path, default=Path("release/ci-input"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.action == "prepare":
        prepare(root, args.handoff)
    elif args.action == "package":
        package(root, args.handoff)
    else:
        check_handoff(root, args.handoff)


if __name__ == "__main__":
    main()
