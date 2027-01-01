-- Results schema, version 2 (compact). Applied once to a new database file by app/analysis/schema.py.
-- A file written by version 1 is not converted: delete it and calculate again (scripts/stop-dashboard.cmd -DeleteDatabase).
-- The layout is described in docs/DATABASE.md.
CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY);

-- One calculation: a REF or OUTAGE run of PowerFactory.
CREATE TABLE IF NOT EXISTS analysis_runs (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, project TEXT NOT NULL,
    study_case TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL
);

-- Every piece of equipment once, however many runs and results refer to it; id is stable across runs of one project
-- (hash of the PF path). Another name, class or path under the same id is another row: a run keeps what it was saved with.
CREATE TABLE IF NOT EXISTS equipment (
    key INTEGER PRIMARY KEY, id TEXT NOT NULL, name TEXT NOT NULL, class_name TEXT, path TEXT
);
CREATE INDEX IF NOT EXISTS equipment_id ON equipment(id);
CREATE INDEX IF NOT EXISTS equipment_name ON equipment(name, id);

-- The short key of a run in the tables below; comes and goes with its run.
CREATE TABLE IF NOT EXISTS run_keys (
    key INTEGER PRIMARY KEY, run_id TEXT NOT NULL UNIQUE REFERENCES analysis_runs(id) ON DELETE CASCADE
);
CREATE TRIGGER IF NOT EXISTS analysis_runs_key AFTER INSERT ON analysis_runs BEGIN
    INSERT INTO run_keys(run_id) VALUES(new.id);
END;

-- The equipment and busbars of a run. Read and written as analysis_elements.
CREATE TABLE IF NOT EXISTS run_equipment (
    run INTEGER NOT NULL REFERENCES run_keys(key), equipment INTEGER NOT NULL REFERENCES equipment(key),
    type TEXT NOT NULL, PRIMARY KEY (run, equipment)
) WITHOUT ROWID;

-- Measured quantities of a run (loading in %, voltage in p.u., ...).
CREATE TABLE IF NOT EXISTS analysis_metrics (
    run_id TEXT NOT NULL REFERENCES analysis_runs(id), id TEXT NOT NULL,
    name TEXT NOT NULL, unit TEXT NOT NULL, lower REAL, upper REAL,
    PRIMARY KEY (run_id, id)
);

CREATE TABLE IF NOT EXISTS metric_names (key INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE);

-- One time series: run x equipment x metric; its id is the key of the values. Read and written as analysis_series.
CREATE TABLE IF NOT EXISTS run_series (
    id INTEGER PRIMARY KEY, run INTEGER NOT NULL, equipment INTEGER NOT NULL,
    metric INTEGER NOT NULL REFERENCES metric_names(key),
    UNIQUE (run, equipment, metric),
    FOREIGN KEY (run, equipment) REFERENCES run_equipment(run, equipment)
);

-- The names every reader and writer uses. Up to layout 27 these were the tables themselves (app/analysis/metadata.py).
CREATE VIEW IF NOT EXISTS analysis_elements AS
    SELECT k.run_id, e.id, e.name, e.class_name AS className, r.type, e.path
    FROM run_keys k JOIN run_equipment r ON r.run = k.key JOIN equipment e ON e.key = r.equipment;
CREATE TRIGGER IF NOT EXISTS analysis_elements_insert INSTEAD OF INSERT ON analysis_elements BEGIN
    SELECT RAISE(ABORT, 'UNIQUE constraint failed: analysis_elements.run_id, analysis_elements.id')
        WHERE EXISTS (SELECT 1 FROM equipment e CROSS JOIN run_equipment r ON r.equipment = e.key
                      WHERE e.id = new.id AND r.run = (SELECT key FROM run_keys WHERE run_id = new.run_id));
    INSERT INTO equipment(id, name, class_name, path) SELECT new.id, new.name, new.className, new.path
        WHERE NOT EXISTS (SELECT 1 FROM equipment WHERE id = new.id AND name = new.name
                          AND class_name IS new.className AND path IS new.path);
    INSERT INTO run_equipment(run, equipment, type) VALUES(
        (SELECT key FROM run_keys WHERE run_id = new.run_id),
        (SELECT key FROM equipment WHERE id = new.id AND name = new.name
         AND class_name IS new.className AND path IS new.path), new.type);
END;
CREATE TRIGGER IF NOT EXISTS analysis_elements_delete INSTEAD OF DELETE ON analysis_elements BEGIN
    DELETE FROM run_equipment WHERE run = (SELECT key FROM run_keys WHERE run_id = old.run_id)
        AND equipment IN (SELECT key FROM equipment WHERE id = old.id);
END;

CREATE VIEW IF NOT EXISTS analysis_series AS
    SELECT s.id, k.run_id, m.id AS metric_id, e.id AS element_id
    FROM run_keys k JOIN run_series s ON s.run = k.key JOIN metric_names m ON m.key = s.metric
    JOIN equipment e ON e.key = s.equipment;
CREATE TRIGGER IF NOT EXISTS analysis_series_insert INSTEAD OF INSERT ON analysis_series BEGIN
    SELECT RAISE(ABORT, 'FOREIGN KEY constraint failed: analysis_series.metric_id')
        WHERE NOT EXISTS (SELECT 1 FROM analysis_metrics WHERE run_id = new.run_id AND id = new.metric_id);
    INSERT INTO metric_names(id) SELECT new.metric_id
        WHERE NOT EXISTS (SELECT 1 FROM metric_names WHERE id = new.metric_id);
    INSERT INTO run_series(id, run, equipment, metric) VALUES(
        new.id, (SELECT key FROM run_keys WHERE run_id = new.run_id),
        (SELECT r.equipment FROM equipment e CROSS JOIN run_equipment r ON r.equipment = e.key
         WHERE e.id = new.element_id AND r.run = (SELECT key FROM run_keys WHERE run_id = new.run_id)),
        (SELECT key FROM metric_names WHERE id = new.metric_id));
END;
CREATE TRIGGER IF NOT EXISTS analysis_series_delete INSTEAD OF DELETE ON analysis_series BEGIN
    DELETE FROM run_series WHERE id = old.id;
END;

-- Every value, stored in key order (WITHOUT ROWID): a series is one contiguous range on disk.
-- t: epoch seconds UTC. value NULL: no valid value at that time (e.g. a de-energised busbar).
CREATE TABLE IF NOT EXISTS analysis_values (
    series_id INTEGER NOT NULL REFERENCES run_series(id),
    t INTEGER NOT NULL,
    value REAL,
    PRIMARY KEY (series_id, t)
) WITHOUT ROWID;

INSERT OR IGNORE INTO schema_migrations(version) VALUES (2);
