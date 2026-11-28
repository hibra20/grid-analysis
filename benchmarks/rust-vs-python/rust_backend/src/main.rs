//! Experimental Rust backend of the Rust-vs-Python benchmark. Not part of the product.
//!
//! Same routes, parameters, SQL files and response layout as python_backend/app.py. Each request chooses
//!   impl=rows      row-by-row fetching through the DB API (the idiom of the production Python code)
//!   impl=columnar  Arrow record batches
//!   compute=sql    statistics in DuckDB     compute=host  statistics in Rust from the raw values (single thread)
//!   format=json | binary
//!
//! Run: BENCH_DATA=../.data/full ./target/release/bench-backend 8802

mod compute;
mod data;
mod encode;

use std::sync::Arc;
use std::time::Instant;

use axum::extract::{Path, Query, State};
use axum::http::{header, HeaderMap, HeaderValue, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::Router;
use serde::Deserialize;
use serde_json::json;

use data::{App, Col, Kind, METRIC_NAMES};

pub struct Failure(pub StatusCode, pub String);

impl<E: std::fmt::Display> From<E> for Failure {
    fn from(error: E) -> Self {
        Failure(StatusCode::INTERNAL_SERVER_ERROR, error.to_string())
    }
}

impl IntoResponse for Failure {
    fn into_response(self) -> Response {
        (self.0, [(header::ACCESS_CONTROL_ALLOW_ORIGIN, "*")], json!({ "detail": self.1 }).to_string()).into_response()
    }
}

fn not_found(message: &str) -> Failure {
    Failure(StatusCode::NOT_FOUND, message.to_string())
}

pub struct Timer {
    started: Instant,
    last: Instant,
    parts: Vec<(&'static str, f64)>,
}

impl Timer {
    fn new() -> Self {
        let now = Instant::now();
        Timer { started: now, last: now, parts: Vec::new() }
    }

    fn lap(&mut self, name: &'static str) {
        let now = Instant::now();
        let ms = (now - self.last).as_secs_f64() * 1000.0;
        match self.parts.iter_mut().find(|(n, _)| *n == name) {
            Some(part) => part.1 += ms,
            None => self.parts.push((name, ms)),
        }
        self.last = now;
    }

    fn header(&self) -> String {
        let total = self.started.elapsed().as_secs_f64() * 1000.0;
        self.parts
            .iter()
            .map(|(n, v)| format!("{n};dur={v:.3}"))
            .chain(std::iter::once(format!("total;dur={total:.3}")))
            .collect::<Vec<_>>()
            .join(", ")
    }
}

#[derive(Deserialize, Default)]
struct Params {
    t: Option<i64>,
    hours: Option<i64>,
    metric: Option<String>,
    element: Option<String>,
    elements: Option<String>,
    grid: Option<String>,
    kv: Option<f64>,
    start: Option<i64>,
    end: Option<i64>,
    bucket: Option<String>,
    bins: Option<i64>,
    compute: Option<String>,
    format: Option<String>,
    #[serde(rename = "impl")]
    implementation: Option<String>,
    gzip: Option<u8>,
}

impl Params {
    fn columnar(&self) -> bool {
        self.implementation.as_deref() == Some("columnar")
    }
    fn binary(&self) -> bool {
        self.format.as_deref() == Some("binary")
    }
    fn metrics(&self) -> Result<Vec<usize>, Failure> {
        match self.metric.as_deref().unwrap_or("P") {
            "all" => Ok(vec![0, 1, 2, 3]),
            name => METRIC_NAMES
                .iter()
                .position(|m| *m == name)
                .map(|i| vec![i])
                .ok_or_else(|| Failure(StatusCode::UNPROCESSABLE_ENTITY, "Unknown metric.".into())),
        }
    }
}

fn zip(body: &[u8]) -> Result<Vec<u8>, Failure> {
    use std::io::Write;
    let mut encoder = flate2::GzBuilder::new().mtime(0).write(Vec::new(), flate2::Compression::new(6));
    encoder.write_all(body)?;
    Ok(encoder.finish()?)
}

fn finish(mut timer: Timer, mut body: Vec<u8>, kind: &'static str, zipped: bool) -> Result<Response, Failure> {
    let raw = body.len();
    let mut headers = HeaderMap::new();
    headers.insert(header::CONTENT_TYPE, HeaderValue::from_static(kind));
    headers.insert(header::ACCESS_CONTROL_ALLOW_ORIGIN, HeaderValue::from_static("*"));
    headers.insert("timing-allow-origin", HeaderValue::from_static("*"));
    headers.insert(header::ACCESS_CONTROL_EXPOSE_HEADERS, HeaderValue::from_static("Server-Timing, X-Raw-Bytes"));
    headers.insert("x-raw-bytes", HeaderValue::from(raw));
    if zipped {
        body = zip(&body)?;
        headers.insert(header::CONTENT_ENCODING, HeaderValue::from_static("gzip"));
        timer.lap("gzip");
    }
    headers.insert("server-timing", HeaderValue::from_str(&timer.header())?);
    Ok((headers, body).into_response())
}

fn respond(
    mut timer: Timer,
    meta: serde_json::Value,
    columns: Vec<(&'static str, Col)>,
    params: &Params,
) -> Result<Response, Failure> {
    let binary = params.binary();
    let body = if binary { encode::binary(&meta, &columns)? } else { encode::json(&meta, &columns)? };
    timer.lap("serialize");
    let kind = if binary { "application/octet-stream" } else { "application/json" };
    finish(timer, body, kind, params.gzip.unwrap_or(0) != 0)
}

/// Database work runs on the blocking pool (40 threads, as FastAPI's thread pool).
async fn blocking<F>(work: F) -> Response
where
    F: FnOnce() -> Result<Response, Failure> + Send + 'static,
{
    match tokio::task::spawn_blocking(work).await {
        Ok(Ok(response)) => response,
        Ok(Err(failure)) => failure.into_response(),
        Err(error) => Failure::from(error).into_response(),
    }
}

async fn health(State(app): State<Arc<App>>) -> Response {
    let body = json!({ "ready": true, "backend": "rust", "startup_ms": app.startup_ms, "pid": std::process::id(),
                       "duckdb": app.duckdb_version });
    ([(header::CONTENT_TYPE, "application/json"), (header::ACCESS_CONTROL_ALLOW_ORIGIN, "*")], body.to_string()).into_response()
}

async fn info(State(app): State<Arc<App>>) -> Response {
    ([(header::CONTENT_TYPE, "application/json"), (header::ACCESS_CONTROL_ALLOW_ORIGIN, "*")], app.manifest_text.clone())
        .into_response()
}

async fn map_svg(State(app): State<Arc<App>>, Query(params): Query<Params>) -> Response {
    blocking(move || {
        let mut timer = Timer::new();
        let body: Vec<u8> = app.sqlite(|db| {
            db.query_row("SELECT svg FROM bench_maps WHERE name=?1", [&app.manifest.map], |row| row.get(0))
        })?;
        timer.lap("db");
        finish(timer, body, "image/svg+xml", params.gzip.unwrap_or(0) != 0)
    })
    .await
}

async fn map_mapping(State(app): State<Arc<App>>, Query(params): Query<Params>) -> Response {
    blocking(move || {
        let mut timer = Timer::new();
        let rows = app.mapping_rows()?;
        timer.lap("db");
        let (meta, columns) = data::mapping_columns(rows);
        timer.lap("map");
        respond(timer, meta, columns, &params)
    })
    .await
}

async fn map_hour(State(app): State<Arc<App>>, Query(params): Query<Params>) -> Response {
    blocking(move || {
        let t = params.t.ok_or_else(|| Failure(StatusCode::UNPROCESSABLE_ENTITY, "t is required.".into()))?;
        app.check_time(t)?;
        let mut timer = Timer::new();
        let metrics = params.metrics()?;
        let (series, selected) = app.map_selection(&metrics, params.grid.as_deref(), params.kv)?;
        timer.lap("ids");
        let (clause, bound) = data::where_clause(&series, data::Time::At(t));
        let found = app.run(&app.sql("hour", &clause, &[]), &bound, &[Kind::I64, Kind::F64], params.columnar())?;
        timer.lap("db");
        let count = selected.as_ref().map_or(app.index.count(), Vec::len);
        let mut columns = app.scatter(&metrics, selected.as_deref(), 1, found[0].i64s(), None, found[1].f64s());
        if let Some(positions) = selected {
            columns.insert(0, ("index", Col::I32(positions.into_iter().map(|p| p as i32).collect())));
        }
        timer.lap("map");
        respond(timer, json!({ "t": t, "count": count }), columns, &params)
    })
    .await
}

async fn map_block(State(app): State<Arc<App>>, Query(params): Query<Params>) -> Response {
    blocking(move || {
        let t = params.t.ok_or_else(|| Failure(StatusCode::UNPROCESSABLE_ENTITY, "t is required.".into()))?;
        app.check_time(t)?;
        let hours = params.hours.unwrap_or(24).clamp(1, 744).min((app.end() - t) / 3600 + 1);
        let mut timer = Timer::new();
        let metrics = params.metrics()?;
        let (series, selected) = app.map_selection(&metrics, params.grid.as_deref(), params.kv)?;
        timer.lap("ids");
        let (clause, bound) = data::where_clause(&series, data::Time::Between(t, t + 3600 * (hours - 1)));
        let found = app.run(&app.sql("block", &clause, &[]), &bound, &[Kind::I64, Kind::I64, Kind::F64], params.columnar())?;
        timer.lap("db");
        let count = selected.as_ref().map_or(app.index.count(), Vec::len);
        let times: Vec<i64> = found[1].i64s().iter().map(|at| (at - t) / 3600).collect();
        let mut columns =
            app.scatter(&metrics, selected.as_deref(), hours as usize, found[0].i64s(), Some(&times), found[2].f64s());
        if let Some(positions) = selected {
            columns.insert(0, ("index", Col::I32(positions.into_iter().map(|p| p as i32).collect())));
        }
        timer.lap("map");
        respond(timer, json!({ "t": t, "hours": hours, "count": count }), columns, &params)
    })
    .await
}

async fn series(State(app): State<Arc<App>>, Query(params): Query<Params>) -> Response {
    blocking(move || {
        let element = params.element.clone().ok_or_else(|| Failure(StatusCode::UNPROCESSABLE_ENTITY, "element is required.".into()))?;
        let (start, end) = (params.start.unwrap_or(app.manifest.start), params.end.unwrap_or(app.end()));
        let mut timer = Timer::new();
        let metrics = params.metrics()?;
        let ids = app.resolve(&metrics, Some(std::slice::from_ref(&element)), None, None)?;
        timer.lap("ids");
        let (clause, bound) = data::where_clause(&ids, data::Time::Between(start, end));
        let found = app.run(&app.sql("series", &clause, &[]), &bound, &[Kind::I64, Kind::I64, Kind::F64], params.columnar())?;
        timer.lap("db");
        let rows = found[0].len() / ids.len();
        let mut columns = vec![("t", Col::I64(found[1].i64s()[..rows].to_vec()))];
        for (k, id) in ids.iter().enumerate() {
            columns.push((METRIC_NAMES[app.index.metric_of(*id)], Col::F64(found[2].f64s()[k * rows..(k + 1) * rows].to_vec())));
        }
        timer.lap("map");
        respond(timer, json!({ "element": element, "start": start, "end": end }), columns, &params)
    })
    .await
}

async fn analytics(State(app): State<Arc<App>>, Path(kind): Path<String>, Query(params): Query<Params>) -> Response {
    blocking(move || {
        let how = params.compute.as_deref().unwrap_or("sql");
        let known = ["aggregate", "stats", "histogram", "ecdf", "kde", "correlation"].contains(&kind.as_str());
        if !known || (how == "exact" && kind != "kde") {
            return Err(not_found("Unknown analysis."));
        }
        let mut timer = Timer::new();
        let columnar = params.columnar();
        let metrics = if kind == "correlation" {
            vec![0, 1, 2, 3]
        } else if params.metric.as_deref() == Some("all") {
            return Err(Failure(StatusCode::UNPROCESSABLE_ENTITY, "One metric per analysis.".into()));
        } else {
            params.metrics()?
        };
        let chosen: Option<Vec<String>> = params.elements.as_ref().map(|e| e.split(',').map(str::to_string).collect());
        let ids = app.resolve(&metrics, chosen.as_deref(), params.grid.as_deref(), params.kv)?;
        timer.lap("ids");
        let (start, end) = (params.start.unwrap_or(app.manifest.start), params.end.unwrap_or(app.end()));
        let (clause, bound) = data::where_clause(&ids, data::Time::Between(start, end));
        let mut meta = serde_json::Map::new();
        meta.insert("kind".into(), json!(kind));
        meta.insert("series".into(), json!(ids.len()));
        let values = |app: &App| app.run(&app.sql("values", &clause, &[]), &bound, &[Kind::I64, Kind::F64], columnar);

        let columns: Vec<(&'static str, Col)> = match kind.as_str() {
            "aggregate" => {
                let bucket = params.bucket.as_deref().unwrap_or("day");
                let kinds = [Kind::I64, Kind::I64, Kind::F64, Kind::F64, Kind::F64];
                let out = if how == "sql" {
                    let found = app.run(&app.sql("aggregate", &clause, &[("BUCKET", compute::bucket_sql(bucket))]), &bound, &kinds, columnar)?;
                    timer.lap("db");
                    found
                } else {
                    let found = values(&app)?;
                    timer.lap("db");
                    let out = compute::aggregate(found[0].i64s(), found[1].f64s(), bucket);
                    timer.lap("compute");
                    out
                };
                ["bucket", "n", "min", "max", "mean"].into_iter().zip(out).collect()
            }
            "stats" => {
                let names = ["n", "min", "max", "mean", "q25", "median", "q75"];
                let out = if how == "sql" {
                    let mut kinds = [Kind::F64; 7];
                    kinds[0] = Kind::I64;
                    let found = app.run(&app.sql("stats", &clause, &[]), &bound, &kinds, false)?;
                    timer.lap("db");
                    found
                } else {
                    let found = values(&app)?;
                    timer.lap("db");
                    let out = compute::stats(found[1].f64s());
                    timer.lap("compute");
                    out
                };
                names.into_iter().zip(out).collect()
            }
            "correlation" => {
                let (pairs, r) = if how == "sql" {
                    let mut kinds = [Kind::F64; 7];
                    kinds[0] = Kind::I64;
                    let n = app.manifest.elements.to_string();
                    let found = app.run(&app.sql("corr", &clause, &[("N", &n)]), &bound, &kinds, false)?;
                    timer.lap("db");
                    (found[0].i64s()[0], found[1..].iter().map(|c| c.f64s()[0]).collect::<Vec<_>>())
                } else {
                    let found = app.run(&app.sql("series", &clause, &[]), &bound, &[Kind::I64, Kind::I64, Kind::F64], columnar)?;
                    timer.lap("db");
                    let result = compute::correlation(found[2].f64s());
                    timer.lap("compute");
                    result
                };
                meta.insert("pairs".into(), json!(pairs));
                let names = compute::PAIRS.iter().map(|p| p.to_string()).collect();
                vec![("pair", Col::Str(names)), ("r", Col::F64(r))]
            }
            _ => {
                let count = match kind.as_str() {
                    "ecdf" => 200,
                    "kde" => 512,
                    _ => params.bins.unwrap_or(50).clamp(2, 2048),
                } as usize;
                if how == "exact" {
                    let found = values(&app)?;
                    timer.lap("db");
                    let data: Vec<f64> = found[1].f64s().iter().copied().filter(|v| !v.is_nan()).collect();
                    if data.is_empty() {
                        return Err(not_found("No valid values."));
                    }
                    let (low, high, variance) = compute::spread(&data);
                    let (bandwidth, x, density) = compute::density(&data, None, data.len() as i64, low, high, variance, count);
                    timer.lap("compute");
                    meta.insert("n".into(), json!(data.len()));
                    meta.insert("bandwidth".into(), json!(bandwidth));
                    vec![("x", Col::F64(x)), ("density", Col::F64(density))]
                } else {
                    let bins = if how == "sql" {
                        let kinds = [Kind::I64, Kind::I64, Kind::F64, Kind::F64, Kind::F64, Kind::F64];
                        let text = app.sql("bins", &clause, &[("BINS", &count.to_string())]);
                        let out = app.run(&text, &bound, &kinds, columnar)?;
                        timer.lap("db");
                        if out[0].len() == 0 {
                            return Err(not_found("No valid values."));
                        }
                        compute::Bins {
                            used: out[0].i64s().to_vec(),
                            counts: out[1].i64s().to_vec(),
                            centres: out[2].f64s().to_vec(),
                            low: out[3].f64s()[0],
                            high: out[4].f64s()[0],
                            variance: out[5].f64s()[0],
                        }
                    } else {
                        let found = values(&app)?;
                        timer.lap("db");
                        let bins = compute::bins(found[1].f64s(), count).ok_or_else(|| not_found("No valid values."))?;
                        timer.lap("compute");
                        bins
                    };
                    let n: i64 = bins.counts.iter().sum();
                    let columns = match kind.as_str() {
                        "kde" => {
                            let (bandwidth, x, density) = compute::density(
                                &bins.centres, Some(&bins.counts), n, bins.low, bins.high, bins.variance, count);
                            meta.insert("n".into(), json!(n));
                            meta.insert("bandwidth".into(), json!(bandwidth));
                            vec![("x", Col::F64(x)), ("density", Col::F64(density))]
                        }
                        "histogram" => {
                            meta.insert("lo".into(), json!(bins.low));
                            meta.insert("hi".into(), json!(bins.high));
                            meta.insert("bins".into(), json!(count));
                            vec![("bin", Col::I64(bins.used)), ("count", Col::I64(bins.counts))]
                        }
                        _ => {
                            let width = if bins.high > bins.low { (bins.high - bins.low) / count as f64 } else { 1.0 };
                            let edges = bins.used.iter().map(|b| bins.low + (*b + 1) as f64 * width).collect();
                            let mut running = 0i64;
                            let share = bins.counts.iter().map(|c| {
                                running += c;
                                running as f64 / n as f64
                            }).collect();
                            meta.insert("n".into(), json!(n));
                            vec![("x", Col::F64(edges)), ("p", Col::F64(share))]
                        }
                    };
                    timer.lap("compute");
                    columns
                }
            }
        };
        respond(timer, serde_json::Value::Object(meta), columns, &params)
    })
    .await
}

fn main() -> anyhow::Result<()> {
    let started = Instant::now();
    let port: u16 = std::env::args().nth(1).and_then(|a| a.parse().ok()).unwrap_or(8802);
    let app = Arc::new(App::open(started)?);
    let runtime = tokio::runtime::Builder::new_multi_thread().max_blocking_threads(40).enable_all().build()?;
    runtime.block_on(async move {
        let router = Router::new()
            .route("/health", get(health))
            .route("/info", get(info))
            .route("/map/svg", get(map_svg))
            .route("/map/mapping", get(map_mapping))
            .route("/map/hour", get(map_hour))
            .route("/map/block", get(map_block))
            .route("/series", get(series))
            .route("/analytics/{kind}", get(analytics))
            .with_state(app);
        let listener = tokio::net::TcpListener::bind(("127.0.0.1", port)).await?;
        axum::serve(listener, router).await?;
        Ok(())
    })
}
