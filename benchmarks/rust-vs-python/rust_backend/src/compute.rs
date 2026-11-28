//! Statistics computed in Rust from raw values (compute=host). Same definitions as sql/ and the Python backend.

use std::collections::HashMap;

use crate::data::Col;

pub const PAIRS: [&str; 6] = ["pq", "pi", "pu", "qi", "qu", "iu"];
const PAIR_AT: [(usize, usize); 6] = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)];
const KDE_POINTS: usize = 128;

pub fn bucket_sql(bucket: &str) -> &'static str {
    match bucket {
        "month" => "CAST(epoch(date_trunc('month', make_timestamp(t * 1000000))) AS BIGINT)",
        "year" => "CAST(epoch(date_trunc('year', make_timestamp(t * 1000000))) AS BIGINT)",
        _ => "t - t % 86400",
    }
}

/// Epoch seconds of 00:00 UTC on 1 January / the first of every month, 2025..2028.
fn period_starts(yearly: bool) -> Vec<i64> {
    fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
        let y = if m <= 2 { y - 1 } else { y };
        let era = y.div_euclid(400);
        let yoe = y - era * 400;
        let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + d - 1;
        let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
        era * 146_097 + doe - 719_468
    }
    let mut result = Vec::new();
    for year in 2025..=2028 {
        for month in 1..=if yearly { 1 } else { 12 } {
            result.push(days_from_civil(year, month, 1) * 86_400);
        }
    }
    result
}

pub fn aggregate(times: &[i64], values: &[f64], bucket: &str) -> Vec<Col> {
    let bounds = if bucket == "day" { Vec::new() } else { period_starts(bucket == "year") };
    let mut groups: HashMap<i64, (i64, f64, f64, f64)> = HashMap::new();
    for (t, value) in times.iter().zip(values) {
        let key = if bounds.is_empty() { t - t.rem_euclid(86_400) } else { bounds[bounds.partition_point(|b| b <= t) - 1] };
        let group = groups.entry(key).or_insert((0, f64::INFINITY, f64::NEG_INFINITY, 0.0));
        if !value.is_nan() {
            group.0 += 1;
            if *value < group.1 {
                group.1 = *value;
            }
            if *value > group.2 {
                group.2 = *value;
            }
            group.3 += value;
        }
    }
    let mut keys: Vec<i64> = groups.keys().copied().collect();
    keys.sort_unstable();
    let pick = |f: &dyn Fn(&(i64, f64, f64, f64)) -> f64| {
        keys.iter().map(|k| { let g = &groups[k]; if g.0 == 0 { f64::NAN } else { f(g) } }).collect::<Vec<_>>()
    };
    let n = keys.iter().map(|k| groups[k].0).collect();
    let low = pick(&|g| g.1);
    let high = pick(&|g| g.2);
    let mean = pick(&|g| g.3 / g.0 as f64);
    vec![Col::I64(keys), Col::I64(n), Col::F64(low), Col::F64(high), Col::F64(mean)]
}

/// Linear interpolation between order statistics, the definition of DuckDB's quantile_cont.
fn quantile_sorted(data: &[f64], p: f64) -> f64 {
    let at = (data.len() - 1) as f64 * p;
    let (low, high) = (at.floor() as usize, at.ceil() as usize);
    data[low] + (data[high] - data[low]) * (at - low as f64)
}

pub fn stats(values: &[f64]) -> Vec<Col> {
    let mut data: Vec<f64> = values.iter().copied().filter(|v| !v.is_nan()).collect();
    if data.is_empty() {
        let mut out = vec![Col::I64(vec![0])];
        out.extend((0..6).map(|_| Col::F64(vec![f64::NAN])));
        return out;
    }
    data.sort_unstable_by(f64::total_cmp);
    let n = data.len();
    let mean = data.iter().sum::<f64>() / n as f64;
    let found = [data[0], data[n - 1], mean, quantile_sorted(&data, 0.25), quantile_sorted(&data, 0.5), quantile_sorted(&data, 0.75)];
    let mut out = vec![Col::I64(vec![n as i64])];
    out.extend(found.iter().map(|v| Col::F64(vec![*v])));
    out
}

/// (minimum, maximum, population variance) of values without NaN.
pub fn spread(data: &[f64]) -> (f64, f64, f64) {
    let (mut low, mut high, mut sum) = (f64::INFINITY, f64::NEG_INFINITY, 0.0);
    for v in data {
        low = low.min(*v);
        high = high.max(*v);
        sum += v;
    }
    let mean = sum / data.len() as f64;
    let variance = data.iter().map(|v| (v - mean) * (v - mean)).sum::<f64>() / data.len() as f64;
    (low, high, variance)
}

pub struct Bins {
    pub used: Vec<i64>,
    pub counts: Vec<i64>,
    pub centres: Vec<f64>,
    pub low: f64,
    pub high: f64,
    pub variance: f64,
}

pub fn bins(values: &[f64], count: usize) -> Option<Bins> {
    let data: Vec<f64> = values.iter().copied().filter(|v| !v.is_nan()).collect();
    if data.is_empty() {
        return None;
    }
    let (low, high, variance) = spread(&data);
    let width = if high > low { (high - low) / count as f64 } else { 1.0 };
    let (mut counts, mut totals) = (vec![0i64; count], vec![0.0f64; count]);
    for v in &data {
        let i = (((v - low) / width).floor() as usize).min(count - 1);
        counts[i] += 1;
        totals[i] += v;
    }
    let used: Vec<usize> = (0..count).filter(|i| counts[*i] > 0).collect();
    Some(Bins {
        centres: used.iter().map(|i| totals[*i] / counts[*i] as f64).collect(),
        counts: used.iter().map(|i| counts[*i]).collect(),
        used: used.into_iter().map(|i| i as i64).collect(),
        low,
        high,
        variance,
    })
}

/// Gaussian kernel density (Scott bandwidth) at KDE_POINTS points from binned or raw values.
pub fn density(centres: &[f64], weights: Option<&[i64]>, n: i64, low: f64, high: f64, variance: f64, bins: usize) -> (f64, Vec<f64>, Vec<f64>) {
    let mut bandwidth = variance.sqrt() * (n as f64).powf(-0.2);
    if !(bandwidth > 0.0) {
        bandwidth = if high > low { (high - low) / bins as f64 } else { 1.0 };
    }
    let first = low - 3.0 * bandwidth;
    let step = (high - low + 6.0 * bandwidth) / (KDE_POINTS - 1) as f64;
    let scale = n as f64 * bandwidth * (2.0 * std::f64::consts::PI).sqrt();
    let x: Vec<f64> = (0..KDE_POINTS).map(|i| first + step * i as f64).collect();
    let density = x
        .iter()
        .map(|point| {
            let kernel = |c: &f64| {
                let z = (point - c) / bandwidth;
                (-0.5 * z * z).exp()
            };
            let total: f64 = match weights {
                None => centres.iter().map(kernel).sum(),
                Some(weights) => centres.iter().zip(weights).map(|(c, w)| *w as f64 * kernel(c)).sum(),
            };
            total / scale
        })
        .collect();
    (bandwidth, x, density)
}

/// Contemporaneous Pearson correlations from values ordered by series (four metric blocks of equal length).
pub fn correlation(values: &[f64]) -> (i64, Vec<f64>) {
    let quarter = values.len() / 4;
    let columns: [&[f64]; 4] = std::array::from_fn(|k| &values[k * quarter..(k + 1) * quarter]);
    let complete: Vec<usize> = (0..quarter).filter(|i| columns.iter().all(|c| !c[*i].is_nan())).collect();
    let n = complete.len();
    let deviations: Vec<Vec<f64>> = columns
        .iter()
        .map(|c| {
            let mean = complete.iter().map(|i| c[*i]).sum::<f64>() / n as f64;
            complete.iter().map(|i| c[*i] - mean).collect()
        })
        .collect();
    let squares: Vec<f64> = deviations.iter().map(|c| c.iter().map(|d| d * d).sum()).collect();
    let r = PAIR_AT
        .iter()
        .map(|(a, b)| {
            let cross: f64 = deviations[*a].iter().zip(&deviations[*b]).map(|(x, y)| x * y).sum();
            cross / (squares[*a] * squares[*b]).sqrt()
        })
        .collect();
    (n as i64, r)
}
