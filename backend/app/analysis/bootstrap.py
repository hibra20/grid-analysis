"""Local repositories; retain previous connections until shutdown for active requests."""

from pathlib import Path
from contextlib import closing
import sqlite3
from threading import RLock
from app.simulation import settings
from app.analysis import schema
from app.analysis.repository import AnalysisRepository
from app.core.validation import DataValidationError, require_valid, report, issue, describe
from app.core.errors import StorageUnavailableError
from app.simulation.names import current

_repositories = {}
_lock = RLock()


def get_repository():
    with _lock:
        path = str(Path(settings.ANALYSIS_DB_PATH).expanduser().resolve())
        if path not in _repositories:
            _repositories[path] = AnalysisRepository(path)
        return _repositories[path]


def database_path(value):
    """Resolve an existing results file without creating or activating it."""
    path = Path(value).expanduser()
    if not path.is_absolute() or not path.is_file():
        checked = report(str(path))
        issue(checked, 'database.path', 'Absoluter Pfad einer vorhandenen SQLite-Ergebnisdatei', describe(value),
              'Dateiname und absoluten Pfad korrigieren; die Datei zuerst auf diesen Rechner kopieren.', code='missing_file')
        raise DataValidationError(checked)
    return path.resolve()


def select_database(value):
    """Only attach an existing, compatible results file; never create a typo path."""
    path = database_path(value)
    try:
        from app.analysis.validation import inspect_database
        require_valid(inspect_database(path, upgrade=True))
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            required = {
                "schema_migrations",
                "analysis_runs",
                "analysis_elements",
                "analysis_metrics",
                "analysis_series",
                "analysis_values",
                "study_catalog",
                "calculation_jobs",
                "scenarios",
                "scenario_runs",
                "element_limits",
            }
            tables = {
                current(row[0])
                for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
                )
            }
            if "schema_migrations" in tables:
                schema.check_version(db)  # an earlier version is named as such, not as "not a results database"
            if not required.issubset(tables):
                raise ValueError(
                    "The file is not a results database of the Multi-Source Intelligence Dashboard."
                )
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("The SQLite database is corrupt.")
            db.execute(
                "SELECT series_id, t, value FROM analysis_values LIMIT 0"
            )
            db.execute(
                "SELECT id, name, project, study_case, source, status FROM analysis_runs LIMIT 0"
            )
        # Historical layouts receive connection-local read adapters. Selecting a file never migrates it.
        from app.simulation.store import ScenarioStore

        ScenarioStore(str(path)).close()
        require_valid(inspect_database(path, all_analyses=True))
        with _lock:
            if str(path) not in _repositories:
                _repositories[str(path)] = AnalysisRepository(str(path))
            settings.ANALYSIS_DB_PATH = str(path)
            settings.ANALYSIS_MODE = "sqlite"
    except DataValidationError:
        raise
    except (PermissionError, sqlite3.OperationalError) as exc:
        raise StorageUnavailableError('Die Ergebnisdatei ist nicht verfügbar. Dateiberechtigungen und laufende Schreibvorgänge prüfen.',
                                      suggested_action='Zugriff auf die Datei erlauben und nach Abschluss des Schreibvorgangs erneut laden.') from exc
    except (sqlite3.Error, OSError, RuntimeError) as exc:
        raise ValueError(
            "The results database could not be opened: " + str(exc)
        ) from exc
    return str(path)


def initialize_analysis():
    get_repository()


def close_repositories():
    with _lock:
        for repo in _repositories.values():
            repo.close()
        _repositories.clear()
