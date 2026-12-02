"""Check or advance the product version across Python and frontend metadata."""

import argparse
import json
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.compile(r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)")


def read_versions(root=ROOT):
    project = tomllib.loads((root / "backend/pyproject.toml").read_text())
    lock = tomllib.loads((root / "backend/uv.lock").read_text())
    backend = project["project"]
    own = [item for item in lock["package"] if item["name"] == backend["name"]]
    if len(own) != 1:
        raise ValueError("The Python lockfile must contain the product exactly once.")
    package = json.loads((root / "frontend/package.json").read_text())
    npm_lock = json.loads((root / "frontend/package-lock.json").read_text())
    versions = {
        "backend/pyproject.toml": backend["version"],
        "backend/uv.lock": own[0]["version"],
        "frontend/package.json": package["version"],
        "frontend/package-lock.json": npm_lock["version"],
        "frontend/package-lock.json packages root": npm_lock["packages"][""]["version"],
    }
    if len(set(versions.values())) != 1 or not VERSION.fullmatch(backend["version"]):
        raise ValueError("Product versions differ or are invalid: " + json.dumps(versions))
    return backend["version"]


def next_version(current, part=None, target=None):
    numbers = list(map(int, current.split(".")))
    if target is None:
        index = {"major": 0, "minor": 1, "patch": 2}[part]
        numbers[index] += 1
        for i in range(index + 1, 3):
            numbers[i] = 0
        target = ".".join(map(str, numbers))
    if not VERSION.fullmatch(target) or tuple(map(int, target.split("."))) <= tuple(map(int, current.split("."))):
        raise ValueError("The new version must be numeric and greater than " + current)
    return target


def bump(root, part=None, target=None):
    current = read_versions(root)
    target = next_version(current, part, target)
    paths = [root / name for name in ("backend/pyproject.toml", "backend/uv.lock", "frontend/package.json", "frontend/package-lock.json")]
    original = {path: path.read_text() for path in paths}
    updated = {}
    updated[paths[0]], count = re.subn(r'(?m)^version\s*=\s*"' + re.escape(current) + r'"', f'version = "{target}"', original[paths[0]], count=1)
    if count != 1:
        raise ValueError("Product version not found in pyproject.toml.")
    name = tomllib.loads(original[paths[0]])["project"]["name"]
    pattern = r'(\[\[package\]\]\s*\nname = "' + re.escape(name) + r'"\s*\nversion = ")' + re.escape(current) + '"'
    updated[paths[1]], count = re.subn(pattern, lambda match: match[1] + target + '"', original[paths[1]])
    if count != 1:
        raise ValueError("Product version not found in uv.lock.")
    for path in paths[2:]:
        data = json.loads(original[path])
        data["version"] = target
        if path.name == "package-lock.json":
            data["packages"][""]["version"] = target
        updated[path] = json.dumps(data, indent=2) + "\n"
    try:
        for path, content in updated.items():
            path.write_text(content)
        read_versions(root)
    except Exception:
        for path, content in original.items():
            path.write_text(content)
        raise
    return current, target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("part", nargs="?", choices=["patch", "minor", "major"])
    group.add_argument("--set", dest="target", metavar="X.Y.Z")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        if args.check:
            print("Product versions agree: " + read_versions())
        else:
            before, after = bump(ROOT, args.part, args.target)
            print(f"Product version: {before} -> {after}. Review and commit these changes before creating tag v{after}.")
    except (ValueError, KeyError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
