"""Synthetic benchmark dataset in the product's own storage layout.

The schema is created by the product (ScenarioStore) and the values are written by the product's ValueWriter
(backend/app/simulation/values.py): one Parquet file per run, ZSTD, row groups of 1,000 series x 1 week, sorted by
series and time. Series ids are assigned metric by metric (all P, then Q, I, U), as the existing generators do.

    .venv/bin/python generate.py                              # 50,000 elements, 8,760 hours (1.752 bn values)
    .venv/bin/python generate.py --elements 2000 --hours 336  # small set for trying the scripts

Values are synthetic (not a load flow). They are stored as float64 holding single precision, like measured data.
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow as pa

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.simulation import values  # noqa: E402
from app.simulation.store import ScenarioStore  # noqa: E402

START = 1767225600  # 2026-01-01T00:00Z
ANALYSIS, RUN, MAP = 'bench-analysis', 'bench-run', 'bench'
GRIDS = ('North', 'South', 'East', 'West', 'Central')
VOLTAGES = (380.0, 220.0, 110.0, 20.0)
# class, share of elements, name prefix
KINDS = (('ElmLne', 0.40, 'Line'), ('ElmTerm', 0.20, 'Bus'), ('ElmTr2', 0.10, 'Trf'),
         ('ElmLod', 0.20, 'Load'), ('ElmSym', 0.10, 'Gen'))
METRICS = (('P', 'Active power', 'MW'), ('Q', 'Reactive power', 'Mvar'), ('I', 'Current', 'kA'), ('U', 'Voltage', 'p.u.'))
SEED = 20261128


def elements(count):
    """Stable description of every element; grids are contiguous regions of the drawing, voltages mix within them."""
    result = []
    bounds = np.cumsum([share for _c, share, _p in KINDS])
    for i in range(count):
        slot = ((i * 37) % 100 + 0.5) / 100  # spreads the kinds evenly over the drawing
        class_name, _share, prefix = KINDS[int(np.searchsorted(bounds, slot))]
        result.append({'id': f'e{i:06d}', 'name': f'{prefix}_{i:06d}', 'class': class_name,
                       'grid': GRIDS[i * len(GRIDS) // count], 'kv': VOLTAGES[(i // 250) % len(VOLTAGES)]})
    return result


def shapes(hours):
    """Daily and yearly profiles shared by many elements: household, industry, solar, wind-like and flat."""
    h = np.arange(hours, dtype=np.float64)
    day, weekday = h % 24, ((h // 24) + 3) % 7  # 2026-01-01 is a Thursday
    weekend = np.where(weekday >= 5, 0.82, 1.0)
    winter = 1 + 0.18 * np.cos(2 * np.pi * h / 8760)
    household = (0.55 + 0.25 * np.exp(-0.5 * ((day - 8) / 2.2) ** 2) + 0.45 * np.exp(-0.5 * ((day - 19) / 2.6) ** 2)) * winter
    industry = (0.45 + 0.55 / (1 + np.exp(-(day - 6.5) * 2)) / (1 + np.exp((day - 17.5) * 2))) * weekend
    daylight = np.clip(np.sin(np.pi * (day - 6) / 13), 0, None) * ((day >= 6) & (day <= 19))
    solar = daylight * (0.62 - 0.38 * np.cos(2 * np.pi * h / 8760))
    rng = np.random.default_rng(SEED)
    knots = np.arange(0, hours + 36, 36)
    wind = np.interp(h, knots, rng.beta(2, 3, len(knots))) * (1 + 0.25 * np.cos(2 * np.pi * h / 8760))
    flat = 0.8 + 0.05 * np.sin(2 * np.pi * h / 168)
    return np.stack([household, industry, solar, wind, flat])


def element_series(i, element, base_shapes, hours):
    """P, Q, I, U of one element. Deterministic per element, independent of the order of generation."""
    rng = np.random.default_rng((SEED, i))
    kind = element['class']
    kv = element['kv']
    scale = rng.lognormal(math.log({380.0: 320, 220.0: 140, 110.0: 45, 20.0: 8}[kv]), 0.45)
    if kind == 'ElmSym':
        main = (2, 3, 4)[i % 3]
    elif kind == 'ElmLod':
        main = (0, 1)[i % 2]
    else:
        main = i % 5
    weights = rng.dirichlet([0.4] * 5) * 0.35
    weights[main] += 0.65
    profile = np.roll(weights @ base_shapes, int(rng.integers(-2, 3)))
    knots = np.arange(0, hours + 12, 12)
    slow = np.interp(np.arange(hours), knots, rng.normal(0, 0.07, len(knots)))
    p = scale * profile * (1 + slow + rng.normal(0, 0.025, hours))
    if kind in ('ElmLne', 'ElmTr2') and i % 7 == 0:
        p = -p  # flow against the branch direction
    angle = math.acos(rng.uniform(0.90, 0.995))
    q = p * math.tan(angle) + scale * 0.03 * rng.normal(0, 1, hours) + scale * rng.uniform(-0.05, 0.05)
    u = 1.035 - 0.045 * np.abs(p) / (scale * 1.6) + 0.012 * slow + rng.normal(0, 0.0025, hours) + rng.uniform(-0.012, 0.012)
    current = np.hypot(p, q) / (math.sqrt(3) * kv * u)
    series = [p, q, current, u]
    missing = None
    if i % 211 == 0:  # de-energised for a week: no valid value, never zero
        first = int(rng.integers(0, max(1, hours - 168)))
        missing = np.zeros(hours, dtype=bool)
        missing[first:first + 168] = True
    return [pa.array(s.astype(np.float32).astype(np.float64), mask=missing) for s in series]


def svg(items):
    """A Figma-style export: one group or shape per element with the element's name as id."""
    columns = 25  # elements per tile row
    per_tile = 500
    tiles = math.ceil(len(items) / per_tile)
    across = math.ceil(math.sqrt(tiles))
    width, height = across * 1040, math.ceil(tiles / across) * 860
    colours = {380.0: '#bd3544', 220.0: '#238653', 110.0: '#2468b4', 20.0: '#7851a9'}
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" fill="none" font-family="sans-serif">',
             '<g id="Background">']
    for tile in range(tiles):
        x, y = (tile % across) * 1040, (tile // across) * 860
        parts.append(f'<rect x="{x+6}" y="{y+6}" width="1028" height="848" rx="10" fill="#fafcfd" stroke="#dce3e8"/>'
                     f'<text x="{x+24}" y="{y+32}" fill="#334155" font-size="17">Region {tile+1:03d}</text>')
    parts.append('</g><g id="Elements">')
    for i, element in enumerate(items):
        tile, local = divmod(i, per_tile)
        row, column = divmod(local, columns)
        x = (tile % across) * 1040 + 24 + column * 40
        y = (tile // across) * 860 + 52 + row * 40
        name, colour, kind = element['name'], colours[element['kv']], element['class']
        if kind == 'ElmLne':
            parts.append(f'<path id="{name}" d="M{x} {y+16}H{x+16}V{y+24}H{x+34}" stroke="{colour}" stroke-width="2.5"/>')
        elif kind == 'ElmTerm':
            parts.append(f'<rect id="{name}" x="{x+2}" y="{y+17}" width="30" height="5" fill="{colour}"/>')
        elif kind == 'ElmTr2':
            parts.append(f'<g id="{name}"><path d="M{x} {y+20}h7M{x+27} {y+20}h7" stroke="{colour}" stroke-width="2"/>'
                         f'<circle cx="{x+13}" cy="{y+20}" r="7" stroke="{colour}" stroke-width="2"/>'
                         f'<circle cx="{x+21}" cy="{y+20}" r="7" stroke="{colour}" stroke-width="2"/></g>')
        elif kind == 'ElmLod':
            parts.append(f'<g id="{name}"><path d="M{x+17} {y+6}v14" stroke="{colour}" stroke-width="2"/>'
                         f'<path d="M{x+10} {y+20}h14l-7 12z" fill="{colour}" stroke="{colour}"/></g>')
        else:
            parts.append(f'<g id="{name}"><path d="M{x+17} {y+4}v8" stroke="{colour}" stroke-width="2"/>'
                         f'<circle cx="{x+17}" cy="{y+22}" r="10" stroke="{colour}" stroke-width="2"/></g>')
    parts.append('</g><g id="Labels">')
    for i in range(0, len(items), 25):
        tile, local = divmod(i, per_tile)
        parts.append(f'<text x="{(tile % across) * 1040 + 24}" y="{(tile // across) * 860 + 52 + local // columns * 40 + 6}" '
                     f'font-size="8" fill="#64748b">{items[i]["name"]}</text>')
    parts.append('</g></svg>')
    return ''.join(parts)


def build(directory, count, hours):
    directory.mkdir(parents=True, exist_ok=True)
    database = directory / 'bench.sqlite3'
    if database.exists():
        raise SystemExit(f'Dataset already exists: {database} (delete the folder to build it again)')
    started = time.perf_counter()
    items = elements(count)
    store = ScenarioStore(str(database))
    db = store.db
    with db:
        db.execute('INSERT INTO analysis_runs VALUES (?,?,?,?,?,?)', (RUN, 'Benchmark year', 'Benchmark', 'Year', 'synthetic', 'completed'))
        db.execute('INSERT INTO gl_assessments (id,native_run_id,project,study_case,engine_version,created_at,settings,'
                   'configuration,mode,status,source_system,period_start,period_end) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (ANALYSIS, RUN, 'Benchmark', 'Year', '-', '2026-11-28T00:00:00Z', '{}', '{}', 'qds', 'complete',
                    'synthetic', START, START + 3600 * (hours - 1)))
        db.executemany('INSERT INTO analysis_elements VALUES (?,?,?,?,?,?)',
                       ((RUN, e['id'], e['name'], e['class'], 'equipment',
                         f"Net\\{e['grid']}.ElmNet\\{e['name']}.{e['class']}") for e in items))
        db.executemany('INSERT INTO gl_elements (assessment_id,element_id,name,class_name,path,grid,nominal_kv) VALUES (?,?,?,?,?,?,?)',
                       ((ANALYSIS, e['id'], e['name'], e['class'], f"Net\\{e['grid']}.ElmNet\\{e['name']}.{e['class']}",
                         e['grid'], e['kv']) for e in items))
        db.executemany('INSERT INTO analysis_metrics (run_id,id,name,unit) VALUES (?,?,?,?)', ((RUN, *m) for m in METRICS))
        db.executemany('INSERT INTO analysis_series (id,run_id,metric_id,element_id) VALUES (?,?,?,?)',
                       ((m * count + i + 1, RUN, metric[0], e['id']) for m, metric in enumerate(METRICS) for i, e in enumerate(items)))

    writer = values.ValueWriter(str(database), RUN)
    stamps = [START + 3600 * k for k in range(hours)]
    base = shapes(hours)
    # The writer takes series in id order (metric by metric); the four series of a batch of elements are made once.
    batch = values.SERIES_PER_GROUP
    pending = [[] for _ in METRICS]
    spill = directory / 'spill'
    spill.mkdir(exist_ok=True)
    for first in range(0, count, batch):
        made = [element_series(i, items[i], base, hours) for i in range(first, min(first + batch, count))]
        for m in range(len(METRICS)):
            table = pa.table({'s': pa.concat_arrays([row[m] for row in made])})
            path = spill / f'{m}-{first}.arrow'
            with pa.ipc.new_file(path, table.schema) as sink:
                sink.write_table(table)
            pending[m].append(path)
        print(f'  profiles {min(first + batch, count):,}/{count:,}', flush=True)
    series_id = 0
    for m, metric in enumerate(METRICS):
        for path in pending[m]:
            with pa.memory_map(str(path)) as source:
                column = pa.ipc.open_file(source).read_all().column('s').combine_chunks()
                for k in range(len(column) // hours):
                    series_id += 1
                    writer.add(series_id, stamps, column.slice(k * hours, hours))
                writer._flush()  # a batch is exactly one row-group set; the mapped file can be dropped afterwards
            path.unlink()
        print(f'  written {metric[0]}: {writer.rows:,} values', flush=True)
    spill.rmdir()
    with db:
        stored = writer.close(db)
        db.execute('INSERT INTO pf_run_values (run_id,format,path,rows,bytes,sha256) VALUES (?,?,?,?,?,?)', (RUN, *stored))
        drawing = svg(items)
        db.execute('CREATE TABLE bench_maps (name TEXT PRIMARY KEY, svg BLOB NOT NULL)')
        db.execute('INSERT INTO bench_maps VALUES (?,?)', (MAP, drawing.encode()))
        db.executemany('INSERT INTO map_element_links VALUES (?,?,?)', ((MAP, e['name'], e['id']) for e in items))
    with db:  # map links are joined by element; without index and statistics SQLite scans them once per series
        db.execute('CREATE INDEX bench_links_by_element ON map_element_links(map_id, element_id)')
        db.execute('ANALYZE')
    db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    store.close()
    (directory / 'bench.svg').write_text(drawing, encoding='utf-8')
    value_file = values.folder(database) / f'{RUN}.parquet'
    manifest = {'elements': count, 'hours': hours, 'start': START, 'metrics': [m[0] for m in METRICS], 'series': count * 4,
                'values': stored[2], 'parquet_bytes': stored[3], 'sqlite_bytes': database.stat().st_size,
                'svg_bytes': len(drawing.encode()), 'database': database.name, 'parquet': value_file.name,
                'grids': list(GRIDS), 'voltages': list(VOLTAGES), 'run': RUN, 'analysis': ANALYSIS, 'map': MAP,
                'seed': SEED, 'build_seconds': round(time.perf_counter() - started, 1)}
    assert manifest['values'] == count * 4 * hours, manifest
    (directory / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(manifest, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--elements', type=int, default=50_000)
    parser.add_argument('--hours', type=int, default=8760)
    parser.add_argument('--out', type=Path, default=None)
    args = parser.parse_args()
    out = args.out or HERE / '.data' / ('full' if (args.elements, args.hours) == (50_000, 8760) else f'{args.elements}x{args.hours}')
    build(out.resolve(), args.elements, args.hours)


if __name__ == '__main__':
    main()
