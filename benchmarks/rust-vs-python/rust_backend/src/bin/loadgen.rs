//! Neutral load generator: reads one JSON job from stdin and prints one JSON result.
//!   {"base": "http://127.0.0.1:8801", "paths": ["/map/hour?t=..", ..], "concurrency": 4, "requests": 200}
//! Requests cycle through `paths`. Bytes are counted as transferred (no automatic decompression).

use std::io::Read;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::Instant;

use serde::{Deserialize, Serialize};

#[derive(Deserialize)]
struct Job {
    base: String,
    paths: Vec<String>,
    concurrency: usize,
    requests: usize,
}

#[derive(Serialize)]
struct Sample {
    path: usize,
    status: u16,
    ms: f64,
    first_byte_ms: f64,
    bytes: usize,
    timing: String,
}

#[derive(Serialize)]
struct Report {
    wall_ms: f64,
    samples: Vec<Sample>,
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    let mut input = String::new();
    std::io::stdin().read_to_string(&mut input)?;
    let job: Arc<Job> = Arc::new(serde_json::from_str(&input)?);
    let next = Arc::new(AtomicUsize::new(0));
    let started = Instant::now();
    let mut workers = Vec::new();
    for _ in 0..job.concurrency {
        let (job, next) = (job.clone(), next.clone());
        // One client per worker: each keeps its own connection, as separate browser requests would.
        let client = reqwest::Client::builder().no_proxy().build()?;
        workers.push(tokio::spawn(async move {
            let mut samples = Vec::new();
            loop {
                let i = next.fetch_add(1, Ordering::Relaxed);
                if i >= job.requests {
                    break;
                }
                let path = i % job.paths.len();
                let url = format!("{}{}", job.base, job.paths[path]);
                let sent = Instant::now();
                let response = client.get(url).send().await?;
                let first_byte_ms = sent.elapsed().as_secs_f64() * 1000.0;
                let status = response.status().as_u16();
                let timing = response.headers().get("server-timing").and_then(|v| v.to_str().ok()).unwrap_or("").to_string();
                let body = response.bytes().await?;
                samples.push(Sample { path, status, ms: sent.elapsed().as_secs_f64() * 1000.0, first_byte_ms, bytes: body.len(), timing });
            }
            Ok::<_, reqwest::Error>(samples)
        }));
    }
    let mut samples = Vec::new();
    for worker in workers {
        samples.extend(worker.await??);
    }
    let report = Report { wall_ms: started.elapsed().as_secs_f64() * 1000.0, samples };
    println!("{}", serde_json::to_string(&report)?);
    Ok(())
}
