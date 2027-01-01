"""How the equipment, series, limits and result columns of runs and results are stored, and under which names they are read.

Every run and every n-1 result has the same equipment. Since layout 28 a piece of equipment is stored once and runs and
results refer to it by integer keys. The names the program uses (LOGICAL) are views on these tables with triggers for
INSERT and DELETE, so reading and writing look the same for both kinds of file:

    analysis_elements  run_equipment     analysis_series  run_series
    element_limits     run_limits        result_columns   result_equipment

A file begun with an earlier layout keeps its tables of these names, also when it is written again;
scripts/compact_database.py copies one into a new file. A view has no rowid: name the id of a new series yourself
(next_series_id), `lastrowid` and RETURNING do not give it.

Do not put a view on the right side of a LEFT JOIN: SQLite then builds all of it, for all runs. Choose its rows by run
or result first, in a subquery, or read them on their own (limits).

The analysis part is created by migrations/002_analysis.sql, the rest here. Standard library only.
"""

import sqlite3
from contextlib import closing
from functools import lru_cache

# The tables of files begun before layout 28; at the same time the columns, types and NOT NULL of the views, which
# SQLite does not report for a view (archives and validation need them).
LOGICAL = {
    'analysis_elements': """CREATE TABLE analysis_elements (
        run_id TEXT NOT NULL REFERENCES analysis_runs(id), id TEXT NOT NULL,
        name TEXT NOT NULL, className TEXT, type TEXT NOT NULL, path TEXT,
        PRIMARY KEY (run_id, id)
    )""",
    'analysis_series': """CREATE TABLE analysis_series (
        id INTEGER PRIMARY KEY,
        run_id TEXT NOT NULL, metric_id TEXT NOT NULL, element_id TEXT NOT NULL,
        UNIQUE (run_id, metric_id, element_id),
        FOREIGN KEY (run_id, element_id) REFERENCES analysis_elements(run_id, id),
        FOREIGN KEY (run_id, metric_id) REFERENCES analysis_metrics(run_id, id)
    )""",
    'element_limits': """CREATE TABLE element_limits (
        run_id TEXT NOT NULL, element_id TEXT NOT NULL, metric_id TEXT NOT NULL,
        lower REAL, upper REAL, PRIMARY KEY(run_id,element_id,metric_id),
        FOREIGN KEY(run_id,element_id) REFERENCES analysis_elements(run_id,id)
    )""",
    'result_columns': """CREATE TABLE result_columns (
        result_id TEXT NOT NULL REFERENCES assessment_results(id), column_id INTEGER NOT NULL,
        element_id TEXT NOT NULL, name TEXT NOT NULL, path TEXT NOT NULL, class_name TEXT NOT NULL,
        variable TEXT NOT NULL, metric TEXT NOT NULL, unit TEXT NOT NULL,
        PRIMARY KEY(result_id, column_id)
    )""",
}
# The tables behind the views; a file begun with an earlier layout has none of them.
STORED = ('equipment', 'run_keys', 'run_equipment', 'metric_names', 'run_series', 'run_limits', 'result_keys', 'quantities',
          'result_equipment')

LIMITS = """
    -- The limits of an element for a metric in a run. Read and written as element_limits.
    CREATE TABLE IF NOT EXISTS run_limits (
        run INTEGER NOT NULL, equipment INTEGER NOT NULL, metric INTEGER NOT NULL REFERENCES metric_names(key),
        lower REAL, upper REAL, PRIMARY KEY(run, equipment, metric),
        FOREIGN KEY(run, equipment) REFERENCES run_equipment(run, equipment)
    ) WITHOUT ROWID;
    CREATE VIEW IF NOT EXISTS element_limits AS
        SELECT k.run_id, e.id AS element_id, m.id AS metric_id, l.lower, l.upper
        FROM run_keys k JOIN run_limits l ON l.run = k.key JOIN metric_names m ON m.key = l.metric
        JOIN equipment e ON e.key = l.equipment;
    CREATE TRIGGER IF NOT EXISTS element_limits_insert INSTEAD OF INSERT ON element_limits BEGIN
        INSERT INTO metric_names(id) SELECT new.metric_id
            WHERE NOT EXISTS (SELECT 1 FROM metric_names WHERE id = new.metric_id);
        INSERT INTO run_limits(run, equipment, metric, lower, upper) VALUES(
            (SELECT key FROM run_keys WHERE run_id = new.run_id),
            (SELECT r.equipment FROM equipment e CROSS JOIN run_equipment r ON r.equipment = e.key
             WHERE e.id = new.element_id AND r.run = (SELECT key FROM run_keys WHERE run_id = new.run_id)),
            (SELECT key FROM metric_names WHERE id = new.metric_id), new.lower, new.upper);
    END;
    CREATE TRIGGER IF NOT EXISTS element_limits_delete INSTEAD OF DELETE ON element_limits BEGIN
        DELETE FROM run_limits WHERE run = (SELECT key FROM run_keys WHERE run_id = old.run_id)
            AND equipment IN (SELECT key FROM equipment WHERE id = old.element_id)
            AND metric = (SELECT key FROM metric_names WHERE id = old.metric_id);
    END;
"""

# After assessment_results. Its index has the name it has in earlier files (gridlens_store.INDEXES).
COLUMN_INDEX = ('CREATE INDEX IF NOT EXISTS result_columns_element '
                'ON result_equipment(result, equipment, quantity, column_id)')
COLUMNS = """
    -- The short key of a native result; comes and goes with it.
    CREATE TABLE IF NOT EXISTS result_keys (
        key INTEGER PRIMARY KEY, result_id TEXT NOT NULL UNIQUE REFERENCES assessment_results(id) ON DELETE CASCADE
    );
    CREATE TRIGGER IF NOT EXISTS assessment_results_key AFTER INSERT ON assessment_results BEGIN
        INSERT INTO result_keys(result_id) VALUES(new.id);
    END;
    -- What a column records: the PowerFactory variable with its metric and unit.
    CREATE TABLE IF NOT EXISTS quantities (
        key INTEGER PRIMARY KEY, variable TEXT NOT NULL, metric TEXT NOT NULL, unit TEXT NOT NULL,
        UNIQUE(variable, metric, unit)
    );
    -- The recorded columns of a native result. Read and written as result_columns.
    CREATE TABLE IF NOT EXISTS result_equipment (
        result INTEGER NOT NULL REFERENCES result_keys(key), column_id INTEGER NOT NULL,
        equipment INTEGER NOT NULL REFERENCES equipment(key), quantity INTEGER NOT NULL REFERENCES quantities(key),
        PRIMARY KEY(result, column_id)
    ) WITHOUT ROWID;
    """ + COLUMN_INDEX + """;
    CREATE VIEW IF NOT EXISTS result_columns AS
        SELECT k.result_id, c.column_id, e.id AS element_id, e.name, e.path, e.class_name, q.variable, q.metric, q.unit
        FROM result_keys k JOIN result_equipment c ON c.result = k.key JOIN equipment e ON e.key = c.equipment
        JOIN quantities q ON q.key = c.quantity;
    CREATE TRIGGER IF NOT EXISTS result_columns_insert INSTEAD OF INSERT ON result_columns BEGIN
        -- Raised here because INSERT OR IGNORE would skip a missing value silently.
        SELECT RAISE(ABORT, 'NOT NULL constraint failed: result_columns') WHERE new.element_id IS NULL OR new.name IS NULL
            OR new.path IS NULL OR new.class_name IS NULL OR new.variable IS NULL OR new.metric IS NULL OR new.unit IS NULL;
        SELECT RAISE(ABORT, 'FOREIGN KEY constraint failed: result_columns.result_id')
            WHERE NOT EXISTS (SELECT 1 FROM result_keys WHERE result_id = new.result_id);
        INSERT INTO equipment(id, name, class_name, path) SELECT new.element_id, new.name, new.class_name, new.path
            WHERE NOT EXISTS (SELECT 1 FROM equipment WHERE id = new.element_id AND name = new.name
                              AND class_name IS new.class_name AND path IS new.path);
        INSERT INTO quantities(variable, metric, unit) SELECT new.variable, new.metric, new.unit
            WHERE NOT EXISTS (SELECT 1 FROM quantities WHERE variable = new.variable AND metric = new.metric AND unit = new.unit);
        INSERT INTO result_equipment(result, column_id, equipment, quantity) VALUES(
            (SELECT key FROM result_keys WHERE result_id = new.result_id), new.column_id,
            (SELECT key FROM equipment WHERE id = new.element_id AND name = new.name
             AND class_name IS new.class_name AND path IS new.path),
            (SELECT key FROM quantities WHERE variable = new.variable AND metric = new.metric AND unit = new.unit));
    END;
    CREATE TRIGGER IF NOT EXISTS result_columns_delete INSTEAD OF DELETE ON result_columns BEGIN
        DELETE FROM result_equipment WHERE result = (SELECT key FROM result_keys WHERE result_id = old.result_id)
            AND column_id = old.column_id;
    END;
"""


def begun_before(db):
    """Whether the file was begun before layout 28 and has the LOGICAL names as tables."""
    return db.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name='analysis_series'").fetchone() is not None


def earlier_table(name):
    """DDL that creates the table `name` as an earlier layout did, if it is missing."""
    return LOGICAL[name].replace('CREATE TABLE', 'CREATE TABLE IF NOT EXISTS', 1) + ';\n'


@lru_cache(maxsize=None)
def columns(name):
    """PRAGMA table_info of a LOGICAL name, the same for both kinds of file."""
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute(LOGICAL[name])
        return db.execute(f'PRAGMA table_info({name})').fetchall()


def next_series_id(db):
    """The first free series id, inside the caller's write transaction."""
    table = 'analysis_series' if begun_before(db) else 'run_series'
    return db.execute(f'SELECT COALESCE(MAX(id),0)+1 FROM {table}').fetchone()[0]


def limits(db, run_id):
    """{(element id, metric id): (lower, upper)} of a run."""
    return {(row[0], row[1]): (row[2], row[3]) for row in db.execute(
        'SELECT element_id,metric_id,lower,upper FROM element_limits WHERE run_id=?', (run_id,))}


# What ANALYZE would find in a large file: rows, then rows per value of the first column(s) of the index.
_EXPECTED = (
    ('equipment', 'equipment_id', '100000 1'), ('equipment', 'equipment_name', '100000 1 1'),
    ('run_equipment', 'run_equipment', '1000000 100000 1'),
    ('run_series', 'sqlite_autoindex_run_series_1', '3000000 300000 3 1'),
    ('run_limits', 'run_limits', '1000000 100000 1 1'),
    ('result_equipment', 'result_equipment', '3000000 100000 1'),
    ('result_equipment', 'result_columns_element', '3000000 100000 1 1 1'),
    ('run_keys', 'sqlite_autoindex_run_keys_1', '20 1'), ('result_keys', 'sqlite_autoindex_result_keys_1', '50 1'),
    ('metric_names', 'sqlite_autoindex_metric_names_1', '10 1'),
    ('quantities', 'sqlite_autoindex_quantities_1', '20 1 1 1'),
)


def expect_statistics(db):
    """Give a new file the statistics of a large one. Without any, SQLite looks up one element of a run by reading all
    elements of the run, and the first import takes hours instead of minutes. update_statistics replaces them."""
    rows = ','.join("('{}','{}','{}')".format(*row) for row in _EXPECTED)
    # As a script, like the tables themselves: no transaction stays open. The last step makes this connection read them.
    db.executescript(f'ANALYZE; INSERT INTO sqlite_stat1(tbl, idx, stat) VALUES {rows}; ANALYZE sqlite_schema;')


def update_statistics(db):
    """Let SQLite measure the tables of this module and what they are joined with, so that it chooses the right index.

    Only these, and all of their rows: figures of a sample (analysis_limit) make a result with 200,000 cells look like one
    with 1,000, and queries of the large value tables then get a plan that reads them over and over."""
    db.execute('PRAGMA analysis_limit=0')
    for name in (*(LOGICAL if begun_before(db) else STORED), 'analysis_metrics', 'elements'):
        db.execute(f'ANALYZE main.{name}')
