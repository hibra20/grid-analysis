"""Local release without GitHub Actions.

Checks the code, commits pending work, raises the version, tags, builds and verifies the
ZIP, pushes to origin and publishes the files as a GitHub release of the same repository.

    scripts/publish.sh patch                         preview only, nothing is changed
    scripts/publish.sh patch --publish               run it (clean worktree on main required)
    scripts/publish.sh minor --publish --commit "Describe the pending changes"
    scripts/publish.sh patch --publish --draft       publish as draft, release it by hand later

Release repository: GRIDLENS_RELEASES_REPO or --repo (default: the repository itself).
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from package_release import ROOT, backend_python, build, run_quality
from release import VERSION_FILES, check_tag, git
from release_version import bump, next_version, read_versions

DEFAULT_REPO = "hibra20/grid-analysis"


def run(*command):
    subprocess.run(command, cwd=ROOT, check=True)


def succeeds(*command):
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    return result.returncode == 0


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def plan(part, repo, message, draft, keep_all=False):
    current = read_versions(ROOT)
    target = next_version(current, part)
    dirty = bool(git(ROOT, "status", "--porcelain"))
    steps = []
    if dirty:
        steps.append(f'git add -A und committen: "{message or "(--commit fehlt: Abbruch)"}"')
    steps += [
        f"Version {current} -> {target} in {len(VERSION_FILES)} Dateien, Commit und Tag v{target}",
        "Qualitätsprüfungen (Lint, Tests, Frontend-Build) am getaggten Commit",
        "Runtime-ZIP samt Prüfsumme und Inventar bauen und prüfen",
        "IEEE-39-Beispiel samt Prüfsumme bauen",
        f"git push --atomic origin main und v{target}",
        f"GitHub-Release v{target} in {repo} anlegen" + (" (Entwurf)" if draft else ""),
    ]
    if not draft and not keep_all:
        steps.append(f"Ältere stabile Releases in {repo} löschen (Dev-Releases und Tags bleiben)")
    print(f"Release: {current} -> {target}")
    for number, step in enumerate(steps, 1):
        print(f"  {number}. {step}")
    return target


def preflight(target, repo, message):
    if git(ROOT, "branch", "--show-current") != "main":
        raise SystemExit("Bitte auf dem Branch main starten.")
    if git(ROOT, "status", "--porcelain") and not message:
        raise SystemExit(
            "Uncommittete Änderungen vorhanden. Mit --commit \"Nachricht\" automatisch committen "
            "oder zuerst selbst committen."
        )
    git(ROOT, "var", "GIT_AUTHOR_IDENT")
    git(ROOT, "var", "GIT_COMMITTER_IDENT")
    check_tag(ROOT, f"v{target}")
    if not succeeds("gh", "auth", "status"):
        raise SystemExit("gh ist nicht angemeldet: gh auth login")
    if not succeeds("gh", "repo", "view", repo):
        raise SystemExit(f"Das Releases-Repo {repo} existiert nicht oder ist nicht erreichbar.")
    if succeeds("gh", "release", "view", f"v{target}", "--repo", repo):
        raise SystemExit(f"Das Release v{target} gibt es in {repo} schon.")


def example_files():
    run(str(backend_python(ROOT)), "scripts/package_example.py", "--out", "release")
    archive = ROOT / "release" / "ieee39-example.zip"
    checksum = archive.with_suffix(".sha256")
    checksum.write_text(f"{sha256(archive)}  {archive.name}\n", encoding="ascii")
    return [archive, checksum]


def notes_file(target):
    parts = []
    notes = ROOT / "RELEASE_NOTES.md"
    if notes.is_file():
        parts.append(notes.read_text(encoding="utf-8").rstrip())
    commit = git(ROOT, "rev-parse", "HEAD")
    parts.append(f"Quelle: Commit `{commit}`, Tag `v{target}` im Entwicklungs-Repository.")
    handle, name = tempfile.mkstemp(suffix=".md", text=True)
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write("\n\n".join(parts) + "\n")
    return Path(name)


def prune_releases(repo, keep_tag):
    """Delete older stable releases; `keep_tag` stays. Pre-releases (dev), drafts and tags are never touched."""
    try:
        listing = json.loads(subprocess.run(
            ["gh", "release", "list", "--repo", repo, "--limit", "200", "--json", "tagName,isPrerelease,isDraft"],
            check=True, capture_output=True, text=True).stdout)
        old = [r["tagName"] for r in listing if not r["isPrerelease"] and not r["isDraft"] and r["tagName"] != keep_tag]
        for tag in old:
            run("gh", "release", "delete", tag, "--repo", repo, "--yes")
        print(f"Ältere stabile Releases gelöscht: {len(old)} (Dev-Releases und Tags bleiben).")
    except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError) as error:
        print(f"Warnung: Ältere Releases konnten nicht aufgeräumt werden ({error}). Das neue Release ist trotzdem veröffentlicht.", file=sys.stderr)


def publish(part, repo, message, draft, keep_all=False):
    target = plan(part, repo, message, draft, keep_all)
    tag = f"v{target}"
    preflight(target, repo, message)
    start = git(ROOT, "rev-parse", "HEAD")
    pushed = False
    notes = None
    try:
        if git(ROOT, "status", "--porcelain"):
            run("git", "add", "-A")
            run("git", "commit", "-m", message)
        bump(ROOT, part)
        if read_versions(ROOT) != target:
            raise SystemExit("Die Versionsprüfung nach dem Erhöhen ist fehlgeschlagen.")
        run("git", "add", "--", *VERSION_FILES)
        run("git", "commit", "-m", f"Release {target}", "--", *VERSION_FILES)
        run("git", "tag", "-a", tag, "-m", f"Multi-Source Intelligence Dashboard {target}")
        quality = run_quality(ROOT)
        if git(ROOT, "status", "--porcelain"):
            raise SystemExit("Die Prüfungen haben getrackte Dateien verändert. Abbruch vor dem Bauen.")
        archive = build(ROOT, None, False, verified=True, quality_source=quality)
        assets = [archive, archive.with_suffix(".sha256"), archive.with_suffix(".manifest.json")]
        assets += example_files()
        missing = [str(path) for path in assets if not path.is_file()]
        if missing:
            raise SystemExit("Fehlende Release-Dateien: " + ", ".join(missing))
        run("git", "push", "--atomic", "origin", "HEAD:refs/heads/main", f"refs/tags/{tag}:refs/tags/{tag}")
        pushed = True
        notes = notes_file(target)
        command = [
            "gh", "release", "create", tag, *map(str, assets),
            "--repo", repo, "--target", "main",
            "--title", f"Multi-Source Intelligence Dashboard {tag}", "--notes-file", str(notes),
        ]
        if draft:
            command.append("--draft")
        run(*command)
        if not draft and not keep_all:
            prune_releases(repo, tag)
    except (subprocess.CalledProcessError, SystemExit) as error:
        print(f"\nAbgebrochen: {error}", file=sys.stderr)
        if pushed:
            print(f"Commit und Tag {tag} sind gepusht. Nur das Release fehlt noch, Dateien liegen in release/:", file=sys.stderr)
            print(f"  gh release create {tag} release/gridlens-v{target}.* release/ieee39-example.* --repo {repo} --target main --title 'Multi-Source Intelligence Dashboard {tag}'", file=sys.stderr)
        else:
            print("Nichts wurde gepusht. Lokal zurücksetzen, falls nötig (löscht lokale Commits und Tag!):", file=sys.stderr)
            print(f"  git tag -d {tag}; git reset --hard {start}", file=sys.stderr)
        raise SystemExit(1) from error
    finally:
        if notes is not None:
            notes.unlink(missing_ok=True)
    print(f"\n{tag} ist veröffentlicht: gh release view {tag} --repo {repo} --web")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("part", nargs="?", default="patch", choices=["patch", "minor", "major"])
    parser.add_argument("--publish", action="store_true", help="wirklich ausführen (sonst nur Vorschau)")
    parser.add_argument("--commit", metavar="NACHRICHT", help="uncommittete Änderungen vorher mit dieser Nachricht committen")
    parser.add_argument("--draft", action="store_true", help="Release als Entwurf anlegen")
    parser.add_argument("--keep-all", action="store_true", help="ältere stabile Releases nicht löschen")
    parser.add_argument("--repo", default=os.environ.get("GRIDLENS_RELEASES_REPO", DEFAULT_REPO))
    args = parser.parse_args()
    if not args.publish:
        plan(args.part, args.repo, args.commit, args.draft, args.keep_all)
        print("Vorschau: nichts wurde geändert. Ausführen mit --publish.")
        return
    publish(args.part, args.repo, args.commit, args.draft, args.keep_all)


if __name__ == "__main__":
    main()
