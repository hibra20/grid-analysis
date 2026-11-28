//! Dataset access: DuckDB over the Parquet file, SQLite for identifiers. Mirrors python_backend/app.py.

use std::cell::RefCell;
use std::path::PathBuf;
use std::sync::Mutex;
use std::time::Instant;

use axum::http::StatusCode;
use duckdb::arrow::array::{Array, Float64Array, Int64Array};
use duckdb::{params_from_iter, Connection};
use serde::Deserialize;
use serde_json::json;

use crate::Failure;

pub const METRIC_NAMES: [&str; 4] = ["P", "Q", "I", "U"];

#[derive(Deserialize)]
pub struct Manifest {
    pub elements: usize,
    pub hours: i64,
    pub start: i64,
    pub database: String,
    pub parquet: String,
    pub run: String,
    pub analysis: String,
    pub map: String,
}

/// One result or response column. NaN in an f64 column stands for NULL.
pub enum Col {
    F64(Vec<f64>),
    I32(Vec<i32>),
    I64(Vec<i64>),
    Str(Vec<String>),
}

impl Col {
    pub fn len(&self) -> usize {
        match self {
            Col::F64(v) => v.len(),
            Col::I32(v) => v.len(),
            Col::I64(v) => v.len(),
            Col::Str(v) => v.len(),
        }
    }
    pub fn f64s(&self) -> &[f64] {
        match self {
            Col::F64(v) => v,
            _ => &[],
        }
    }
    pub fn i64s(&self) -> &[i64] {
        match self {
            Col::I64(v) => v,
            _ => &[],
        }
    }
}

#[derive(Clone, Copy)]
pub enum Kind {
    I64,
    F64,
}

pub enum Time {
    At(i64),
    Between(i64, i64),
}

/// WHERE clause for sorted series ids: a range when contiguous, a literal list when small, else a bound list.
pub fn where_clause(series: &[i64], time: Time) -> (String, Vec<String>) {
    let (low, high) = (series[0], series[series.len() - 1]);
    let mut bound = Vec::new();
    let join = |ids: &[i64]| ids.iter().map(i64::to_string).collect::<Vec<_>>().join(",");
    let mut clause = if (high - low + 1) as usize == series.len() {
        format!("series_id BETWEEN {low} AND {high}")
    } else if series.len() <= 1000 {
        format!("series_id IN ({})", join(series))
    } else {
        bound.push(join(series));
        format!("series_id BETWEEN {low} AND {high} AND series_id IN (SELECT unnest(string_split(?, ','))::BIGINT)")
    };
    match time {
        Time::At(t) => clause.push_str(&format!(" AND t = {t}")),
        Time::Between(a, b) => clause.push_str(&format!(" AND t BETWEEN {a} AND {b}")),
    }
    (clause, bound)
}

/// Map order (element id order) and the series of every element, resolved once at start.
pub struct Index {
    series_position: Vec<i32>,
    series_metric: Vec<i32>,
    metric_series: [Vec<i64>; 4],
    count: usize,
}

impl Index {
    pub fn count(&self) -> usize {
        self.count
    }
    pub fn metric_of(&self, series: i64) -> usize {
        self.series_metric[series as usize] as usize
    }
}

pub struct MappingRow {
    figma_id: String,
    element_id: String,
    grid: String,
    kv: f64,
    class: String,
    series: [i32; 4],
}

pub fn mapping_columns(rows: Vec<MappingRow>) -> (serde_json::Value, Vec<(&'static str, Col)>) {
    let mut grids: Vec<&str> = rows.iter().map(|r| r.grid.as_str()).collect();
    grids.sort_unstable();
    grids.dedup();
    let mut classes: Vec<&str> = rows.iter().map(|r| r.class.as_str()).collect();
    classes.sort_unstable();
    classes.dedup();
    let meta = json!({ "grids": grids, "classes": classes });
    let at = |list: &[&str], value: &str| list.binary_search(&value).unwrap_or(0) as i32;
    let grid = rows.iter().map(|r| at(&grids, &r.grid)).collect();
    let class = rows.iter().map(|r| at(&classes, &r.class)).collect();
    let kv = rows.iter().map(|r| r.kv).collect();
    let series: Vec<Vec<i32>> = (0..4).map(|k| rows.iter().map(|r| r.series[k]).collect()).collect();
    let (mut figma, mut element) = (Vec::with_capacity(rows.len()), Vec::with_capacity(rows.len()));
    for row in rows {
        figma.push(row.figma_id);
        element.push(row.element_id);
    }
    let mut columns = vec![
        ("figma_id", Col::Str(figma)),
        ("element_id", Col::Str(element)),
        ("grid", Col::I32(grid)),
        ("kv", Col::F64(kv)),
        ("class", Col::I32(class)),
    ];
    for (name, values) in ["s_P", "s_Q", "s_I", "s_U"].into_iter().zip(series) {
        columns.push((name, Col::I32(values)));
    }
    (meta, columns)
}

pub struct App {
    pub manifest: Manifest,
    pub manifest_text: String,
    pub index: Index,
    pub startup_ms: f64,
    pub duckdb_version: String,
    database: PathBuf,
    parquet: String,
    ordered: Mutex<Connection>,
    unordered: Mutex<Connection>,
    queries: std::collections::HashMap<String, String>,
}

thread_local! {
    static SQLITE: RefCell<Option<rusqlite::Connection>> = const { RefCell::new(None) };
}

const MAPPING_SQL: &str = "SELECT l.figma_id, g.element_id, g.grid, g.nominal_kv, g.class_name, p.id, q.id, i.id, u.id \
FROM map_element_links l JOIN gl_elements g ON g.assessment_id=?1 AND g.element_id=l.element_id \
JOIN analysis_series p ON p.run_id=?2 AND p.metric_id='P' AND p.element_id=g.element_id \
JOIN analysis_series q ON q.run_id=p.run_id AND q.metric_id='Q' AND q.element_id=g.element_id \
JOIN analysis_series i ON i.run_id=p.run_id AND i.metric_id='I' AND i.element_id=g.element_id \
JOIN analysis_series u ON u.run_id=p.run_id AND u.metric_id='U' AND u.element_id=g.element_id \
WHERE l.map_id=?3 ORDER BY g.element_id";

impl App {
    pub fn open(started: Instant) -> anyhow::Result<App> {
        let here = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let root = here.parent().expect("benchmark folder").to_path_buf();
        let data = std::env::var("BENCH_DATA").map(PathBuf::from).unwrap_or_else(|_| root.join(".data/full")).canonicalize()?;
        let manifest_text = std::fs::read_to_string(data.join("manifest.json"))?;
        let manifest: Manifest = serde_json::from_str(&manifest_text)?;
        let database = data.join(&manifest.database);
        let stem = database.file_stem().and_then(|s| s.to_str()).expect("database name").to_string();
        let parquet = database.with_file_name(format!("{stem}.values")).join(&manifest.parquet);
        let parquet = parquet.to_string_lossy().replace('\'', "''");
        let setting = |name: &str, fallback: String| std::env::var(name).unwrap_or(fallback);
        let threads = setting("BENCH_THREADS", std::thread::available_parallelism()?.get().to_string());
        // Two instances, chosen per query, as in python_backend/app.py: queries with ORDER BY keep DuckDB's default
        // (with preserve_insertion_order=false this driver returned sorted results out of order); queries without
        // run with it off, so the C API collects their results in parallel.
        let open = |preserve_order: bool| -> anyhow::Result<Connection> {
            let engine = Connection::open_in_memory()?;
            engine.execute_batch(&format!(
                "SET threads={}; SET memory_limit='{}'; SET parquet_metadata_cache={}; SET preserve_insertion_order={};",
                threads.parse::<u32>()?,
                setting("BENCH_MEMORY", "8GB".into()),
                setting("BENCH_METADATA_CACHE", "false".into()).parse::<bool>()?,
                preserve_order,
            ))?;
            Ok(engine)
        };
        let ordered = open(true)?;
        let unordered = open(setting("BENCH_PRESERVE_ORDER", "false".into()).parse::<bool>()?)?;
        let duckdb_version: String = ordered.query_row("SELECT version()", [], |r| r.get(0))?;
        let mut queries = std::collections::HashMap::new();
        for entry in std::fs::read_dir(root.join("sql"))? {
            let path = entry?.path();
            if path.extension().is_some_and(|e| e == "sql") {
                let name = path.file_stem().expect("sql name").to_string_lossy().into_owned();
                queries.insert(name, std::fs::read_to_string(path)?);
            }
        }
        let mut app = App {
            index: Index { series_position: Vec::new(), series_metric: Vec::new(), metric_series: Default::default(), count: 0 },
            manifest,
            manifest_text,
            startup_ms: 0.0,
            duckdb_version: duckdb_version.trim_start_matches('v').to_string(),
            database,
            parquet,
            ordered: Mutex::new(ordered),
            unordered: Mutex::new(unordered),
            queries,
        };
        app.build_index()?;
        app.startup_ms = started.elapsed().as_secs_f64() * 1000.0;
        Ok(app)
    }

    fn build_index(&mut self) -> anyhow::Result<()> {
        let rows: Vec<(String, String, i64)> = self.sqlite(|db| {
            let mut statement = db.prepare(
                "SELECT g.element_id, s.metric_id, s.id FROM map_element_links l \
                 JOIN gl_elements g ON g.assessment_id=?1 AND g.element_id=l.element_id \
                 JOIN analysis_series s ON s.run_id=?2 AND s.element_id=g.element_id \
                 WHERE l.map_id=?3 ORDER BY g.element_id",
            )?;
            let found = statement
                .query_map([&self.manifest.analysis, &self.manifest.run, &self.manifest.map], |r| {
                    Ok((r.get(0)?, r.get(1)?, r.get(2)?))
                })?
                .collect();
            found
        })?;
        let size = rows.iter().map(|r| r.2).max().unwrap_or(0) as usize + 1;
        let mut position = std::collections::HashMap::new();
        let mut series_position = vec![-1i32; size];
        let mut series_metric = vec![-1i32; size];
        for (element, metric, series) in &rows {
            let next = position.len();
            let at = *position.entry(element.as_str()).or_insert(next);
            series_position[*series as usize] = at as i32;
            series_metric[*series as usize] = METRIC_NAMES.iter().position(|m| m == metric).expect("metric") as i32;
        }
        let count = position.len();
        let mut metric_series: [Vec<i64>; 4] = std::array::from_fn(|_| vec![0; count]);
        for (_, _, series) in &rows {
            let s = *series as usize;
            metric_series[series_metric[s] as usize][series_position[s] as usize] = *series;
        }
        self.index = Index { series_position, series_metric, metric_series, count };
        Ok(())
    }

    /// One read-only SQLite connection per worker thread.
    pub fn sqlite<T>(&self, work: impl FnOnce(&rusqlite::Connection) -> rusqlite::Result<T>) -> rusqlite::Result<T> {
        SQLITE.with(|slot| {
            let mut slot = slot.borrow_mut();
            if slot.is_none() {
                *slot = Some(rusqlite::Connection::open_with_flags(&self.database, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?);
            }
            work(slot.as_ref().expect("connection"))
        })
    }

    pub fn end(&self) -> i64 {
        self.manifest.start + 3600 * (self.manifest.hours - 1)
    }

    pub fn check_time(&self, t: i64) -> Result<(), Failure> {
        if t < self.manifest.start || t > self.end() || (t - self.manifest.start) % 3600 != 0 {
            return Err(Failure(StatusCode::UNPROCESSABLE_ENTITY, "Not a time of this year.".into()));
        }
        Ok(())
    }

    pub fn sql(&self, name: &str, clause: &str, extra: &[(&str, &str)]) -> String {
        let mut text = self.queries[name].replace("{FILE}", &self.parquet).replace("{WHERE}", clause);
        for (key, value) in extra {
            text = text.replace(&format!("{{{key}}}"), value);
        }
        text
    }

    /// Run a query on a connection of the shared DuckDB instance and return its columns.
    pub fn run(&self, text: &str, bound: &[String], kinds: &[Kind], columnar: bool) -> anyhow::Result<Vec<Col>> {
        let engine = if text.contains("ORDER BY") { &self.ordered } else { &self.unordered };
        let connection = engine.lock().expect("engine").try_clone()?;
        let mut statement = connection.prepare(text)?;
        let mut ints: Vec<Vec<i64>> = kinds.iter().map(|_| Vec::new()).collect();
        let mut floats: Vec<Vec<f64>> = kinds.iter().map(|_| Vec::new()).collect();
        if columnar {
            for batch in statement.query_arrow(params_from_iter(bound.iter()))? {
                for (k, kind) in kinds.iter().enumerate() {
                    let column = batch.column(k);
                    match kind {
                        Kind::I64 => {
                            let array = column.as_any().downcast_ref::<Int64Array>().ok_or_else(|| anyhow::anyhow!("column {k} is not BIGINT"))?;
                            ints[k].extend_from_slice(array.values());
                        }
                        Kind::F64 => {
                            let array = column.as_any().downcast_ref::<Float64Array>().ok_or_else(|| anyhow::anyhow!("column {k} is not DOUBLE"))?;
                            if array.null_count() == 0 {
                                floats[k].extend_from_slice(array.values());
                            } else {
                                floats[k].extend(array.iter().map(|v| v.unwrap_or(f64::NAN)));
                            }
                        }
                    }
                }
            }
        } else {
            let mut rows = statement.query(params_from_iter(bound.iter()))?;
            while let Some(row) = rows.next()? {
                for (k, kind) in kinds.iter().enumerate() {
                    match kind {
                        Kind::I64 => ints[k].push(row.get::<_, i64>(k)?),
                        Kind::F64 => floats[k].push(row.get::<_, Option<f64>>(k)?.unwrap_or(f64::NAN)),
                    }
                }
            }
        }
        Ok(kinds
            .iter()
            .zip(ints.into_iter().zip(floats))
            .map(|(kind, (i, f))| match kind {
                Kind::I64 => Col::I64(i),
                Kind::F64 => Col::F64(f),
            })
            .collect())
    }

    /// Series ids (sorted) of the metrics for a list of elements or a grid / voltage-level filter, from SQLite.
    pub fn resolve(&self, metrics: &[usize], elements: Option<&[String]>, grid: Option<&str>, kv: Option<f64>) -> Result<Vec<i64>, Failure> {
        use rusqlite::types::Value;
        let marks = vec!["?"; metrics.len()].join(",");
        let mut clauses = vec!["s.run_id=?".to_string(), "g.assessment_id=?".into(), format!("s.metric_id IN ({marks})")];
        let mut params: Vec<Value> = vec![Value::Text(self.manifest.run.clone()), Value::Text(self.manifest.analysis.clone())];
        params.extend(metrics.iter().map(|m| Value::Text(METRIC_NAMES[*m].to_string())));
        if let Some(elements) = elements {
            clauses.push("s.element_id IN (SELECT value FROM json_each(?))".into());
            params.push(Value::Text(serde_json::to_string(elements)?));
        }
        if let Some(grid) = grid {
            clauses.push("g.grid=?".into());
            params.push(Value::Text(grid.to_string()));
        }
        if let Some(kv) = kv {
            clauses.push("g.nominal_kv=?".into());
            params.push(Value::Real(kv));
        }
        let text = format!(
            "SELECT s.id FROM analysis_series s JOIN gl_elements g ON g.element_id=s.element_id WHERE {} ORDER BY s.id",
            clauses.join(" AND ")
        );
        let found: Vec<i64> = self.sqlite(|db| {
            let mut statement = db.prepare(&text)?;
            let rows = statement.query_map(rusqlite::params_from_iter(params.iter()), |r| r.get(0))?.collect();
            rows
        })?;
        if found.is_empty() {
            return Err(Failure(StatusCode::NOT_FOUND, "The selection holds no series.".into()));
        }
        Ok(found)
    }

    pub fn mapping_rows(&self) -> rusqlite::Result<Vec<MappingRow>> {
        self.sqlite(|db| {
            let mut statement = db.prepare(MAPPING_SQL)?;
            let rows = statement
                .query_map([&self.manifest.analysis, &self.manifest.run, &self.manifest.map], |r| {
                    Ok(MappingRow {
                        figma_id: r.get(0)?,
                        element_id: r.get(1)?,
                        grid: r.get(2)?,
                        kv: r.get(3)?,
                        class: r.get(4)?,
                        series: [r.get(5)?, r.get(6)?, r.get(7)?, r.get(8)?],
                    })
                })?
                .collect();
            rows
        })
    }

    /// (series ids, map positions of the selected elements or None for all).
    pub fn map_selection(&self, metrics: &[usize], grid: Option<&str>, kv: Option<f64>) -> Result<(Vec<i64>, Option<Vec<usize>>), Failure> {
        if grid.is_none() && kv.is_none() {
            let mut series: Vec<i64> = metrics.iter().flat_map(|m| self.index.metric_series[*m].iter().copied()).collect();
            series.sort_unstable();
            return Ok((series, None));
        }
        let series = self.resolve(metrics, None, grid, kv)?;
        let first = self.index.series_metric[series[0] as usize];
        let mut positions: Vec<usize> = series
            .iter()
            .filter(|s| self.index.series_metric[**s as usize] == first)
            .map(|s| self.index.series_position[*s as usize] as usize)
            .collect();
        positions.sort_unstable();
        Ok((series, Some(positions)))
    }

    /// Reorder query results into [hour][map order] arrays per metric (the ID mapping of a response).
    pub fn scatter(
        &self,
        metrics: &[usize],
        selected: Option<&[usize]>,
        hours: usize,
        series: &[i64],
        times: Option<&[i64]>,
        values: &[f64],
    ) -> Vec<(&'static str, Col)> {
        let size = selected.map_or(self.index.count, <[usize]>::len);
        let local: Option<Vec<usize>> = selected.map(|chosen| {
            let mut lookup = vec![usize::MAX; self.index.count];
            for (i, position) in chosen.iter().enumerate() {
                lookup[*position] = i;
            }
            lookup
        });
        let mut targets: [Vec<f64>; 4] = std::array::from_fn(|_| Vec::new());
        for m in metrics {
            targets[*m] = vec![f64::NAN; hours * size];
        }
        for (row, (sid, value)) in series.iter().zip(values).enumerate() {
            let sid = *sid as usize;
            let mut at = self.index.series_position[sid] as usize;
            if let Some(local) = &local {
                at = local[at];
            }
            if let Some(times) = times {
                at += times[row] as usize * size;
            }
            targets[self.index.series_metric[sid] as usize][at] = *value;
        }
        metrics.iter().map(|m| (METRIC_NAMES[*m], Col::F64(std::mem::take(&mut targets[*m])))).collect()
    }
}
