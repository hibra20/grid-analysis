"""A results database that this version cannot use, reported as a structured answer instead of a 500.

Two things live here, both read-only (a file is never opened for writing, changed, moved or deleted):

* `register(app)` installs one exception handler for `OutdatedDatabaseError`, so no route has to catch it. The answer is
  HTTP 409 with a machine-readable `code` (`database_outdated` or `database_invalid`), the path, the schema version found
  and expected, and the steps that fix it. The dashboard shows these fields instead of a generic "could not be loaded".
* `python -m app.database_problems [path]` prints a one-line warning for the launcher scripts (scripts/dev.sh, dev.ps1).
"""

from __future__ import annotations

import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.analysis import schema
from app.analysis.schema import OutdatedDatabaseError

HTTP_STATUS = 409  # the file's state conflicts with this installation; a retry changes nothing

_ALTERNATIVES = (
    'Oder mit einer anderen Datenbank starten: Umgebungsvariable ANALYSIS_DB_PATH auf eine Ergebnisdatenbank '
    'dieser Version setzen.',
    'Oder im Dashboard über „Datenbank“ (Datenbankbibliothek) eine andere Datenbank öffnen.',
)


def problem(kind: str, path: str | None, found: int | None = None, expected: int | None = None) -> dict[str, Any]:
    """The answer body for a database this version cannot read. `kind`: outdated, newer or unversioned/invalid."""
    where = f' „{path}“' if path else ''
    if kind == 'outdated':
        code, direction = 'database_outdated', 'older'
        message = (f'Die Ergebnisdatenbank{where} wurde mit einer älteren Programmversion geschrieben '
                   f'(Schema {found}, erwartet: Schema {expected}) und wird nicht gelesen.')
        fixes = ['Die Datenbank löschen (Windows: scripts/stop-dashboard.cmd -DeleteDatabase) und die Bewertung '
                 'in PowerFactory neu rechnen.', *_ALTERNATIVES]
    elif kind == 'newer':
        code, direction = 'database_outdated', 'newer'
        message = (f'Die Ergebnisdatenbank{where} wurde mit einer neueren Programmversion geschrieben '
                   f'(Schema {found}, erwartet: Schema {expected}) und wird nicht gelesen.')
        fixes = ['Diese Installation auf die neuere Version aktualisieren.', *_ALTERNATIVES]
    else:
        code, direction = 'database_invalid', None
        message = (f'Die Datei{where} ist keine Ergebnisdatenbank des Multi-Source Intelligence Dashboards '
                   'oder nicht lesbar und wird nicht verändert.')
        fixes = ['Eine intakte Ergebnisdatenbank dieser Version verwenden.', *_ALTERNATIVES,
                 'Wird die Datei nicht mehr gebraucht, sie löschen und die Bewertung neu rechnen.']
    return {
        'detail': message,
        'message': message,
        'code': code,
        'error_code': code.upper(),
        'path': path,
        'found_version': found,
        'expected_version': expected,
        'direction': direction,
        'fixes': fixes,
        'suggested_action': ' '.join(f'{number}. {fix}' for number, fix in enumerate(fixes, 1)),
    }


def from_error(exc: OutdatedDatabaseError, fallback_path: str | None = None) -> dict[str, Any]:
    kind = exc.kind if exc.kind in ('outdated', 'newer') else 'invalid'
    return problem(kind, exc.path or fallback_path, exc.found, exc.expected)


def from_sqlite(exc: sqlite3.DatabaseError, path: str | None) -> dict[str, Any] | None:
    """A file SQLite itself cannot read as a database is an invalid results file; anything else (locked, busy,
    read-only, disk full) is an operational failure and stays with the caller."""
    text = str(exc).lower()
    if 'not a database' in text or 'malformed' in text:
        return problem('invalid', path)
    return None


def inspect(path: str | Path) -> dict[str, Any] | None:
    """Read-only check of one file: the problem body, or None when the file is missing, fine or cannot be told."""
    try:
        file = Path(path).expanduser()
        if not file.is_file():
            return None
        # immutable=1: SQLite touches nothing next to the file (a plain read-only open of a WAL database creates -wal/-shm).
        with closing(sqlite3.connect(file.resolve().as_uri() + '?mode=ro&immutable=1', uri=True, timeout=1)) as db:
            try:
                schema.check_version(db)
            except OutdatedDatabaseError as exc:
                return from_error(exc, str(file))
    except sqlite3.DatabaseError as exc:
        return from_sqlite(exc, str(path))
    except Exception:  # a check for a warning must never fail
        return None
    return None


def register(app: FastAPI) -> None:
    from app.simulation import settings

    @app.exception_handler(OutdatedDatabaseError)
    async def outdated_database(request: Request, exc: OutdatedDatabaseError):
        return JSONResponse(status_code=HTTP_STATUS, content=from_error(exc, settings.ANALYSIS_DB_PATH))


def main(argv: list[str] | None = None) -> int:
    """Print one warning line when the configured (or given) results database is unusable; always exit 0."""
    try:
        args = sys.argv[1:] if argv is None else argv
        if args:
            path = args[0]
        else:
            from app.simulation import settings
            path = settings.ANALYSIS_DB_PATH
        found = inspect(path)
        if found:
            print(f"WARNING: {found['message']} {found['fixes'][0]} {found['fixes'][1]}")
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
