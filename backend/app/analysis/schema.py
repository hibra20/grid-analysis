"""The results schema, set up once per database file by the web app and by the PowerFactory script.

Set-up runs at creation or a controlled write boundary. Historical metadata layouts are adapted on
the reader connection; opening a results file never upgrades its persistent layout.
"""

import sqlite3
from pathlib import Path

from app.analysis import metadata

SCHEMA_FILE = Path(__file__).resolve().parent / "migrations" / "002_analysis.sql"
SCHEMA_VERSION = 2  # schema_migrations.version written by SCHEMA_FILE
# Messages SQLite gives for SQL it cannot parse; anything else (locked, read-only, disk full) is no
# fault of the schema file and is raised as it is.
_PARSE_ERRORS = ("syntax error", "unrecognized token", "incomplete input")


class OutdatedDatabaseError(RuntimeError):
    """The file was written by another schema version; it is never read with the wrong layout.

    The optional fields let the API answer with a structured explanation (app.database_problems) instead of a 500:
    `kind` is "outdated" (older schema), "newer" (newer schema) or "unversioned" (not a versioned results file).
    """

    def __init__(self, message, *, kind="outdated", found=None, expected=None, path=None):
        super().__init__(message)
        self.kind = kind
        self.found = found
        self.expected = expected
        self.path = path


def _file_of(db):
    """The file a connection is attached to ('' for an in-memory database or when SQLite does not say)."""
    try:
        return db.execute("PRAGMA database_list").fetchone()[2] or None
    except (sqlite3.Error, IndexError, TypeError):
        return None


def stored_version(db):
    """schema_migrations.version of the file, None for a new (empty) file."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='schema_migrations'").fetchone():
        return None
    return db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]


def check_version(db):
    version = stored_version(db)
    if version is None and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' LIMIT 1").fetchone():
        raise OutdatedDatabaseError(
            "This file is not a versioned results database of the Multi-Source Intelligence Dashboard and is not changed.",
            kind="unversioned", found=None, expected=SCHEMA_VERSION, path=_file_of(db))
    if version is None or version == SCHEMA_VERSION:
        return version
    if version < SCHEMA_VERSION:
        raise OutdatedDatabaseError(
            "This results database was written by an earlier version (schema {}) and is not read. "
            "Delete it (scripts/stop-dashboard.cmd -DeleteDatabase) and run the assessment again.".format(version),
            kind="outdated", found=version, expected=SCHEMA_VERSION, path=_file_of(db))
    raise OutdatedDatabaseError(
        "This results database was written by a newer version (schema {}). Update this installation.".format(version),
        kind="newer", found=version, expected=SCHEMA_VERSION, path=_file_of(db))


def needs_setup(db, version):
    return db.execute("PRAGMA user_version").fetchone()[0] < version


def mark_set_up(db, version):
    db.execute("PRAGMA user_version = {:d}".format(version))


def apply(db):
    """Create the analysis tables of a new file. Only a damaged schema file is reported as one."""
    if metadata.begun_before(db):
        return  # version 2 has had all of them from its first layout on; the names are its tables, not views
    try:
        sql = SCHEMA_FILE.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise RuntimeError(_damaged(exc)) from None
    try:
        db.executescript(sql)
    except sqlite3.OperationalError as exc:
        if any(text in str(exc) for text in _PARSE_ERRORS):
            raise RuntimeError(_damaged(exc)) from None
        raise


def _damaged(exc):
    return (
        "The schema file is not valid SQL (" + str(exc) + "): " + str(SCHEMA_FILE)
        + ". Replace it with the file from the repository."
    )
