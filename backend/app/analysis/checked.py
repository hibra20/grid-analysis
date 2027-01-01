"""What the raw scan of a value file found, kept beside the database (`<database>.checked.json`) for the next start.

The scan reads every value of a run (seconds per run with 30,000 elements); its result depends only on the content of the
file, the list it is checked against and the check itself. All three are in the key, the content as the SHA-256 that is
calculated again at every start: another file never gets the result of an earlier one. The database is not touched. The
file is only a shortcut: when it is missing, damaged or cannot be written, the scan runs as before. It can be deleted.
"""

import hashlib
import json
import os
import tempfile
import threading
from pathlib import Path

# Raise when a check changes in a way its SQL does not show.
VERSION = 1
# The latest results kept; far more than one database has value files.
LIMIT = 2000
_lock = threading.Lock()


def file_of(database):
    return Path(str(database) + '.checked.json')


def _read(database):
    try:
        found = json.loads(file_of(database).read_text(encoding='utf-8'))
        return found['results'] if found['version'] == VERSION and isinstance(found['results'], dict) else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def remembered(database, parts, scan):
    """The result of `scan` for the key `parts` (strings), from the file or calculated and added to it."""
    key = hashlib.sha256(json.dumps(parts).encode()).hexdigest()
    found = _read(database).get(key)
    if isinstance(found, dict):
        return found
    result = scan()
    partial = None
    try:
        text = json.dumps(result, allow_nan=False)
        if json.loads(text) != result:
            return result  # JSON would change it
        with _lock:
            results = _read(database)
            results[key] = result
            target = file_of(database)
            handle, partial = tempfile.mkstemp(prefix=target.name + '.', suffix='.partial', dir=target.parent)
            with os.fdopen(handle, 'w', encoding='utf-8') as stream:
                json.dump({'version': VERSION, 'results': dict(list(results.items())[-LIMIT:])}, stream, allow_nan=False)
            os.replace(partial, target)
    except (OSError, TypeError, ValueError):
        if partial:
            Path(partial).unlink(missing_ok=True)
    return result
