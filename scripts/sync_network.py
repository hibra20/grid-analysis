"""Copy the network generator of GridHorizon (OUOV) into backend/app/gridhorizon and frontend/src/gridhorizon.

How a CGMES data set becomes a network, a geographic map and a single line is decided in GridHorizon only. The dashboard
carries an unchanged copy. Never edit the copy: change GridHorizon and run this.

    python scripts/sync_network.py            copy from ../OUOV
    python scripts/sync_network.py --check    say whether the copy is current; exit code 1 when it is not
    python scripts/sync_network.py --source D:\\work\\OUOV
"""

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'backend/app/gridhorizon.manifest.json'
GENERATOR = ('__init__.py', 'assets.py', 'build.py', 'cgmes_network.py', 'element_list.py', 'europe_map.geojson', 'graph.py',
             'layout.py', 'names.py', 'own_tables.py', 'quality.py', 'reconcile.py', 'sea.py', 'symbols.json',
             'transformers.py', 'untangle.py')
# copy in the dashboard -> (folder in GridHorizon, files)
PARTS = {
    'backend/app/gridhorizon': ('backend/outage_visualisation', (
        '__init__.py', 'cgmes.py', 'excel.py', 'model.py', 'openpyxl_fixes.py', 'progress.py', 'ratings.py',
        'svg_layers.py', 'svg_map.py', 'svg_source.py', *('generator/' + name for name in GENERATOR))),
    'frontend/src/gridhorizon': ('frontend/src', (
        'map/viewbox.ts', *('netmap/' + name for name in (
            'detour.ts', 'model.ts', 'morph.ts', 'parallel.ts', 'station.ts', 'svg.ts', 'types.ts', 'uuid.ts',
            'clean/index.ts', 'clean/place.ts', 'clean/route.ts', 'clean/shape.ts')))),
}


def describe(folders):
    """Version and SHA-256 of every file; line endings do not count, Git may change them on Windows."""
    files = {}
    for copy, folder in folders.items():
        for path in sorted(Path(folder).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.name != '.DS_Store':
                name = path.relative_to(folder).as_posix()
                files[copy + '/' + name] = hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
    package = Path(folders['backend/app/gridhorizon']) / '__init__.py'
    version = re.search(r'^__version__ = "([^"]+)"', package.read_text(encoding='utf-8'), re.M).group(1)
    return {'version': version, 'files': files}


def copies(root=ROOT):
    return {copy: Path(root) / copy for copy in PARTS}


def synchronise(source, root=ROOT, manifest=None):
    source = Path(source)
    missing = [name for folder, names in PARTS.values() for name in names if not (source / folder / name).is_file()]
    if missing:
        raise SystemExit('Not in ' + str(source) + ': ' + ', '.join(missing))
    for copy, (folder, names) in PARTS.items():
        target = Path(root) / copy
        if target.exists():
            shutil.rmtree(target)
        for name in names:
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / folder / name, target / name)
    found = describe(copies(root))
    (manifest or Path(root) / MANIFEST.relative_to(ROOT)).write_text(json.dumps(found, indent=1) + '\n', encoding='utf-8')
    return found


def outdated(source):
    """The files of the copy that differ from GridHorizon."""
    return sorted(copy + '/' + name for copy, (folder, names) in PARTS.items() for name in names
                  if not (ROOT / copy / name).is_file() or not (Path(source) / folder / name).is_file()
                  or (ROOT / copy / name).read_bytes().replace(b'\r\n', b'\n')
                  != (Path(source) / folder / name).read_bytes().replace(b'\r\n', b'\n'))


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', default=ROOT.parent / 'OUOV')
    parser.add_argument('--check', action='store_true')
    options = parser.parse_args(arguments)
    if options.check:
        names = outdated(options.source)
        print('Outdated, {} file(s) differ:\n  {}'.format(len(names), '\n  '.join(names)) if names else 'Current')
        return 1 if names else 0
    found = synchronise(options.source)
    print('Copied {} files of version {}.'.format(len(found['files']), found['version']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
