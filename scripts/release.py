"""Prepare a release plan or check, commit, tag and push a new product version."""

import argparse
from pathlib import Path
import subprocess
import sys

from package_release import run_quality
from release_version import bump, next_version, read_versions

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILES = (
    'backend/pyproject.toml', 'backend/uv.lock',
    'frontend/package.json', 'frontend/package-lock.json',
)


def git(root, *args):
    return subprocess.check_output(['git', *args], cwd=root, text=True).strip()


def require_clean_main(root):
    if git(root, 'branch', '--show-current') != 'main':
        raise ValueError('Releases bitte auf dem Branch main starten.')
    if git(root, 'status', '--porcelain'):
        raise ValueError('Zuerst alle Produktänderungen prüfen und committen. Lokale Dateien aus Git ausschließen.')


def check_tag(root, tag):
    local = subprocess.run(['git', 'show-ref', '--verify', '--quiet', f'refs/tags/{tag}'], cwd=root)
    if local.returncode == 0:
        raise ValueError(f'Tag {tag} existiert bereits lokal.')
    if local.returncode != 1:
        raise ValueError('Lokale Git-Tags konnten nicht geprüft werden.')
    remote = subprocess.run(
        ['git', 'ls-remote', '--exit-code', '--tags', 'origin', f'refs/tags/{tag}'],
        cwd=root, stdout=subprocess.PIPE, text=True,
    )
    if remote.returncode == 0:
        raise ValueError(f'Tag {tag} existiert bereits auf origin.')
    if remote.returncode != 2:
        raise ValueError('origin ist nicht erreichbar. Git-Zugriff prüfen und erneut starten.')


def release(root, part='patch', publish=False):
    current = read_versions(root)
    target = next_version(current, part)
    tag = f'v{target}'
    print(f'Release: {current} -> {target}', flush=True)
    if not publish:
        print('Vorschau: keine Dateien, Commits, Tags oder Remote-Daten werden geändert.')
        print(f'Ablauf: Qualitätsprüfungen, Version {target}, Commit, Tag {tag}, atomarer Push nach origin/main.')
        print(f'Ausführen: scripts/release.sh {part} --publish (Windows: scripts\\release.cmd {part} --publish)')
        return target

    require_clean_main(root)
    head = git(root, 'rev-parse', 'HEAD')
    git(root, 'var', 'GIT_AUTHOR_IDENT')
    git(root, 'var', 'GIT_COMMITTER_IDENT')
    check_tag(root, tag)
    print('Prüfe den aktuellen Code. GitHub CI baut anschließend den versionierten Release.', flush=True)
    run_quality(root)
    require_clean_main(root)
    if git(root, 'rev-parse', 'HEAD') != head:
        raise ValueError('Der Commit hat sich während der Prüfung geändert. Release erneut starten.')
    bump(root, part)
    if read_versions(root) != target:
        raise ValueError('Die Versionsprüfung ist fehlgeschlagen.')
    subprocess.run(['git', 'add', '--', *VERSION_FILES], cwd=root, check=True)
    subprocess.run(['git', 'commit', '-m', f'Release {target}', '--', *VERSION_FILES], cwd=root, check=True)
    subprocess.run(['git', 'tag', '-a', tag, '-m', f'Multi-Source Intelligence Dashboard {target}'], cwd=root, check=True)
    try:
        subprocess.run([
            'git', 'push', '--atomic', 'origin',
            'HEAD:refs/heads/main', f'refs/tags/{tag}:refs/tags/{tag}',
        ], cwd=root, check=True)
    except subprocess.CalledProcessError:
        print(f'Commit und Tag {tag} sind lokal vorhanden. Das Release-Skript nicht erneut mit patch ausführen.', file=sys.stderr)
        print(f'Nach Prüfung des Remote-Stands erneut pushen: git push --atomic origin HEAD:refs/heads/main refs/tags/{tag}:refs/tags/{tag}', file=sys.stderr)
        raise
    print(f'{tag} gepusht. GitHub Actions prüft, baut und veröffentlicht das Release-ZIP.', flush=True)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('part', nargs='?', default='patch', choices=['patch', 'minor', 'major'])
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--publish', action='store_true', help='Qualitätsprüfungen ausführen, Version erhöhen, committen, taggen und pushen.')
    action.add_argument('--dry-run', action='store_true', help='Nur den Ablauf anzeigen (Standard).')
    args = parser.parse_args()
    try:
        release(ROOT, args.part, args.publish)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        print(f'Release abgebrochen: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
