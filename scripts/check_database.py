"""Check a results database and its value files for consistency. Reads only.

    backend/.venv/bin/python scripts/check_database.py <database.sqlite3> [--quick] [--json]
    Windows: backend\\.venv\\Scripts\\python.exe scripts\\check_database.py <database.sqlite3>

--quick skips the checksums of the value files. Exit code 0: no error (warnings possible), 1: errors, 2: wrong call.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.simulation import integrity  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('database', type=Path)
    parser.add_argument('--quick', action='store_true', help='without the checksums of the value files')
    parser.add_argument('--json', action='store_true', help='machine-readable report')
    args = parser.parse_args(argv)
    found = integrity.check(args.database, checksums=not args.quick)
    if args.json:
        print(json.dumps(found, indent=1, ensure_ascii=False))
    else:
        print(f'Database: {found["database"]}')
        print(f'Checked: {len(found["checked"])} areas · errors: {len(found["errors"])} · warnings: {len(found["warnings"])}')
        for severity in ('errors', 'warnings'):
            for item in found[severity]:
                print(f'\n{severity[:-1].upper()}: {item["title"]} ({item["count"]})')
                for example in item['examples']:
                    print('   ', example)
    return 1 if found['errors'] else 0


if __name__ == '__main__':
    sys.exit(main())
