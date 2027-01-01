"""Immutable Parquet archive of one analysis: every stored result of one PowerFactory run, read from SQLite.

SQLite is the current working database; the archive is the hand-over and long-term copy:

    <out>/<analysis id>/
        manifest.json                     written last: an archive without it is incomplete
        <table>.parquet                   one file per table, rows of this analysis only
        analysis_values/<run>.parquet     the QDS values, one file per run, ordered by series and time
        sweep_values/<result>.parquet     the n-1 cells, one file per result (app/simulation/sweeps.py)

Every file is ZSTD-compressed and listed in the manifest with its row count, size and SHA-256. The archive is
written to a hidden directory beside the target and renamed into place once it is complete and verified, and its
files are made read-only; an existing archive is never overwritten. Values are copied as stored: a value
PowerFactory did not deliver stays NULL (state `invalid_or_missing`), n-1 cells keep their code and state.

Runs and n-1 results whose values are in Parquet already are archived by copying that file.
"""

import hashlib
import json
import os
import re
import shutil
import sqlite3
from app.core.validation import DataValidationError, reject_nonfinite_json
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app.analysis import metadata
from app.simulation import sweeps, values
from app.simulation.imports import ImportBusy, serialized
from app.simulation.gridlens_store import RESULT_SCHEMA_VERSION
from app.simulation.states import STATES_VERSION
from app.simulation.names import current, current_names, file_name

FORMAT = "gridlens-analysis-archive"
FORMAT_VERSION = 2
COMPRESSION = "zstd"
COMPRESSION_LEVEL = 3
ROW_GROUP_ROWS = 1_000_000
# Layouts 13 onward have compatible archived tables. Raw QDS files remain Parquet on restore.
OLDEST_LAYOUT = 13
_BATCH_ROWS = 250_000

# (file, table, rows of this analysis). The temp tables _scenarios, _runs and _results hold the ids of the analysis.
TABLES = (
    ("analysis", "assessments", "id = :analysis"),
    ("catalog", "study_catalog", "1=1"),
    ("jobs", "calculation_jobs", "id IN (SELECT id FROM _scenarios)"),
    ("cells", "scenario_cells", "scenario_id IN (SELECT id FROM _scenarios)"),
    ("lodf", "lodf", "outage_key IN (SELECT id FROM _outages)"),
    ("lodf_undefined", "lodf_undefined", "outage_key IN (SELECT id FROM _outages)"),
    ("elements", "elements", "assessment_id = :analysis"),
    ("element_terminals", "element_terminals", "assessment_id = :analysis"),
    ("variation_stages", "variation_stages", "assessment_id = :analysis"),
    ("variation_states", "variation_states", "assessment_id = :analysis"),
    ("map_links", "map_element_links", "element_id IN (SELECT element_id FROM elements WHERE assessment_id=:analysis)"),
    ("cases", "cases", "assessment_id = :analysis"),
    ("evaluations", "evaluations", "assessment_id = :analysis"),
    ("scenarios", "scenarios", "id IN (SELECT id FROM _scenarios)"),
    ("redispatch_imports", "redispatch_imports", "analysis_id = :analysis"),
    ("redispatch_hours", "redispatch_hours", "import_id IN (SELECT id FROM redispatch_imports WHERE analysis_id = :analysis)"),
    ("scenario_runs", "scenario_runs", "scenario_id IN (SELECT id FROM _scenarios)"),
    ("scenario_provenance", "scenario_provenance", "scenario_id IN (SELECT id FROM _scenarios)"),
    ("runs", "analysis_runs", "id IN (SELECT id FROM _runs)"),
    ("redispatch_reference_hours", "redispatch_reference_hours", "import_id IN (SELECT id FROM redispatch_imports WHERE analysis_id = :analysis)"),
    ("run_notes", "run_notes", "run_id IN (SELECT id FROM _runs)"),
    ("run_times", "run_times", "run_id IN (SELECT id FROM _runs)"),
    ("area_times", "area_times", "run_id IN (SELECT id FROM _runs)"),
    ("area_flows", "area_flows", "run_id IN (SELECT id FROM _runs)"),
    ("branch_ends", "branch_ends", "assessment_id = :analysis"),
    ("run_metrics", "analysis_metrics", "run_id IN (SELECT id FROM _runs)"),
    ("run_elements", "analysis_elements", "run_id IN (SELECT id FROM _runs)"),
    ("element_limits", "element_limits", "run_id IN (SELECT id FROM _runs)"),
    ("series", "analysis_series", "run_id IN (SELECT id FROM _runs)"),
    ("results", "assessment_results", "assessment_id = :analysis"),
    ("unresolved_rows", "unresolved_rows", "result_id IN (SELECT id FROM _results)"),
    ("n1_columns_native", "result_columns", "result_id IN (SELECT id FROM _results)"),
    ("n1_contingencies", "contingencies", "result_id IN (SELECT id FROM _results)"),
    ("n1_times", "result_times", "result_id IN (SELECT id FROM _results)"),
    ("n1_time_columns", "result_time_columns", "result_id IN (SELECT id FROM _results)"),
    ("n1_pairs", "result_pairs", "result_id IN (SELECT id FROM _results)"),
    ("n1_values", "result_values", "result_id IN (SELECT id FROM _results)"),
    ("n1_hourly", "n1_hourly", "result_id IN (SELECT id FROM _results)"),
    ("n1_columns", "n1_columns", "result_id IN (SELECT id FROM _results)"),
    ("n1_course", "n1_times", "result_id IN (SELECT id FROM _results)"),
    ("n1_overload_pairs", "n1_pairs", "result_id IN (SELECT id FROM _results)"),
    ("assets", "assets", "id IN (SELECT asset_id FROM element_assets WHERE assessment_id = :analysis)"),
    ("element_assets", "element_assets", "assessment_id = :analysis"),
)
# Files of their own, one per run or result: table -> the field of the manifest that names its owner.
VALUE_FILES = {"analysis_values": "run_id", "sweep_values": "result_id"}
# Versions of the stored meaning an archive may have; every one of them can still be read.
READABLE_SCHEMAS = (2, 3, 4, RESULT_SCHEMA_VERSION)
READABLE_STATES = (1, 2, 3, STATES_VERSION)
_VALUES_SQL = (
    "SELECT v.series_id, v.t, v.value FROM analysis_values v "
    "WHERE v.series_id IN (SELECT id FROM analysis_series WHERE run_id = ?) ORDER BY v.series_id, v.t"
)


class ArchiveError(Exception):
    """The analysis cannot be archived (unknown, still importing, or the target exists)."""


class ArchiveValidationError(DataValidationError, ArchiveError):
    """Retain the archive exception contract and expose structured diagnostics."""


class ArchiveStructureError(ArchiveError):
    def __init__(self, problems):
        self.problems = problems
        super().__init__('; '.join(problems))


def _arrow():
    try:
        import pyarrow
        import pyarrow.parquet
    except ImportError:
        raise ArchiveError("The Parquet archive needs pyarrow (a dependency of backend/; run setup again).") from None
    return pyarrow, pyarrow.parquet


def _schema(pa, db, table):
    """Arrow schema from the declared SQLite types: INTEGER -> int64, REAL -> float64, everything else text."""
    if table == "sweep_values":
        return sweeps.cell_schema(pa)
    types = {"INTEGER": pa.int64(), "REAL": pa.float64()}
    name = current(table)
    declaration = metadata.columns(name) if name in metadata.LOGICAL else db.execute(f"PRAGMA table_info({table})")
    return pa.schema([
        pa.field(name, types.get((declared or "").upper(), pa.string()), nullable=not notnull)
        for _cid, name, declared, notnull, _default, _pk in declaration
    ])


def _write(pa, pq, path, schema, cursor):
    """Stream a cursor into one ZSTD Parquet file; returns the row count."""
    rows = 0
    with pq.ParquetWriter(path, schema, compression=COMPRESSION, compression_level=COMPRESSION_LEVEL,
                          write_statistics=True) as writer:
        while batch := cursor.fetchmany(_BATCH_ROWS):
            columns = list(zip(*batch))
            writer.write_table(
                pa.table([pa.array(column, type=field.type) for column, field in zip(columns, schema)], schema=schema),
                row_group_size=ROW_GROUP_ROWS)
            rows += len(batch)
        if rows == 0:
            writer.write_table(schema.empty_table())
    return rows


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _safe(name):
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


def _open(database):
    db = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA temp_store=MEMORY")
    current_names(db)
    return db


def export_analysis(database, analysis_id, out_dir, on_file=None, context=None):
    """Write the archive of one analysis below `out_dir` and return its directory.

    `on_file(name, rows)` is called after every written file (progress). Raises ArchiveError when the analysis is
    unknown or still importing, or when its archive already exists.
    """
    pa, pq = _arrow()
    db = _open(database)
    try:
        db.execute("BEGIN")  # one consistent snapshot, including concurrently arriving results
        found = db.execute("SELECT status FROM assessments WHERE id = ?", (analysis_id,)).fetchone()
        if found is None:
            raise ArchiveError(f"Analysis {analysis_id} is not in {database}.")
        if found[0] != "complete":
            raise ArchiveError(f"Analysis {analysis_id} is still importing or incomplete; archive it when it is complete.")
        target = Path(out_dir) / _safe(analysis_id)
        if target.exists():
            raise ArchiveError(f"{target} exists. Archives are immutable; remove it by hand to write it again.")
        db.execute("CREATE TEMP TABLE _scenarios AS SELECT id FROM scenarios WHERE analysis_id = ?", (analysis_id,))
        db.execute("CREATE TEMP TABLE _outages (id TEXT PRIMARY KEY)")
        db.executemany("INSERT OR IGNORE INTO _outages VALUES (?)", [
            (",".join(sorted(json.loads(row[0]))),)
            for row in db.execute("SELECT outages FROM scenarios WHERE id IN (SELECT id FROM _scenarios)")
        ])
        db.execute("CREATE TEMP TABLE _runs AS SELECT run_id AS id FROM scenario_runs "
                   "WHERE scenario_id IN (SELECT id FROM _scenarios) UNION "
                   "SELECT analysis_run_id FROM assessment_results WHERE assessment_id=? AND analysis_run_id IS NOT NULL",
                   (analysis_id,))
        db.execute("CREATE TEMP TABLE _results AS SELECT id FROM assessment_results WHERE assessment_id = ?", (analysis_id,))
        layout = db.execute("PRAGMA user_version").fetchone()[0]
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        partial = Path(tempfile.mkdtemp(prefix=f".{_safe(analysis_id)}.partial-", dir=out_dir))
        (partial / "analysis_values").mkdir()
        files = []
        try:
            for name, table, where in TABLES:
                if table == "redispatch_reference_hours" and layout < 21:
                    continue
                source = file_name(db, table)  # the file may not have been written since its tables were renamed
                if table in ('redispatch_imports', 'redispatch_hours', 'redispatch_reference_hours', 'map_element_links', 'assets',
                             'element_assets', 'element_terminals', 'n1_times', 'variation_stages', 'variation_states') and not db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (source,)).fetchone():
                    continue  # read-only export of an older database
                schema = _schema(pa, db, source)
                path = partial / f"{name}.parquet"
                rows = _write(pa, pq, path, schema, db.execute(f"SELECT * FROM {source} WHERE {where}",
                                                                {"analysis": analysis_id}))
                files.append({"path": path.name, "table": table, "rows": rows})
                if on_file:
                    on_file(name, rows)
            value_schema = pa.schema([pa.field("series_id", pa.int64(), nullable=False),
                                      pa.field("t", pa.int64(), nullable=False), pa.field("value", pa.float64())])
            for (run_id,) in db.execute("SELECT id FROM _runs ORDER BY id").fetchall():
                path = partial / "analysis_values" / f"{_safe(run_id)}-{hashlib.sha256(run_id.encode()).hexdigest()[:16]}.parquet"
                stored = values.file_of(db, database, run_id)
                if stored is not None:  # already a Parquet file of the same columns: copied as it is
                    shutil.copyfile(stored, path)
                    rows = pq.ParquetFile(path).metadata.num_rows
                else:
                    rows = _write(pa, pq, path, value_schema, db.execute(_VALUES_SQL, (run_id,)))
                files.append({"path": f"analysis_values/{path.name}", "table": "analysis_values", "run_id": run_id,
                              "rows": rows})
                if on_file:
                    on_file(f"values {run_id}", rows)
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sweep_values'").fetchone():
                (partial / "sweep_values").mkdir()
                for result_id, name, rows in db.execute("SELECT result_id,path,rows FROM sweep_values WHERE result_id IN "
                                                        "(SELECT id FROM _results) ORDER BY result_id").fetchall():
                    path = partial / "sweep_values" / name
                    shutil.copyfile(values.folder(database) / name, path)
                    files.append({"path": f"sweep_values/{name}", "table": "sweep_values", "result_id": result_id, "rows": rows})
                    if on_file:
                        on_file(f"n-1 cells {result_id}", rows)
            for entry in files:
                path = partial / entry["path"]
                entry["bytes"] = path.stat().st_size
                entry["sha256"] = _sha256(path)
                entry["columns"] = [{"name": f.name, "type": str(f.type)} for f in pq.read_schema(path)]
            manifest = {
                "format": FORMAT,
                "format_version": FORMAT_VERSION,
                "analysis_id": analysis_id,
                "context": context or {},
                "created_at": datetime.now(timezone.utc).isoformat(),
                "source": {"file": Path(database).name, "layout_version": layout,
                           "result_schema_version": RESULT_SCHEMA_VERSION},
                "states_version": STATES_VERSION,
                "compression": {"codec": COMPRESSION, "level": COMPRESSION_LEVEL},
                "time": "epoch seconds, UTC",
                "files": files,
            }
            (partial / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            problems = verify_archive(partial)
            if problems:
                raise ArchiveError("The written archive does not verify: " + "; ".join(problems))
            for path in partial.rglob("*"):
                if path.is_file():
                    path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            partial.rename(target)
        except BaseException:
            _remove(partial)
            raise
        return target
    except (sqlite3.Error, OSError, pa.ArrowException) as exc:
        raise ArchiveError("Analysis could not be exported: " + str(exc)) from exc
    finally:
        db.close()


def _remove(path):
    """Delete a partial archive, also its read-only files."""
    if path.exists():
        for file in path.rglob("*"):
            if file.is_file():
                file.chmod(stat.S_IRUSR | stat.S_IWUSR)
        shutil.rmtree(path, ignore_errors=True)


def _manifest(path):
    try:
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"), parse_constant=reject_nonfinite_json)
    except FileNotFoundError:
        raise ArchiveError("manifest.json is missing (the archive is incomplete)") from None
    except (OSError, ValueError) as exc:
        raise ArchiveError("manifest.json is not readable JSON: " + str(exc)) from None
    if not isinstance(manifest, dict):
        raise ArchiveError("manifest.json must contain an object")
    # Archives written before the tables were renamed list the earlier names.
    for entry in manifest["files"] if isinstance(manifest.get("files"), list) else []:
        if isinstance(entry, dict) and isinstance(entry.get("table"), str):
            entry["table"] = current(entry["table"])
    problems = []
    if manifest.get("format") != FORMAT or manifest.get("format_version") not in (1, FORMAT_VERSION):
        problems.append(f"manifest format: expected {FORMAT}, version 1 or {FORMAT_VERSION}; received {manifest.get('format')}, {manifest.get('format_version')}")
    if not isinstance(manifest.get("analysis_id"), str) or not manifest["analysis_id"]:
        problems.append("manifest analysis_id is missing (expected non-empty text)")
    if not isinstance(manifest.get("files"), list) or not manifest["files"]:
        problems.append("manifest files must be a non-empty list")
    if problems:
        raise ArchiveStructureError(problems)
    return manifest


def verify_archive(path):
    """Validate structure and paths before reading any payload; then verify every checksum and schema."""
    pa, pq = _arrow()
    path = Path(path).resolve()
    from app.simulation.store import ScenarioStore
    reference = ScenarioStore(':memory:')
    try:
        manifest = _manifest(path)
        allowed = {table for _, table, _ in TABLES} | set(VALUE_FILES)
        listed = set()
        tables = set()
        problems = []
        for entry in manifest["files"]:
            if not isinstance(entry, dict):
                problems.append("invalid manifest file entry: " + str(entry))
                continue
            name = entry.get("path")
            if not isinstance(name, str) or not name.endswith(".parquet") or "\\" in name:
                problems.append("invalid Parquet file path: " + str(name))
                continue
            file = (path / name).resolve()
            if Path(name).is_absolute() or not file.is_relative_to(path) or file in listed:
                problems.append("unsafe or duplicate archive path: " + name)
                continue
            if entry.get("table") not in allowed:
                problems.append("unknown archive table: " + str(entry.get('table')))
                continue
            if entry["table"] not in VALUE_FILES and entry["table"] in tables:
                problems.append("duplicate archive table: " + entry['table'])
                continue
            owner = VALUE_FILES.get(entry["table"])
            if owner and (not isinstance(entry.get(owner), str) or not entry[owner]):
                problems.append(f'invalid value-file {owner}: ' + name)
            tables.add(entry["table"])
            listed.add(file)
            if not isinstance(entry.get("rows"), int) or entry["rows"] < 0:
                problems.append("invalid row count: " + name)
            if not isinstance(entry.get("bytes"), int) or not isinstance(entry.get("sha256"), str):
                problems.append("missing size or checksum: " + name)
                continue
            if not file.is_file():
                problems.append(f"{name} is missing")
                continue
            if file.stat().st_size != entry["bytes"]:
                problems.append(f"{name} has another size than recorded")
            elif _sha256(file) != entry["sha256"]:
                problems.append(f"{name} was changed (checksum)")
            else:
                try:
                    with pq.ParquetFile(file) as parquet:
                        if parquet.metadata.num_rows != entry.get("rows"):
                            problems.append(f"{name} has another row count than recorded")
                        columns = [{"name": f.name, "type": str(f.type)} for f in parquet.schema_arrow]
                        if columns != entry.get("columns"):
                            problems.append(f"{name} schema differs from manifest: expected {entry.get('columns')}; received {columns}")
                        expected = _schema(pa, reference.db, entry['table'])
                        if not parquet.schema_arrow.equals(expected, check_metadata=False):
                            problems.append(f"{name}: expected backend schema {expected}; received {parquet.schema_arrow}")
                except (pa.ArrowException, OSError) as exc:
                    problems.append(f'{name}: {exc}')
        optional_v1 = {"study_catalog", "calculation_jobs", "scenario_cells", "lodf", "lodf_undefined"}
        required = {table for _, table, _ in TABLES} - {"evaluations", "unresolved_rows", "redispatch_imports", "redispatch_hours", "redispatch_reference_hours", "map_element_links", "n1_pairs", "assets", "element_assets", "element_terminals", "n1_times", "variation_stages", "variation_states"}
        source = manifest.get('source')
        layout = source.get('layout_version') if isinstance(source, dict) else None
        from app.simulation.store import LAYOUT_VERSION
        for field, actual, expected, valid in (
            ('source.layout_version', layout, f'{OLDEST_LAYOUT}..{LAYOUT_VERSION}',
             isinstance(layout, int) and OLDEST_LAYOUT <= layout <= LAYOUT_VERSION),
            ('source.result_schema_version', source.get('result_schema_version') if isinstance(source, dict) else None,
             list(READABLE_SCHEMAS), isinstance(source, dict) and source.get('result_schema_version') in READABLE_SCHEMAS),
            ('states_version', manifest.get('states_version'), list(READABLE_STATES), manifest.get('states_version') in READABLE_STATES),
        ):
            if not valid:
                problems.append(f'manifest.{field}: expected {expected}; received {actual}')
        if isinstance(layout, int) and layout >= 18:
            required |= {'redispatch_imports', 'redispatch_hours'}
        if isinstance(layout, int) and layout >= 20:
            required.add("map_element_links")
        if isinstance(layout, int) and layout >= 21:
            required.add("redispatch_reference_hours")
        if isinstance(layout, int) and layout >= 22:
            required.add("n1_pairs")
        if isinstance(layout, int) and layout >= 24:
            required |= {"assets", "element_assets"}
        if isinstance(layout, int) and layout >= 25:
            required.add("element_terminals")
        if isinstance(layout, int) and layout >= 27:
            required.add("n1_times")
        if isinstance(layout, int) and layout >= 29:
            required |= {"variation_stages", "variation_states"}
        if manifest["format_version"] == 1:
            required -= optional_v1
        if required - tables:
            problems.append("missing tables: " + ", ".join(sorted(required - tables)))
        problems.extend(f"{p.relative_to(path)} is not listed in the manifest"
                        for p in path.rglob("*.parquet") if p.resolve() not in listed)
        return problems
    except (ArchiveError, OSError, ValueError, KeyError, TypeError, pa.ArrowException) as exc:
        return exc.problems if isinstance(exc, ArchiveStructureError) else [str(exc)]
    finally:
        reference.close()


def import_analysis(archive, database, on_file=None):
    """Restore into a NEW SQLite database in bounded batches, without rerunning analysis.

    Publish only after schema, relationships and integrity checks pass. Never overwrite an existing file.
    Version 1 archives can be reopened; their omitted evaluation caches are rebuilt on demand.
    """
    pa, pq = _arrow()
    from app.simulation.store import ScenarioStore, LAYOUT_VERSION

    archive = Path(archive).expanduser().resolve()
    target = Path(database).expanduser()
    if not target.is_absolute():
        raise ArchiveError("Use an absolute path for the restored database.")
    if target.exists() or values.folder(target).exists():
        raise ArchiveError("The restore destination or its values folder exists; choose a new database path.")
    problems = verify_archive(archive)
    if problems:
        from app.core.validation import archive_error
        raise ArchiveValidationError(archive_error(archive, problems).report)
    manifest = _manifest(archive)
    source = manifest.get("source", {})
    if not isinstance(source, dict):
        raise ArchiveError("Invalid archive source metadata.")
    if (not isinstance(source.get("layout_version"), int)
            or not OLDEST_LAYOUT <= source["layout_version"] <= LAYOUT_VERSION
            or source.get("result_schema_version") not in READABLE_SCHEMAS
            or manifest.get("states_version") not in READABLE_STATES):
        raise ArchiveError("Incompatible archive schema or states version. Use a matching dashboard version.")
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".restore-", suffix=".sqlite3", dir=target.parent)
    os.close(descriptor)
    db = None
    published_values = False
    published_database = False
    try:
        store = ScenarioStore(temporary)
        db = store.db
        db.execute("PRAGMA journal_mode=DELETE")
        db.execute("BEGIN")
        db.execute("PRAGMA defer_foreign_keys=ON")
        for entry in manifest["files"]:
            table = entry["table"]  # allowlisted by verification; columns checked against the local schema
            expected = _schema(pa, db, table)
            with pq.ParquetFile(archive / entry["path"]) as parquet:
                if not parquet.schema_arrow.equals(expected, check_metadata=False):
                    raise ArchiveError(f"Incompatible columns or types in {entry['path']}.")
                if table in VALUE_FILES:
                    # Keep the already verified immutable file. Do not expand millions of values into SQLite.
                    owner = entry[VALUE_FILES[table]]
                    name = hashlib.sha256(owner.encode()).hexdigest() + '.parquet'
                    base = values.folder(temporary)
                    base.mkdir(exist_ok=True)
                    dest = base / name
                    shutil.copyfile(archive / entry['path'], dest)
                    if _sha256(dest) != entry['sha256']:
                        raise ArchiveError('Value file changed during restoration: ' + entry['path'])
                    dest.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
                    db.execute(f"INSERT INTO {'run_values' if table == 'analysis_values' else table} VALUES(?,?,?,?,?,?)",
                               (owner, 'parquet', name, entry['rows'], entry['bytes'], entry['sha256']))
                    if on_file:
                        on_file(entry['path'], entry['rows'])
                    continue
                columns = ",".join('"' + f.name + '"' for f in expected)
                placeholders = ",".join("?" for _ in expected)
                sql = f'INSERT INTO "{table}" ({columns}) VALUES ({placeholders})'
                for batch in parquet.iter_batches(batch_size=16_384):
                    db.executemany(sql, zip(*(column.to_pylist() for column in batch.columns)))
            if on_file:
                on_file(entry["path"], entry["rows"])
        if manifest["format_version"] == 1:
            db.execute("INSERT INTO calculation_jobs(id,kind,payload,status,created_at) "
                       "SELECT id,'restored','{}','completed',created_at FROM scenarios")
        owners = db.execute("SELECT id FROM assessments").fetchall()
        if [row[0] for row in owners] != [manifest["analysis_id"]]:
            raise ArchiveError("Archive must contain exactly its declared analysis.")
        if db.execute("SELECT 1 FROM scenarios WHERE analysis_id IS NOT ? LIMIT 1",
                      (manifest["analysis_id"],)).fetchone():
            raise ArchiveError("Archive contains scenarios from another analysis.")
        if db.execute("SELECT 1 FROM redispatch_hours h JOIN redispatch_imports i ON i.id=h.import_id "
                      "LEFT JOIN scenarios s ON s.id=h.scenario_id "
                      "LEFT JOIN elements e ON e.assessment_id=i.analysis_id AND e.element_id=h.element_id "
                      "WHERE s.analysis_id IS NOT i.analysis_id OR e.class_name IS NULL "
                      "OR e.class_name NOT IN ('ElmSym','ElmGenstat','ElmPvsys') LIMIT 1").fetchone():
            raise ArchiveError('Archive contains foreign Redispatch scenarios or generators.')
        if db.execute("SELECT 1 FROM redispatch_reference_hours h JOIN redispatch_imports i ON i.id=h.import_id "
                      "LEFT JOIN elements e ON e.assessment_id=i.analysis_id AND e.element_id=h.element_id "
                      "WHERE e.class_name IS NULL OR e.class_name NOT IN ('ElmSym','ElmGenstat','ElmPvsys') "
                      "OR NOT EXISTS(SELECT 1 FROM scenario_runs sr JOIN scenarios s ON sr.scenario_id=s.id "
                      "WHERE s.analysis_id=i.analysis_id AND sr.kind='REF' AND sr.run_id=h.run_id) LIMIT 1").fetchone():
            raise ArchiveError('Archive contains foreign Redispatch reference runs or generators.')
        from decimal import Decimal, InvalidOperation
        from app.simulation.redispatch import _decimal, product
        try:
            for energy, price, cost in db.execute('SELECT energy_mwh,price_eur_per_mwh,cost_eur FROM redispatch_hours '
                                                 'UNION ALL SELECT energy_mwh,price_eur_per_mwh,cost_eur FROM redispatch_reference_hours'):
                e, p, c = _decimal(energy), _decimal(price), Decimal(cost)
                if not c.is_finite() or product(e,p) != c:
                    raise ValueError()
        except (InvalidOperation, ValueError):
            raise ArchiveError('Archive contains invalid Redispatch costs.') from None
        if db.execute("SELECT 1 FROM assessment_results WHERE analysis_run_id IS NOT NULL "
                      "AND analysis_run_id NOT IN (SELECT id FROM analysis_runs) LIMIT 1").fetchone():
            raise ArchiveError("Archive has a native result with a missing analysis run.")
        runs = {row[0] for row in db.execute("SELECT id FROM analysis_runs")}
        value_runs = [e.get("run_id") for e in manifest["files"] if e["table"] == "analysis_values"]
        if set(value_runs) != runs or len(value_runs) != len(runs):
            raise ArchiveError("Missing or duplicate run value files.")
        for run in runs:
            invalid = values.query(db, run,
                'SELECT 1 FROM analysis_values v LEFT JOIN analysis_series s ON s.id=v.series_id '
                'WHERE s.id IS NULL OR s.run_id<>? OR v.t IS NULL LIMIT 1', (run,))
            duplicate = values.query(db, run,
                'SELECT 1 FROM analysis_values GROUP BY series_id,t HAVING COUNT(*)>1 LIMIT 1')
            if invalid or duplicate:
                raise ArchiveError('Invalid, foreign or duplicate values in run ' + run)
        swept = {row[0] for row in db.execute("SELECT result_id FROM sweep_values")}
        if {row[0] for row in db.execute("SELECT DISTINCT result_id FROM n1_times")} - swept:
            raise ArchiveError("Missing n-1 cell files.")
        for result_id in swept:
            found = sweeps.faults(db, result_id)
            if any(found[name][0] for name in ("t", "state", "column_id", "contingency_id", "duplicate")):
                raise ArchiveError("Invalid, foreign or duplicate n-1 cells in result " + result_id)
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ArchiveError("Archive has missing or incompatible record references.")
        db.commit()
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ArchiveError("Restored database failed its integrity check.")
        from app.analysis.checked import file_of
        from app.analysis.validation import inspect_database
        from app.core.validation import require_valid
        checked = dict(inspect_database(temporary, manifest['analysis_id']))
        checked.update(source=str(archive), file=archive.name)
        require_valid(checked)
        db.close()
        db = None
        # The destination lock coordinates a concurrent restore/import. Publish files first, SQLite last;
        # no visible database ever references an incomplete folder.
        with serialized(target):
            if target.exists() or values.folder(target).exists():
                raise ArchiveError('The restore destination exists; choose a new database path.')
            if values.folder(temporary).exists():
                values.folder(temporary).rename(values.folder(target))
                published_values = True
            os.link(temporary, target)  # exclusive publication
            published_database = True
        if file_of(temporary).exists():
            os.replace(file_of(temporary), file_of(target))  # what the check just found, for the first start
        return {"path": str(target.resolve()), "analysis_id": manifest["analysis_id"],
                "context": manifest.get("context", {})}
    except DataValidationError:
        raise
    except (sqlite3.Error, OSError, ValueError, ImportBusy, pa.ArrowException) as exc:
        raise ArchiveError("Archive could not be restored: " + str(exc)) from exc
    finally:
        if db is not None:
            db.close()
        if values.folder(temporary).exists():
            _remove(values.folder(temporary))
        if published_values and not published_database:
            _remove(values.folder(target))
        for suffix in ("", "-wal", "-shm", "-journal", ".checked.json"):
            Path(temporary + suffix).unlink(missing_ok=True)
