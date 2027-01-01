"""Copy the calculation package of GridLensAssessment into powerfactory/outage_assessment.

How PowerFactory calculates is decided in GridLensAssessment only. The dashboard carries an unchanged copy, so that a
release and the tests need nothing but this repository. Never edit the copy: change GridLensAssessment and run this.

    python scripts/sync_calculation.py            copy from ../GridLensAssessment
    python scripts/sync_calculation.py --check    say whether the copy is current; exit code 1 when it is not
    python scripts/sync_calculation.py --source D:\\work\\GridLensAssessment
"""

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = 'outage_assessment'
COPY = ROOT / 'powerfactory' / PACKAGE
MANIFEST = ROOT / 'powerfactory' / 'outage_assessment.manifest.json'
SUFFIXES = {'.py', '.html'}


def package_files(folder):
    """{path inside the package: file} of everything that belongs to the package."""
    return {path.relative_to(folder).as_posix(): path for path in sorted(folder.rglob('*'))
            if path.is_file() and path.suffix in SUFFIXES and '__pycache__' not in path.parts}


def describe(folder):
    """Version and SHA-256 of every file; line endings do not count, Git may change them on Windows."""
    files = package_files(folder)
    version = re.search(r"^PUBLISHER_VERSION = '([^']+)'", files['version.py'].read_text(encoding='utf-8'), re.M).group(1)
    return {'version': version, 'files': {
        name: hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest() for name, path in files.items()}}


def source_folder(repository):
    folder = Path(repository) / 'outage-assessment' / PACKAGE
    if not (folder / 'version.py').is_file():
        raise SystemExit('No calculation package in ' + str(folder))
    return folder


def synchronise(source, copy=COPY, manifest=MANIFEST):
    if copy.exists():
        shutil.rmtree(copy)
    for name, path in package_files(source).items():
        target = copy / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    found = describe(copy)
    manifest.write_text(json.dumps(found, indent=1) + '\n', encoding='utf-8')
    return found


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', default=ROOT.parent / 'GridLensAssessment')
    parser.add_argument('--check', action='store_true')
    options = parser.parse_args(arguments)
    source = source_folder(options.source)
    if options.check:
        ours, theirs = describe(COPY), describe(source)
        if ours == theirs:
            print('Current: {}'.format(ours['version']))
            return 0
        names = sorted(name for name in set(ours['files']) | set(theirs['files'])
                       if ours['files'].get(name) != theirs['files'].get(name))
        print('Outdated: {} here, {} in GridLensAssessment; {} file(s) differ:\n  {}'.format(
            ours['version'], theirs['version'], len(names), '\n  '.join(names)))
        return 1
    found = synchronise(source)
    print('Copied {} files of version {}.'.format(len(found['files']), found['version']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
