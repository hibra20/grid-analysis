"""The raw QDS values of a run: one immutable Parquet file per run, read with DuckDB (decision E2, docs/STORAGE.md).

SQLite keeps everything else (analyses, scenarios, series, elements, limits and the summaries written at import);
`run_values` says which runs have their values in Parquet. Runs imported before keep their values in the SQLite
table `analysis_values` and are read from there, so every reader asks `query()` and gets the same rows either way.

Layout of a run file (`<database>.values/<run id>.parquet`): columns `series_id`, `t` (epoch seconds UTC), `value`
(NULL: no valid value), ZSTD. Row groups hold up to SERIES_PER_GROUP series over one BLOCK_SECONDS block of time,
sorted by series and time, so a query for one series over a year reads one row group per block and a query for every
element at one time reads one block; the min/max statistics of each row group let DuckDB skip the rest.

Writing (the bridge, inside PowerFactory) needs pyarrow; reading (the dashboard) needs duckdb and pyarrow.
"""

import hashlib
import json
import os
import sqlite3
import stat
import threading
import tempfile
import uuid
from contextlib import contextmanager, nullcontext
from collections import namedtuple
from pathlib import Path

from app.core.cache import TTLCache
from concurrent.futures import ThreadPoolExecutor
from app.simulation.names import EARLIER

SERIES_PER_GROUP = 1000
BLOCK_SECONDS = 7 * 86400
COMPRESSION = "zstd"
SUFFIX = ".values"

TABLE = """
    -- Runs whose raw values live in a Parquet file instead of analysis_values (path relative to <database>.values).
    CREATE TABLE IF NOT EXISTS run_values (
        run_id TEXT PRIMARY KEY REFERENCES analysis_runs(id), format TEXT NOT NULL, path TEXT NOT NULL,
        rows INTEGER NOT NULL, bytes INTEGER NOT NULL, sha256 TEXT NOT NULL
    );
"""


def folder(database):
    """Folder of the value files of a results database: <name>.values next to it."""
    path = Path(database)
    return path.with_name(path.stem + SUFFIX)


class ParquetUnavailable(RuntimeError):
    """pyarrow cannot be imported in this Python."""


def _arrow():
    try:
        import pyarrow
        import pyarrow.parquet
    except ImportError as error:
        raise ParquetUnavailable(
            "The results need pyarrow (Parquet). Use a Python like backend/.venv (same version, 64-bit) or install "
            "pyarrow into it: " + str(error)) from None
    return pyarrow, pyarrow.parquet


def check_writer():
    """Raise ParquetUnavailable now, before a calculation, when values could not be written."""
    _arrow()


def value_schema(pa):
    return pa.schema([
        pa.field("series_id", pa.int64(), nullable=False),
        pa.field("t", pa.int64(), nullable=False),
        pa.field("value", pa.float64()),
    ])


class ValueWriter:
    """Streams the values of one run into its Parquet file while the bridge reads the series of the run.

    Series arrive one after the other in id order; every SERIES_PER_GROUP series are cut into time blocks and written
    as row groups. Nothing is visible before `close()`: the file is written as .partial and renamed, then made
    read-only.
    """

    def __init__(self, database, run_id):
        self.pa, self.pq = _arrow()
        self.base = folder(database)
        self.base.mkdir(parents=True, exist_ok=True)
        self.name = f"{run_id}.parquet"
        self.target = self.base / self.name
        self.partial = self.base / (self.name + ".partial")
        self.schema = value_schema(self.pa)
        self.writer = self.pq.ParquetWriter(self.partial, self.schema, compression=COMPRESSION, write_statistics=True)
        self.pending = []  # (series_id, values)
        self.rows = 0
        self.run_id = run_id
        self.sidecars = []

    def add(self, series_id, timestamps, values):
        if not self.pending:
            self.stamps = self.pa.array(timestamps, self.pa.int64())
            self.blocks = self._blocks(timestamps)
        self.pending.append((series_id, values if isinstance(values, self.pa.Array) else self.pa.array(values, self.pa.float64())))
        if len(self.pending) >= SERIES_PER_GROUP:
            self._flush()

    @staticmethod
    def _blocks(stamps):
        """(start, count) of every BLOCK_SECONDS block of the run's time axis."""
        blocks, start = [], 0
        while start < len(stamps):
            limit = stamps[start] - stamps[start] % BLOCK_SECONDS + BLOCK_SECONDS
            end = start
            while end < len(stamps) and stamps[end] < limit:
                end += 1
            blocks.append((start, end - start))
            start = end
        return blocks

    def _flush(self):
        if not self.pending:
            return
        pa = self.pa
        for start, count in self.blocks:
            ids = pa.concat_arrays([pa.repeat(pa.scalar(series_id, pa.int64()), count) for series_id, _v in self.pending])
            ts = pa.concat_arrays([self.stamps.slice(start, count)] * len(self.pending))
            vs = pa.concat_arrays([values.slice(start, count) for _id, values in self.pending])
            self.writer.write_table(pa.table([ids, ts, vs], schema=self.schema), row_group_size=len(ids) or 1)
            self.rows += len(ids)
        self.pending = []

    def close(self, db=None, metadata=None):
        """Finish the file; returns the row of run_values (without run_id).

        With `db` (the bridge's connection, inside the run's transaction) the run's series, elements and limits are
        written beside it as well, so a reader loads them straight into DuckDB instead of copying rows from SQLite
        (100,000 elements: 1.6 s less on the first request of a run).
        """
        self._flush()
        self.writer.close()
        if db is not None:
            self._write_sidecars(db, metadata)
        digest = checksum(self.partial)
        size = self.partial.stat().st_size
        os.replace(self.partial, self.target)
        self.target.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        return "parquet", self.name, self.rows, size, digest

    def _write_sidecars(self, db, metadata=None):
        for table, sql in _METADATA.items():
            rows = metadata[table] if metadata is not None else db.execute(sql, (self.run_id,)).fetchall()
            side = self.base / sidecar(self.name, table)
            self.pq.write_table(_metadata_table(self.pa, table, rows), side,
                                compression=COMPRESSION)
            side.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            self.sidecars.append(side)

    def abort(self):
        """Remove whatever was written (before or after close): the run is not stored."""
        try:
            self.writer.close()
        except Exception:
            pass
        self.partial.unlink(missing_ok=True)
        for file in [self.target, *self.sidecars]:
            if file.exists():
                file.chmod(stat.S_IRUSR | stat.S_IWUSR)
                file.unlink()


def checksum(path):
    """SHA-256 of a file, read in 1 MiB chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def sidecar(name, table):
    """File of one metadata table of a run beside its value file: <run>.<table>.parquet."""
    return name[:-len(".parquet")] + f".{table}.parquet"


def sidecar_names(name, table):
    """Every file name one metadata table of a run can have: the current one first, then the earlier table name."""
    return [sidecar(name, known) for known in (table, EARLIER.get(table)) if known]


def find_sidecar(base, name, table):
    """The metadata file of a run as it lies in `base`; the current name when there is none."""
    files = [base / known for known in sidecar_names(name, table)]
    return next((file for file in files if file.exists()), files[0])


def remove(database, path):
    """Delete the value file of a run and its metadata files (a run that is replaced or deleted)."""
    for name in [path, *(known for table in _METADATA for known in sidecar_names(path, table))]:
        file = folder(database) / name
        if file.exists():
            file.chmod(stat.S_IRUSR | stat.S_IWUSR)
            file.unlink()


def _row_type(names):
    """A tuple type for one result: rows readable by position and by column name, like sqlite3.Row, at the cost of
    a plain tuple per row (100,000 rows: about 10 ms instead of 60 ms for an object per row)."""
    index = {name: i for i, name in enumerate(names)}

    class Row(namedtuple("Row", [f"c{i}" for i in range(len(names))])):
        __slots__ = ()

        def __getitem__(self, key):
            return tuple.__getitem__(self, index[key] if isinstance(key, str) else key)

        def keys(self):
            return list(index)
    return Row


# One shared DuckDB instance, with one cached schema per run file (at most 32). A schema holds immutable metadata
# and a view on Parquet. Queries use independent cursors; eviction drops a schema after its active queries finish.
_ENGINES = TTLCache(max_entries=32, ttl_seconds=3600)
# Small selections (the generators of the map, one equipment) at one time: the row group of that week is decoded anyway,
# so its whole block is kept and the next hours of the week (time slider, arrow keys) are answered from memory.
# Keyed by the file's identity, so a replaced run file is never answered from an old block.
_BLOCKS = TTLCache(max_entries=96, ttl_seconds=900, max_bytes=32*1024*1024,
                   size_of=lambda block: 64+sum(64+144*len(row) for row in block.values()))
BLOCK_CACHE_IDS = 1000
_INSTANCE_LOCK = threading.Lock()
_INSTANCE = None
_INSTANCE_TEMP = None
_METADATA_COLUMNS = {
    "analysis_series": ("id", "run_id", "metric_id", "element_id"),
    "analysis_elements": ("run_id", "id", "name", "className", "type", "path"),
    "element_limits": ("run_id", "element_id", "metric_id", "lower", "upper"),
}
_METADATA = {
    "analysis_series": "SELECT id, run_id, metric_id, element_id FROM analysis_series WHERE run_id = ?",
    "analysis_elements": "SELECT run_id, id, name, className, type, path FROM analysis_elements WHERE run_id = ?",
    "element_limits": "SELECT run_id, element_id, metric_id, lower, upper FROM element_limits WHERE run_id = ?",
}


def _metadata_table(pa, table, rows):
    names = _METADATA_COLUMNS[table]
    columns = list(zip(*rows)) if rows else [[] for _ in names]
    types = [pa.int64() if table == 'analysis_series' and name == 'id' else
             pa.float64() if name in ('lower', 'upper') else pa.string() for name in names]
    return pa.table({name: pa.array(column, type=kind) for name, column, kind in zip(names, columns, types)})


def _location(db, run_id):
    try:
        row = db.execute("SELECT path FROM run_values WHERE run_id = ?", (run_id,)).fetchone()
    except sqlite3.OperationalError:  # a results file without the PowerFactory tables: values only in SQLite
        return None
    return row[0] if row else None


def sqlite_in(column):
    """`column IN (…)` over a JSON list bound as one parameter: no SQLite variable limit (32,766) for 30,000 ids."""
    return column + " IN (SELECT value FROM json_each(?))"


class IdList(tuple):
    """Any number of ids bound as ONE parameter of :func:`query`; the SQL says ``column IN IDS`` (see :data:`IDS`).

    :func:`query` turns it into the form of the engine that actually runs the query: a JSON list read by json_each
    in SQLite, a list read by unnest in DuckDB. So neither SQLite's variable limit (32,766) nor a huge SQL text
    applies to 30,000 ids. Must not be empty."""


IDS = "__IDS__"


def _bind_id_lists(sql, params, sqlite):
    if not any(isinstance(p, IdList) for p in params):
        return sql, params
    if sql.count(IDS) != sum(isinstance(p, IdList) for p in params):
        raise ValueError("every IdList parameter needs exactly one IDS marker in the SQL")
    sql = sql.replace(IDS, "(SELECT value FROM json_each(?))" if sqlite else "(SELECT unnest(?))")
    return sql, tuple((json.dumps(list(p)) if sqlite else list(p)) if isinstance(p, IdList) else p for p in params)


def _instance():
    """One DuckDB instance, with a shared memory/thread budget, for every cached run."""
    global _INSTANCE, _INSTANCE_TEMP
    with _INSTANCE_LOCK:
        if _INSTANCE is None:
            import duckdb
            _INSTANCE_TEMP = tempfile.TemporaryDirectory(prefix='grid-values-')
            _INSTANCE = duckdb.connect(config={'threads':min(4,os.cpu_count() or 1), 'memory_limit':'512MB',
                                              'temp_directory':_INSTANCE_TEMP.name})
    return _INSTANCE


class _Engine:
    def __init__(self):
        self.schema = "run_" + uuid.uuid4().hex
        self.connection = _instance().cursor()
        self.connection.execute(f'CREATE SCHEMA {self.schema}')
        self.connection.execute(f"SET schema='{self.schema}'")

    def cursor(self):
        cursor = self.connection.cursor()
        cursor.execute(f"SET schema='{self.schema}'")
        return cursor

    def __del__(self):
        # Cache eviction releases metadata only after the last active query lets go of this engine.
        try:
            self.connection.execute(f'DROP SCHEMA {self.schema} CASCADE')
            self.connection.close()
        except Exception:
            pass


def _engine(db, database, run_id, path, digest, lock=None):
    def build():
        pa, _pq = _arrow()
        engine = _Engine()
        con = engine.connection
        file = (folder(database) / path).as_posix().replace("'", "''")
        con.execute(f"CREATE VIEW analysis_values AS SELECT * FROM read_parquet('{file}')")
        for table, sql in _METADATA.items():
            side = find_sidecar(folder(database), path, table)
            if side.exists():
                name = side.as_posix().replace("'", "''")
                con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_parquet('{name}')")
                continue
            with lock if lock is not None else nullcontext():
                rows = db.execute(sql, (run_id,)).fetchall()
            arrow = _metadata_table(pa, table, rows)
            con.register("_load", arrow)
            con.execute(f"CREATE TABLE {table} AS SELECT * FROM _load")
            con.unregister("_load")
        return engine
    file = folder(database) / path
    identity = file.stat()
    db_identity = Path(database).stat()
    key = (str(database), db_identity.st_dev, db_identity.st_ino, run_id, path, digest,
           identity.st_ino, identity.st_mtime_ns, identity.st_size)
    # TTLCache coalesces only identical keys; different runs build independently.
    return _ENGINES.get_or_compute(key, build)


def database_of(db):
    """File of an open SQLite connection (its main database)."""
    return next(row[2] for row in db.execute("PRAGMA database_list") if row[1] == "main")


@contextmanager
def _query_cursor(db, run_id, sql, params, lock):
    guard = lock if lock is not None else nullcontext()
    with guard:
        path = _location(db, run_id) if run_id else None
        if path is None:
            cursor = db.execute(*_bind_id_lists(sql, tuple(params), True))
            try:
                yield cursor, True
            finally:
                cursor.close()
            return
        database = database_of(db)
        digest = db.execute("SELECT sha256 FROM run_values WHERE run_id=?", (run_id,)).fetchone()[0]
    engine = _engine(db, database, run_id, path, digest, lock)
    cursor = engine.cursor()
    sql, params = _bind_id_lists(sql, tuple(params), False)
    try:
        cursor.execute(sql, list(params))
        yield cursor, False
    finally:
        cursor.close()


def iter_query(db, run_id, sql, params=(), *, batch_size=16384, lock=None, named=True):
    """Bounded raw query stream on either engine. Close the generator when stopping iteration early."""
    if not 1 <= batch_size <= 1_000_000:
        raise ValueError('batch_size must be between 1 and 1000000')
    with _query_cursor(db, run_id, sql, params, lock) as (cursor, sqlite):
        row_type = None if sqlite or not named else _row_type([d[0] for d in cursor.description])
        while True:
            batch = cursor.fetchmany(batch_size)
            if not batch:
                break
            yield from batch if row_type is None else map(row_type._make, batch)


def query(db, run_id, sql, params=(), lock=None, *, named=True):
    """Query one run in SQLite or Parquet. `lock` guards only the shared SQLite connection, never DuckDB work."""
    return list(iter_query(db, run_id, sql, params, lock=lock, named=named))


def query_arrow(db, run_id, sql, params=()):
    """A query of a Parquet run as an Arrow table (DuckDB SQL); None when the run's values are in SQLite."""
    path = _location(db, run_id) if run_id else None
    if path is None:
        return None
    digest = db.execute("SELECT sha256 FROM run_values WHERE run_id=?", (run_id,)).fetchone()[0]
    sql, params = _bind_id_lists(sql, params, False)
    cursor = _engine(db, database_of(db), run_id, path, digest).cursor()
    try:
        # A relation straight to Arrow: no extra copy of the rows through the DB-API result.
        return cursor.sql(sql, params=list(params)).to_arrow_table()
    finally:
        cursor.close()


def numeric_block(db, run_id, timestamps, series_ids):
    """Native samples as Arrow columns on both storage generations, bounded to the requested block."""
    pa, _ = _arrow()
    schema = pa.schema([('series_id', pa.int64()), ('t', pa.int64()), ('value', pa.float64())])
    ids = sorted(set(sid for sid in series_ids if sid is not None))
    if not ids or not timestamps:
        return pa.Table.from_batches([], schema=schema)
    sql = ('SELECT series_id,t,value FROM analysis_values WHERE t BETWEEN ? AND ? AND t IN ' + IDS +
           ' AND series_id BETWEEN ? AND ? AND series_id IN ' + IDS)
    params = (min(timestamps), max(timestamps), IdList(timestamps), ids[0], ids[-1], IdList(ids))
    file = file_of(db, database_of(db), run_id)
    if file is not None:
        text, bound = _bind_id_lists(sql.replace('analysis_values', 'read_parquet(?)'), (str(file), *params), False)
        with _instance().cursor() as cursor:
            return cursor.sql(text, params=list(bound)).to_arrow_table()
    with _query_cursor(db, run_id, sql, params, None) as (cursor, sqlite):
        batches = []
        while batch := cursor.fetchmany(16384):
            batches.append(pa.RecordBatch.from_arrays(
                [pa.array(c, type=f.type) for c, f in zip(zip(*batch), schema)], schema=schema))
        return pa.Table.from_batches(batches, schema=schema)


def file_of(db, database, run_id):
    """Path of the run's value file, or None when its values are in SQLite."""
    path = _location(db, run_id)
    return None if path is None else folder(database) / path


def series_window(db, run_id, element_id, metric, start, end, limit=None, lock=None):
    """Resolve one numeric series in SQLite so Parquet can prune by series and time directly."""
    predicates = ["series_id=?"]
    bounds = []
    for operator, bound in ((">=", start), ("<=", end)):
        if bound is not None:
            predicates.append("t " + operator + " ?")
            bounds.append(bound)
    tail = " WHERE " + " AND ".join(predicates) + " ORDER BY t" + (" LIMIT ?" if limit is not None else "")
    with lock if lock is not None else nullcontext():
        series = db.execute("SELECT id FROM analysis_series WHERE run_id=? AND element_id=? AND metric_id=?",
                            (run_id, element_id, metric)).fetchone()
        if series is None:
            return []
        params = [series[0], *bounds]
        if limit is not None:
            params.append(limit)
        file = file_of(db, database_of(db), run_id)
        if file is None:
            return db.execute("SELECT t,value FROM analysis_values" + tail, params).fetchall()
    with _instance().cursor() as cursor:
        return cursor.execute("SELECT t,value FROM read_parquet(?)" + tail, [str(file), *params]).fetchall()


def runs_differ(db, run_id, other_run_id, start, end):
    """Whether any figure both runs hold differs at a time step in [start, end); missing values do not count."""
    pairs = db.execute(
        "SELECT a.id, b.id FROM analysis_series a JOIN analysis_series b "
        "ON b.element_id=a.element_id AND b.metric_id=a.metric_id WHERE a.run_id=? AND b.run_id=?",
        (run_id, other_run_id)).fetchall()
    database = database_of(db)
    files = [file_of(db, database, run) for run in (run_id, other_run_id)]
    if files[0] is None or files[1] is None:
        return db.execute(
            "SELECT 1 FROM analysis_series a JOIN analysis_series b ON b.element_id=a.element_id AND "
            "b.metric_id=a.metric_id AND b.run_id=? JOIN analysis_values x ON x.series_id=a.id "
            "JOIN analysis_values y ON y.series_id=b.id AND y.t=x.t "
            "WHERE a.run_id=? AND x.t>=? AND x.t<? AND x.value<>y.value LIMIT 1",
            (other_run_id, run_id, start, end)).fetchone() is not None
    import pyarrow as pa
    with _instance().cursor() as cursor:
        cursor.register("run_pairs", pa.table({"a": [a for a, _ in pairs], "b": [b for _, b in pairs]}))
        return cursor.execute(
            "SELECT 1 FROM read_parquet(?) x JOIN run_pairs p ON p.a=x.series_id "
            "JOIN read_parquet(?) y ON y.series_id=p.b AND y.t=x.t "
            "WHERE x.t>=? AND x.t<? AND y.t>=? AND y.t<? AND x.value<>y.value LIMIT 1",
            [str(files[0]), str(files[1]), start, end, start, end]).fetchone() is not None


def samples_at(db, run_id, t, series_ids):
    """Read just the requested numeric series keys at one time. IDs belong to run_id."""
    if not series_ids:
        return {}
    ids = list(series_ids)
    file = file_of(db, database_of(db), run_id)
    if file is not None:
        return parquet_samples_at(file, t, ids)
    found = {}
    for batch in _id_batches(ids):
        marks = ",".join("?" for _ in batch)
        found.update(db.execute(f"SELECT series_id,value FROM analysis_values WHERE t=? AND series_id IN ({marks})",
                                (t, *batch)))
    return found


def parquet_samples_at(file, t, ids):
    """The requested series of one Parquet run file at time t. Touches no SQLite connection, so several runs can be
    read in parallel threads (DuckDB releases the GIL while it reads)."""
    ids = list(ids)
    if not ids:
        return {}
    if len(ids) <= BLOCK_CACHE_IDS:
        return _block_samples(file, t, ids).get(t, {})
    # The range also lets Parquet skip row groups. This lookup needs no metadata
    # tables in DuckDB, even on the very first request of the run.
    low, high = min(ids), max(ids)
    with _instance().cursor() as cursor:
        if len(ids) >= 256 and high - low + 1 <= 2 * len(ids):
            # Dense map selections already cover most of the range. Avoid binding
            # thousands of individual parameters while still returning only requested IDs.
            wanted = set(ids)
            rows = cursor.execute("SELECT series_id,value FROM read_parquet(?) WHERE t=? AND series_id BETWEEN ? AND ?",
                                  (str(file), t, low, high)).fetchall()
            return {sid: v for sid, v in rows if sid in wanted}
        return dict(cursor.execute(
            "SELECT series_id, value FROM read_parquet(?) WHERE t=? AND series_id BETWEEN ? AND ? "
            "AND series_id IN (SELECT unnest(?))", [str(file), t, low, high, ids],
        ).fetchall())


def _block_samples(file, t, ids):
    """{t: {series_id: value}} of the requested series over the BLOCK_SECONDS block that holds t (cached)."""
    ids = sorted(set(ids))
    identity = os.stat(file)
    block = t // BLOCK_SECONDS
    key = (str(file), identity.st_ino, identity.st_mtime_ns, identity.st_size, block, tuple(ids))

    def read():
        by_time = {}
        with _instance().cursor() as cursor:
            rows = cursor.execute(
                "SELECT t, series_id, value FROM read_parquet(?) WHERE t BETWEEN ? AND ? AND series_id BETWEEN ? AND ? "
                "AND series_id IN (SELECT unnest(?))",
                [str(file), block * BLOCK_SECONDS, (block + 1) * BLOCK_SECONDS - 1, ids[0], ids[-1], ids]).fetchall()
        for time_, sid, value in rows:
            by_time.setdefault(time_, {})[sid] = value
        return by_time
    return _BLOCKS.get_or_compute(key, read)


def element_values_at_runs(db, runs, metric, t, elements):
    """element_values_at for several runs at once: the SQLite lookups one after the other, the Parquet reads of all
    runs in parallel. {run_id: {element_id: value}}."""
    plans, found = [], {}
    for run_id in dict.fromkeys(r for r in runs if r):
        series = {}
        for batch in _id_batches(elements):
            marks = ",".join("?" for _ in batch)
            series.update(db.execute(
                f"SELECT id,element_id FROM analysis_series WHERE run_id=? AND metric_id=? AND element_id IN ({marks})",
                (run_id, metric, *batch)))
        file = file_of(db, database_of(db), run_id) if series else None
        if file is None:
            found[run_id] = {series[sid]: value for sid, value in samples_at(db, run_id, t, series).items()}
        else:
            plans.append((run_id, file, series))
    if plans:
        with ThreadPoolExecutor(max_workers=min(8, len(plans))) as pool:
            for (run_id, _file, series), samples in zip(plans, pool.map(lambda p: parquet_samples_at(p[1], t, p[2]), plans)):
                found[run_id] = {series[sid]: value for sid, value in samples.items()}
    return found


def _id_batches(ids):
    # Also supported by SQLite builds with the historical 999-variable limit.
    for start in range(0, len(ids), 900):
        yield ids[start:start + 900]


def element_values_at(db, run_id, metric, t, elements):
    """One exact sample per selected element, across both storage formats."""
    if not run_id or not elements:
        return {}
    series = {}
    for batch in _id_batches(elements):
        marks = ",".join("?" for _ in batch)
        series.update(db.execute(
            f"SELECT id,element_id FROM analysis_series WHERE run_id=? AND metric_id=? AND element_id IN ({marks})",
            (run_id, metric, *batch)))
    return {series[sid]: value for sid, value in samples_at(db, run_id, t, series).items()}


def iter_samples(db, *, run_id=None, scenario_id=None, start=None, end=None, batch_size=16384):
    """Complete counterpart of SQLite's v_samples, streamed in bounded batches over both storage formats.

    Returns dictionaries with the same columns as v_samples. Bounds are UTC epoch seconds [start, end).
    Shared runs appear once per linked scenario, as in v_samples; an unlinked run appears as REF. The caller
    owns the SQLite connection and, for a stable export during an import, should hold a read transaction.
    """
    from datetime import datetime, timezone
    from app.simulation.grids import grid_name

    if not 1 <= batch_size <= 1_000_000:
        raise ValueError('batch_size must be between 1 and 1000000')
    runs = db.execute('SELECT id FROM analysis_runs' + (' WHERE id=?' if run_id is not None else '') + ' ORDER BY id',
                      (run_id,) if run_id is not None else ()).fetchall()
    for (run,) in runs:
        contexts = db.execute('SELECT s.id,s.name,r.kind FROM scenario_runs r JOIN scenarios s ON s.id=r.scenario_id '
                              'WHERE r.run_id=? ORDER BY s.id', (run,)).fetchall() or [(None, None, 'REF')]
        if scenario_id is not None:
            contexts = [c for c in contexts if c[0] == scenario_id]
        if not contexts:
            continue
        units = dict(db.execute('SELECT id,unit FROM analysis_metrics WHERE run_id=?', (run,)).fetchall())
        rows = iter_query(db, run,
                          'SELECT se.id,v.t,v.value,e.id,e.name,e.className,e.type,e.path,se.metric_id '
                          'FROM analysis_series se JOIN analysis_values v ON v.series_id=se.id '
                          'JOIN analysis_elements e ON e.run_id=se.run_id AND e.id=se.element_id '
                          'WHERE se.run_id=? AND v.t>=? AND v.t<? ORDER BY se.id,v.t',
                          (run, start if start is not None else -2**63, end if end is not None else 2**63-1),
                          batch_size=batch_size)
        try:
            for sid, t, value, element, name, kind, category, path, metric in rows:
                for scenario, label, case in contexts:
                    yield {'scenario_id': scenario, 'scenario': label, 'case_kind': case, 'run_id': run,
                           'element_id': element, 'element': name, 'element_class': kind, 'element_type': category,
                           'grid': grid_name(path or ''), 'metric': metric, 'unit': units.get(metric),
                           'timestamp_utc': datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
                           'epoch': t, 'value': value}
        finally:
            rows.close()
