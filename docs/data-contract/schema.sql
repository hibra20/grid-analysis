-- Generated from ScenarioStore; do not maintain a parallel schema.
CREATE TABLE analysis_elements (
    run_id TEXT NOT NULL REFERENCES analysis_runs(id), id TEXT NOT NULL,
    name TEXT NOT NULL, className TEXT, type TEXT NOT NULL, path TEXT,
    PRIMARY KEY (run_id, id)
);

CREATE TABLE analysis_metrics (
    run_id TEXT NOT NULL REFERENCES analysis_runs(id), id TEXT NOT NULL,
    name TEXT NOT NULL, unit TEXT NOT NULL, lower REAL, upper REAL,
    PRIMARY KEY (run_id, id)
);

CREATE TABLE analysis_runs (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, project TEXT NOT NULL,
    study_case TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL
);

CREATE TABLE analysis_series (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL, metric_id TEXT NOT NULL, element_id TEXT NOT NULL,
    UNIQUE (run_id, metric_id, element_id),
    FOREIGN KEY (run_id, element_id) REFERENCES analysis_elements(run_id, id),
    FOREIGN KEY (run_id, metric_id) REFERENCES analysis_metrics(run_id, id)
);

CREATE TABLE analysis_values (
    series_id INTEGER NOT NULL REFERENCES analysis_series(id),
    t INTEGER NOT NULL,
    value REAL,
    PRIMARY KEY (series_id, t)
) WITHOUT ROWID;

CREATE TABLE area_flows (
        run_id TEXT NOT NULL REFERENCES analysis_runs(id), from_area TEXT NOT NULL, to_area TEXT NOT NULL,
        t INTEGER NOT NULL, p REAL NOT NULL, PRIMARY KEY(run_id, from_area, to_area, t)
    ) WITHOUT ROWID;

CREATE TABLE area_times (
        run_id TEXT NOT NULL REFERENCES analysis_runs(id), area TEXT NOT NULL, t INTEGER NOT NULL,
        load REAL, generation REAL, external REAL, missing INTEGER NOT NULL,
        PRIMARY KEY(run_id, area, t)
    ) WITHOUT ROWID;

CREATE TABLE assessment_results (
    id TEXT PRIMARY KEY, assessment_id TEXT NOT NULL REFERENCES assessments(id),
    case_id TEXT NOT NULL, kind TEXT NOT NULL, native_name TEXT NOT NULL, native_path TEXT NOT NULL,
    status TEXT NOT NULL, reason TEXT NOT NULL, metadata TEXT NOT NULL, analysis_run_id TEXT
);

CREATE TABLE assessments (
    id TEXT PRIMARY KEY, native_run_id TEXT NOT NULL, project TEXT NOT NULL,
    study_case TEXT NOT NULL, engine_version TEXT NOT NULL, created_at TEXT NOT NULL,
    settings TEXT NOT NULL, configuration TEXT NOT NULL, mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'unknown', source_system TEXT NOT NULL DEFAULT 'PowerFactory',
    calculation_types TEXT NOT NULL DEFAULT '[]', project_path TEXT NOT NULL DEFAULT '',
    study_case_path TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL DEFAULT '',
    period_start INTEGER, period_end INTEGER, result_schema_version INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE assets (
        id TEXT PRIMARY KEY, mrid TEXT UNIQUE, first_assessment_id TEXT NOT NULL, created_at TEXT NOT NULL
    );

CREATE TABLE branch_ends (
    assessment_id TEXT NOT NULL REFERENCES assessments(id), element_id TEXT NOT NULL,
    from_grid TEXT, to_grid TEXT, PRIMARY KEY(assessment_id, element_id)
);

CREATE TABLE calculation_jobs (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
        status TEXT NOT NULL, created_at TEXT NOT NULL, started_at TEXT,
        finished_at TEXT, message TEXT NOT NULL DEFAULT ''
    );

CREATE TABLE calculation_progress (
        id INTEGER PRIMARY KEY CHECK(id=1), state TEXT NOT NULL, step TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
        current INTEGER, total INTEGER, started_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );

CREATE TABLE cases (
    assessment_id TEXT NOT NULL REFERENCES assessments(id), case_id TEXT NOT NULL,
    name TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL, definition TEXT NOT NULL,
    PRIMARY KEY(assessment_id, case_id)
);

CREATE TABLE contingencies (
    result_id TEXT NOT NULL REFERENCES assessment_results(id), id TEXT NOT NULL,
    name TEXT NOT NULL, path TEXT NOT NULL, equipment TEXT NOT NULL,
    PRIMARY KEY(result_id, id)
);

CREATE TABLE element_assets (
        assessment_id TEXT NOT NULL, element_id TEXT NOT NULL, asset_id TEXT NOT NULL REFERENCES assets(id),
        match TEXT NOT NULL CHECK(match IN ('mrid','element','new','ambiguous')),
        PRIMARY KEY(assessment_id, element_id), UNIQUE(assessment_id, asset_id),
        FOREIGN KEY(assessment_id, element_id) REFERENCES elements(assessment_id, element_id)
    );

CREATE TABLE element_limits (
        run_id TEXT NOT NULL, element_id TEXT NOT NULL, metric_id TEXT NOT NULL,
        lower REAL, upper REAL, PRIMARY KEY(run_id,element_id,metric_id),
        FOREIGN KEY(run_id,element_id) REFERENCES analysis_elements(run_id,id)
    );

CREATE TABLE element_terminals (
        assessment_id TEXT NOT NULL REFERENCES assessments(id), element_id TEXT NOT NULL,
        terminal TEXT NOT NULL, bus_id TEXT NOT NULL, bus_name TEXT NOT NULL, bus_path TEXT NOT NULL,
        nominal_kv REAL,
        PRIMARY KEY(assessment_id, element_id, terminal)
    );

CREATE TABLE elements (
    assessment_id TEXT NOT NULL REFERENCES assessments(id), element_id TEXT NOT NULL,
    name TEXT NOT NULL, class_name TEXT NOT NULL, path TEXT NOT NULL, grid TEXT NOT NULL,
    nominal_kv REAL, mrid TEXT,
    PRIMARY KEY(assessment_id, element_id)
);

CREATE TABLE evaluations (
    assessment_id TEXT NOT NULL REFERENCES assessments(id), case_id TEXT NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY(assessment_id, case_id)
);

CREATE TABLE lodf (
        outage_key TEXT NOT NULL, element_id TEXT NOT NULL,
        lodf REAL NOT NULL, p_pre REAL, p_post REAL, computed_at TEXT NOT NULL,
        PRIMARY KEY(outage_key, element_id)
    );

CREATE TABLE lodf_undefined (
        outage_key TEXT PRIMARY KEY, reason TEXT NOT NULL, computed_at TEXT NOT NULL
    );

CREATE TABLE map_element_links (
        map_id TEXT NOT NULL, figma_id TEXT NOT NULL, element_id TEXT NOT NULL,
        PRIMARY KEY(map_id, figma_id)
    ) WITHOUT ROWID;

CREATE TABLE n1_columns (
    result_id TEXT NOT NULL, column_id INTEGER NOT NULL, metric TEXT NOT NULL,
    low REAL, low_t INTEGER, low_contingency TEXT, high REAL, high_t INTEGER, high_contingency TEXT,
    lower REAL, upper REAL, severity REAL, violation_times INTEGER NOT NULL, violations INTEGER NOT NULL,
    PRIMARY KEY(result_id, column_id)
);

CREATE TABLE n1_hourly (
    result_id TEXT NOT NULL, column_id INTEGER NOT NULL, t INTEGER NOT NULL,
    low REAL, low_contingency TEXT, high REAL, high_contingency TEXT, violations INTEGER NOT NULL,
    PRIMARY KEY(result_id, column_id, t)
) WITHOUT ROWID;

CREATE TABLE n1_pairs (
    result_id TEXT NOT NULL, contingency_id TEXT NOT NULL, column_id INTEGER NOT NULL,
    post REAL NOT NULL, t INTEGER NOT NULL, over_n INTEGER NOT NULL, upper REAL,
    PRIMARY KEY(result_id, contingency_id, column_id)
) WITHOUT ROWID;

CREATE TABLE redispatch_hours (
    import_id TEXT NOT NULL REFERENCES redispatch_imports(id), scenario_id TEXT NOT NULL REFERENCES scenarios(id),
    element_id TEXT NOT NULL, start_t INTEGER NOT NULL, end_t INTEGER NOT NULL,
    energy_mwh TEXT NOT NULL, price_eur_per_mwh TEXT NOT NULL, cost_eur TEXT NOT NULL,
    CHECK(end_t=start_t+3600 AND start_t%3600=0), PRIMARY KEY(import_id,scenario_id,element_id,start_t)
);

CREATE TABLE redispatch_imports (
    id TEXT PRIMARY KEY, analysis_id TEXT NOT NULL REFERENCES assessments(id),
    source TEXT NOT NULL, quantity_kind TEXT NOT NULL CHECK(quantity_kind IN ('requested','planned','delivered')),
    created_at TEXT NOT NULL, contract_version INTEGER NOT NULL CHECK(contract_version=1), rows INTEGER NOT NULL
);

CREATE TABLE redispatch_reference_hours (
    import_id TEXT NOT NULL REFERENCES redispatch_imports(id), run_id TEXT NOT NULL REFERENCES analysis_runs(id),
    element_id TEXT NOT NULL, start_t INTEGER NOT NULL, end_t INTEGER NOT NULL,
    energy_mwh TEXT NOT NULL, price_eur_per_mwh TEXT NOT NULL, cost_eur TEXT NOT NULL,
    CHECK(end_t=start_t+3600 AND start_t%3600=0), PRIMARY KEY(import_id,run_id,element_id,start_t)
) WITHOUT ROWID;

CREATE TABLE result_columns (
    result_id TEXT NOT NULL REFERENCES assessment_results(id), column_id INTEGER NOT NULL,
    element_id TEXT NOT NULL, name TEXT NOT NULL, path TEXT NOT NULL, class_name TEXT NOT NULL,
    variable TEXT NOT NULL, metric TEXT NOT NULL, unit TEXT NOT NULL,
    PRIMARY KEY(result_id, column_id)
);

CREATE TABLE result_pairs (
    result_id TEXT NOT NULL, t INTEGER NOT NULL, contingency_id TEXT NOT NULL,
    PRIMARY KEY(result_id, contingency_id, t),
    FOREIGN KEY(result_id, contingency_id) REFERENCES contingencies(result_id, id)
) WITHOUT ROWID;

CREATE TABLE result_time_columns (
    result_id TEXT NOT NULL, t INTEGER NOT NULL, column_id INTEGER NOT NULL,
    PRIMARY KEY(result_id, t, column_id),
    FOREIGN KEY(result_id, column_id) REFERENCES result_columns(result_id, column_id)
) WITHOUT ROWID;

CREATE TABLE result_times (
    result_id TEXT NOT NULL REFERENCES assessment_results(id), t INTEGER NOT NULL,
    PRIMARY KEY(result_id, t)
) WITHOUT ROWID;

CREATE TABLE result_values (
    result_id TEXT NOT NULL, t INTEGER NOT NULL, contingency_id TEXT NOT NULL,
    column_id INTEGER NOT NULL, value REAL, code INTEGER, state TEXT NOT NULL,
    PRIMARY KEY(result_id, contingency_id, column_id, t),
    FOREIGN KEY(result_id, column_id) REFERENCES result_columns(result_id, column_id)
) WITHOUT ROWID;

CREATE TABLE run_notes (
        run_id TEXT PRIMARY KEY REFERENCES analysis_runs(id), status TEXT NOT NULL, note TEXT NOT NULL
    );

CREATE TABLE run_times (
        run_id TEXT NOT NULL REFERENCES analysis_runs(id), t INTEGER NOT NULL,
        loading_max REAL, loading_over INTEGER NOT NULL, voltage_min REAL, voltage_max REAL,
        voltage_outside INTEGER NOT NULL, PRIMARY KEY(run_id, t)
    ) WITHOUT ROWID;

CREATE TABLE run_values (
        run_id TEXT PRIMARY KEY REFERENCES analysis_runs(id), format TEXT NOT NULL, path TEXT NOT NULL,
        rows INTEGER NOT NULL, bytes INTEGER NOT NULL, sha256 TEXT NOT NULL
    );

CREATE TABLE scenario_cells (
        scenario_id TEXT PRIMARY KEY REFERENCES scenarios(id), limits TEXT NOT NULL, lodf_stamp TEXT,
        payload TEXT NOT NULL
    );

CREATE TABLE scenario_provenance (
        scenario_id TEXT PRIMARY KEY REFERENCES scenarios(id),
        payload TEXT NOT NULL
    );

CREATE TABLE scenario_runs (
        scenario_id TEXT NOT NULL REFERENCES scenarios(id),
        run_id TEXT NOT NULL REFERENCES analysis_runs(id), kind TEXT NOT NULL,
        PRIMARY KEY(scenario_id, run_id)
    );

CREATE TABLE scenarios (
        id TEXT PRIMARY KEY REFERENCES calculation_jobs(id), name TEXT NOT NULL,
        project TEXT NOT NULL, study_case TEXT NOT NULL,
        outages TEXT NOT NULL, created_at TEXT NOT NULL, analysis_id TEXT
    );

CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY);

CREATE TABLE study_catalog (
        id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL, updated_at TEXT NOT NULL
    );

CREATE TABLE unresolved_rows (
    result_id TEXT NOT NULL REFERENCES assessment_results(id), t INTEGER NOT NULL, row_index INTEGER NOT NULL,
    diagnostic TEXT NOT NULL, cells TEXT NOT NULL, PRIMARY KEY(result_id,t,row_index)
);

CREATE INDEX analysis_elements_name ON analysis_elements(run_id, name);

CREATE INDEX analysis_series_element ON analysis_series(run_id, element_id);

CREATE INDEX assessment_results_by_case ON assessment_results(assessment_id, case_id, kind);

CREATE INDEX element_assets_asset ON element_assets(asset_id);

CREATE INDEX element_terminals_bus ON element_terminals(assessment_id, bus_id);

CREATE INDEX n1_pairs_rank ON n1_pairs(result_id, post DESC, over_n DESC);

CREATE INDEX plants_by_name ON elements(assessment_id, name)
        WHERE class_name IN ('ElmSym','ElmGenstat','ElmPvsys');

CREATE INDEX redispatch_hours_by_time ON redispatch_hours(import_id, start_t);

CREATE INDEX redispatch_imports_analysis ON redispatch_imports(analysis_id,created_at);

CREATE INDEX result_columns_element ON result_columns(result_id, element_id, metric, column_id);

CREATE INDEX scenarios_analysis ON scenarios(analysis_id, created_at);

CREATE VIEW v_elements AS
    SELECT e.run_id, e.id AS element_id, e.name AS element, e.className AS element_class,
           e.type AS element_type, CASE WHEN instr(e.path, '.ElmNet') > 0 THEN replace(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), rtrim(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), replace(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), '\', '')), '') ELSE '' END AS grid, e.path
    FROM analysis_elements e;

CREATE VIEW v_lodf AS
    SELECT sc.id AS scenario_id, sc.name AS scenario, l.outage_key, e.id AS element_id, e.name AS element,
           e.className AS element_class, CASE WHEN instr(e.path, '.ElmNet') > 0 THEN replace(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), rtrim(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), replace(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), '\', '')), '') ELSE '' END AS grid, l.lodf, l.p_pre, l.p_post, l.computed_at
    FROM scenarios sc
    JOIN scenario_runs r ON r.scenario_id = sc.id AND r.kind = 'OUTAGE'
    JOIN lodf l ON l.outage_key = (
        SELECT group_concat(value, ',') FROM (SELECT value FROM json_each(sc.outages) ORDER BY value))
    JOIN analysis_elements e ON e.run_id = r.run_id AND e.id = l.element_id;

CREATE VIEW v_lodf_undefined AS
    SELECT sc.id AS scenario_id, sc.name AS scenario, u.outage_key, u.reason, u.computed_at
    FROM scenarios sc
    JOIN lodf_undefined u ON u.outage_key = (
        SELECT group_concat(value, ',') FROM (SELECT value FROM json_each(sc.outages) ORDER BY value));

CREATE VIEW v_planned_outages AS
    SELECT json_extract(o.value, '$.id') AS outage_id, json_extract(o.value, '$.name') AS outage,
           json_extract(o.value, '$.equipment_name') AS equipment,
           datetime(json_extract(o.value, '$.start'), 'unixepoch') AS start_utc,
           datetime(json_extract(o.value, '$.end'), 'unixepoch') AS end_utc,
           json_extract(o.value, '$.in_period') AS in_simulated_period, json_extract(o.value, '$.path') AS path
    FROM study_catalog c, json_each(c.payload, '$.outages') o;

CREATE VIEW v_run_storage AS
    SELECT r.id AS run_id, COALESCE(f.format, 'sqlite') AS storage_format,
           f.path AS relative_path, f.rows AS parquet_rows, f.bytes, f.sha256,
           CASE WHEN f.run_id IS NULL THEN 'analysis_values' ELSE '<database>.values/' || f.path END AS location
    FROM analysis_runs r LEFT JOIN run_values f ON f.run_id=r.id;

CREATE VIEW v_runs AS
    SELECT a.id AS run_id, a.name AS run, COALESCE((SELECT MIN(r.kind) FROM scenario_runs r WHERE r.run_id = a.id), 'REF') AS case_kind,
           COALESCE(n.status, a.status) AS status, COALESCE(n.note, '') AS note,
           (SELECT COUNT(*) FROM scenario_runs r WHERE r.run_id = a.id) AS scenarios
    FROM analysis_runs a LEFT JOIN run_notes n ON n.run_id = a.id;

CREATE VIEW v_samples AS
    SELECT sc.id AS scenario_id, sc.name AS scenario, r.kind AS case_kind, r.run_id,
           e.id AS element_id, e.name AS element, e.className AS element_class, e.type AS element_type,
           CASE WHEN instr(e.path, '.ElmNet') > 0 THEN replace(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), rtrim(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), replace(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), '\', '')), '') ELSE '' END AS grid, m.id AS metric, m.unit,
           datetime(v.t, 'unixepoch') AS timestamp_utc, v.t AS epoch, v.value
    FROM scenarios sc
    JOIN scenario_runs r ON r.scenario_id = sc.id
    JOIN analysis_series se ON se.run_id = r.run_id
    JOIN analysis_values v ON v.series_id = se.id
    JOIN analysis_metrics m ON m.run_id = se.run_id AND m.id = se.metric_id
    JOIN analysis_elements e ON e.run_id = se.run_id AND e.id = se.element_id
    UNION ALL
    SELECT NULL, NULL, 'REF', se.run_id,
           e.id, e.name, e.className, e.type,
           CASE WHEN instr(e.path, '.ElmNet') > 0 THEN replace(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), rtrim(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), replace(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), '\', '')), '') ELSE '' END, m.id, m.unit,
           datetime(v.t, 'unixepoch'), v.t, v.value
    FROM analysis_series se
    JOIN analysis_values v ON v.series_id = se.id
    JOIN analysis_metrics m ON m.run_id = se.run_id AND m.id = se.metric_id
    JOIN analysis_elements e ON e.run_id = se.run_id AND e.id = se.element_id
    WHERE NOT EXISTS (SELECT 1 FROM scenario_runs r WHERE r.run_id = se.run_id);

CREATE VIEW v_scenarios AS
    SELECT s.id AS scenario_id, s.name AS scenario, s.analysis_id, s.project, s.study_case, s.created_at,
           s.outages AS outage_ids,
           (SELECT r.run_id FROM scenario_runs r WHERE r.scenario_id = s.id AND r.kind = 'REF') AS ref_run_id,
           (SELECT r.run_id FROM scenario_runs r WHERE r.scenario_id = s.id AND r.kind = 'OUTAGE') AS outage_run_id
    FROM scenarios s;

CREATE VIEW v_series AS
    SELECT se.id AS series_id, se.run_id, r.name AS run, se.metric_id AS metric, m.unit,
           e.id AS element_id, e.name AS element, e.className AS element_class, e.type AS element_type,
           CASE WHEN instr(e.path, '.ElmNet') > 0 THEN replace(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), rtrim(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), replace(substr(e.path, 1, instr(e.path, '.ElmNet') - 1), '\', '')), '') ELSE '' END AS grid
    FROM analysis_series se
    JOIN analysis_runs r ON r.id = se.run_id
    JOIN analysis_metrics m ON m.run_id = se.run_id AND m.id = se.metric_id
    JOIN analysis_elements e ON e.run_id = se.run_id AND e.id = se.element_id;
INSERT OR IGNORE INTO schema_migrations(version) VALUES(2);
PRAGMA user_version=26;
