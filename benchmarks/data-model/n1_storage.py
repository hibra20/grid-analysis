"""DATA-05: the raw n-1 / (n-1)' data in three storage variants - storage, writing, reading, queries.

    backend/.venv/bin/python benchmarks/data-model/n1_storage.py <copy-of-results.sqlite3> --work <empty folder> --scale 1 5

Reads the given database read-only (use a copy) and builds under --work:

    today     the product's tables, with their hex ids, exactly as the import writes them
    integer   the same tables with integer surrogate keys and integer cell states
    parquet   cells, pairs, time x column presence and hourly summaries as one ZSTD Parquet file per result, read with
              DuckDB; the small dimension and summary tables stay in an integer-keyed SQLite file

Every dimension is kept in all variants: result (calculation run), study time, contingency, column (equipment,
connection side, quantity), value, native code and cell state. Every query must return the same rows in every variant;
a difference stops the run. --scale N repeats the study times N times (values varied by +-0.5 %).
"""

import argparse
import json
import os
import platform
import random
import shutil
import sqlite3
import statistics
import time
from contextlib import closing
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

BATCH = 50_000                      # rows per executemany call, as the import uses
LIMIT_S = 60                        # a SQLite query that takes longer is stopped and reported as such
STATES = ['value', 'not_recorded', 'missing_row', 'missing_column', 'invalid', 'read_error', 'invalid_or_missing']
FACT_TABLES = ('result_values', 'result_pairs', 'result_time_columns', 'result_times', 'n1_hourly')
ALL_TABLES = (*FACT_TABLES, 'result_columns', 'contingencies', 'n1_columns', 'n1_pairs')

INTEGER_SCHEMA = '''
CREATE TABLE result_values (r INTEGER, c INTEGER, col INTEGER, t INTEGER, value REAL, code INTEGER, state INTEGER NOT NULL,
  PRIMARY KEY(r,c,col,t)) WITHOUT ROWID;
CREATE TABLE result_pairs (r INTEGER, t INTEGER, c INTEGER, PRIMARY KEY(r,c,t)) WITHOUT ROWID;
CREATE TABLE result_time_columns (r INTEGER, t INTEGER, col INTEGER, PRIMARY KEY(r,t,col)) WITHOUT ROWID;
CREATE TABLE result_times (r INTEGER, t INTEGER, PRIMARY KEY(r,t)) WITHOUT ROWID;
CREATE TABLE n1_hourly (r INTEGER, col INTEGER, t INTEGER, low REAL, low_c INTEGER, high REAL, high_c INTEGER,
  violations INTEGER NOT NULL, PRIMARY KEY(r,col,t)) WITHOUT ROWID;
'''
DIMENSIONS = '''
CREATE TABLE result_columns (r INTEGER, col INTEGER, element INTEGER NOT NULL, element_id TEXT, name TEXT, path TEXT,
  class_name TEXT, variable TEXT, side TEXT, metric TEXT, unit TEXT, PRIMARY KEY(r,col));
CREATE INDEX result_columns_element ON result_columns(r, element, metric);
CREATE TABLE contingencies (r INTEGER, c INTEGER, id TEXT, name TEXT, path TEXT, equipment TEXT, PRIMARY KEY(r,c));
CREATE TABLE n1_columns (r INTEGER, col INTEGER, metric TEXT NOT NULL, low REAL, low_t INTEGER, low_c INTEGER,
  high REAL, high_t INTEGER, high_c INTEGER, lower REAL, upper REAL, severity REAL, violation_times INTEGER NOT NULL,
  violations INTEGER NOT NULL, PRIMARY KEY(r,col));
CREATE TABLE n1_pairs (r INTEGER, c INTEGER, col INTEGER, post REAL NOT NULL, t INTEGER NOT NULL,
  over_n INTEGER NOT NULL, upper REAL, PRIMARY KEY(r,c,col)) WITHOUT ROWID;
CREATE INDEX n1_pairs_rank ON n1_pairs(r, post DESC, over_n DESC);
'''


# ---------------------------------------------------------------- source

class Source:
    """The n-1 tables of the copy, ids replaced by integers, as Arrow tables in import order."""

    def __init__(self, path):
        db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
        self.path = path
        self.results = [row for row in db.execute('SELECT id, kind, case_id FROM assessment_results ORDER BY rowid')]
        self.r = {row[0]: i + 1 for i, row in enumerate(self.results)}
        self.r_id = {i: k for k, i in self.r.items()}
        contingency_ids = sorted({row[0] for row in db.execute('SELECT DISTINCT id FROM contingencies')})
        self.c = {'': 0, **{k: i + 1 for i, k in enumerate(contingency_ids)}}
        self.c_id = {i: k for k, i in self.c.items()}
        elements = sorted({row[0] for row in db.execute('SELECT DISTINCT element_id FROM result_columns')})
        self.element = {k: i + 1 for i, k in enumerate(elements)}
        self.ddl = [row[0] for row in db.execute(
            'SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND tbl_name IN ({}) ORDER BY type DESC'.format(
                ','.join('?' * len(ALL_TABLES))), ALL_TABLES)]
        r, c, state = self.r, self.c, {s: i for i, s in enumerate(STATES)}

        def table(sql, names, types, convert):
            cursor = db.execute(sql)
            columns = [[] for _ in names]
            while rows := cursor.fetchmany(100_000):
                for target, values in zip(columns, zip(*map(convert, rows))):
                    target.extend(values)
            return pa.table({n: pa.array(v, k) for n, v, k in zip(names, columns, types)})

        i32, i64, f64, i8 = pa.int32(), pa.int64(), pa.float64(), pa.int8()
        # Import order: result after result, time after time.
        self.values = table('SELECT result_id,t,contingency_id,column_id,value,code,state FROM result_values '
                            'ORDER BY result_id,t,contingency_id,column_id', ('r', 't', 'c', 'col', 'value', 'code', 'state'),
                            (i32, i64, i32, i32, f64, i8, i8),
                            lambda x: (r[x[0]], x[1], c[x[2]], x[3], x[4], x[5], state[x[6]]))
        self.pairs = table('SELECT result_id,t,contingency_id FROM result_pairs ORDER BY result_id,t', ('r', 't', 'c'),
                           (i32, i64, i32), lambda x: (r[x[0]], x[1], c[x[2]]))
        self.time_columns = table('SELECT result_id,t,column_id FROM result_time_columns ORDER BY result_id,t,column_id',
                                  ('r', 't', 'col'), (i32, i64, i32), lambda x: (r[x[0]], x[1], x[2]))
        self.times = table('SELECT result_id,t FROM result_times ORDER BY result_id,t', ('r', 't'), (i32, i64),
                           lambda x: (r[x[0]], x[1]))
        self.hourly = table('SELECT result_id,column_id,t,low,low_contingency,high,high_contingency,violations '
                            'FROM n1_hourly ORDER BY result_id,t,column_id',
                            ('r', 'col', 't', 'low', 'low_c', 'high', 'high_c', 'violations'),
                            (i32, i32, i64, f64, i32, f64, i32, i32),
                            lambda x: (r[x[0]], x[1], x[2], x[3], c.get(x[4]), x[5], c.get(x[6]), x[7]))
        self.columns = [(r[x[0]], x[1], self.element[x[2]], x[2], x[3], x[4], x[5], x[6],
                         x[6].split(':')[2] if x[6].count(':') == 2 else '', x[7], x[8]) for x in db.execute(
            'SELECT result_id,column_id,element_id,name,path,class_name,variable,metric,unit FROM result_columns')]
        self.contingencies = [(r[x[0]], c[x[1]], x[1], x[2], x[3], x[4]) for x in db.execute(
            'SELECT result_id,id,name,path,equipment FROM contingencies')]
        self.n1_columns = [(r[x[0]], x[1], x[2], x[3], x[4], c.get(x[5]), x[6], x[7], c.get(x[8]), *x[9:]) for x in db.execute(
            'SELECT result_id,column_id,metric,low,low_t,low_contingency,high,high_t,high_contingency,lower,upper,'
            'severity,violation_times,violations FROM n1_columns')]
        self.n1_pairs = [(r[x[0]], c[x[1]], *x[2:]) for x in db.execute(
            'SELECT result_id,contingency_id,column_id,post,t,over_n,upper FROM n1_pairs')]
        db.close()
        self.span = pc.max(self.times['t']).as_py() - pc.min(self.times['t']).as_py() + 3600

    def scaled(self, table, k, noise):
        """Copy k of a fact table: study times shifted behind the previous copy, values varied."""
        if k == 0:
            return table
        out = table.set_column(table.schema.get_field_index('t'), 't', pc.add(table['t'], pa.scalar(k * self.span, pa.int64())))
        for name in ('value', 'low', 'high'):
            if name in out.column_names:
                index = pc.bit_wise_and(pa.array(range(k * 7, k * 7 + out.num_rows), pa.int64()), len(noise) - 1)
                out = out.set_column(out.schema.get_field_index(name), name, pc.multiply(out[name], noise.take(index)))
        return out


# ---------------------------------------------------------------- writing

def rows_of(source, name, table, strings):
    """Python tuples of one Arrow batch in the column order of the target table (the conversion is not timed)."""
    columns = [table[n].to_pylist() for n in table.column_names]
    data = dict(zip(table.column_names, columns))
    if not strings:
        order = {'result_values': ('r', 'c', 'col', 't', 'value', 'code', 'state'), 'result_pairs': ('r', 't', 'c'),
                 'result_time_columns': ('r', 't', 'col'), 'result_times': ('r', 't'),
                 'n1_hourly': ('r', 'col', 't', 'low', 'low_c', 'high', 'high_c', 'violations')}[name]
        return list(zip(*(data[n] for n in order)))
    rid = [source.r_id[v] for v in data['r']]
    cid = source.c_id
    if name == 'result_values':
        return list(zip(rid, data['t'], [cid[v] for v in data['c']], data['col'], data['value'], data['code'],
                        [STATES[v] for v in data['state']]))
    if name == 'result_pairs':
        return list(zip(rid, data['t'], [cid[v] for v in data['c']]))
    if name == 'result_time_columns':
        return list(zip(rid, data['t'], data['col']))
    if name == 'result_times':
        return list(zip(rid, data['t']))
    return list(zip(rid, data['col'], data['t'], data['low'], [cid.get(v) for v in data['low_c']], data['high'],
                    [cid.get(v) for v in data['high_c']], data['violations']))


def connect(path):
    db = sqlite3.connect(path)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA synchronous=NORMAL')
    return db


def fact_tables(source):
    return {'result_values': source.values, 'result_pairs': source.pairs, 'result_time_columns': source.time_columns,
            'result_times': source.times, 'n1_hourly': source.hourly}


def summaries_today(source):
    cid = source.c_id
    return {
        'result_columns': [(source.r_id[x[0]], x[1], x[3], x[4], x[5], x[6], x[7], x[9], x[10]) for x in source.columns],
        'contingencies': [(source.r_id[x[0]], x[2], x[3], x[4], x[5]) for x in source.contingencies],
        'n1_columns': [(source.r_id[x[0]], x[1], x[2], x[3], x[4], cid.get(x[5]), x[6], x[7], cid.get(x[8]), *x[9:])
                          for x in source.n1_columns],
        'n1_pairs': [(source.r_id[x[0]], cid[x[1]], *x[2:]) for x in source.n1_pairs],
    }


def write_sqlite(source, path, scale, noise, strings):
    db = connect(path)
    if strings:
        for sql in source.ddl:
            db.execute(sql)
        summaries = summaries_today(source)
    else:
        db.executescript(INTEGER_SCHEMA + DIMENSIONS)
        summaries = {'result_columns': source.columns, 'contingencies': source.contingencies,
                     'n1_columns': source.n1_columns, 'n1_pairs': source.n1_pairs}
    seconds = {}
    for name, base in fact_tables(source).items():
        spent = 0.0
        marks = ','.join('?' * len(base.column_names))
        for k in range(scale):
            table = source.scaled(base, k, noise)
            for start in range(0, table.num_rows, BATCH):
                rows = rows_of(source, name, table.slice(start, BATCH), strings)
                began = time.perf_counter()
                db.executemany(f'INSERT INTO {name} VALUES ({marks})', rows)
                spent += time.perf_counter() - began
            began = time.perf_counter()
            db.commit()
            spent += time.perf_counter() - began
        seconds[name] = spent
    for name, rows in summaries.items():
        if rows:
            db.executemany(f'INSERT INTO {name} VALUES ({",".join("?" * len(rows[0]))})', rows)
    db.commit()
    began = time.perf_counter()
    db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    seconds['checkpoint'] = time.perf_counter() - began
    db.close()
    return seconds


SORT = {'result_values': ('c', 'col', 't'), 'result_pairs': ('c', 't'), 'result_time_columns': ('t', 'col'), 'n1_hourly': ('col', 't')}


def write_parquet(source, folder, scale, noise):
    """One file per result and table. Timed like the SQLite insert: from the same Python rows to the finished file."""
    folder.mkdir()
    db = connect(folder / 'dimensions.sqlite3')
    db.executescript(DIMENSIONS + 'CREATE TABLE result_times (r INTEGER, t INTEGER, PRIMARY KEY(r,t)) WITHOUT ROWID;')
    for name, rows in (('result_columns', source.columns), ('contingencies', source.contingencies),
                       ('n1_columns', source.n1_columns), ('n1_pairs', source.n1_pairs)):
        if rows:
            db.executemany(f'INSERT INTO {name} VALUES ({",".join("?" * len(rows[0]))})', rows)
    for k in range(scale):
        db.executemany('INSERT INTO result_times VALUES (?,?)', rows_of(source, 'result_times', source.scaled(source.times, k, noise), False))
    db.commit()
    db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    db.close()
    seconds = {}
    for name, base in fact_tables(source).items():
        if name == 'result_times':
            continue
        spent = 0.0
        for result in sorted(set(base['r'].to_pylist())):
            parts = []
            for k in range(scale):
                # Scaled as a whole first, as for SQLite, so every variant holds the same varied values.
                whole_copy = source.scaled(base, k, noise)
                table = whole_copy.filter(pc.equal(whole_copy['r'], result))
                for start in range(0, table.num_rows, BATCH):
                    rows = rows_of(source, name, table.slice(start, BATCH), False)
                    names = {'result_values': ('r', 'c', 'col', 't', 'value', 'code', 'state'), 'result_pairs': ('r', 't', 'c'),
                             'result_time_columns': ('r', 't', 'col'),
                             'n1_hourly': ('r', 'col', 't', 'low', 'low_c', 'high', 'high_c', 'violations')}[name]
                    began = time.perf_counter()
                    columns = list(zip(*rows))
                    parts.append(pa.table({n: pa.array(v, base.schema.field(n).type) for n, v in zip(names, columns) if n != 'r'}))
                    spent += time.perf_counter() - began
            began = time.perf_counter()
            whole = pa.concat_tables(parts).sort_by([(column, 'ascending') for column in SORT[name]])
            pq.write_table(whole, folder / f'{name}.{result}.parquet', compression='zstd', row_group_size=122_880)
            spent += time.perf_counter() - began
        seconds[name] = spent
    return seconds


# ---------------------------------------------------------------- sizes

def sqlite_sizes(path):
    with closing(sqlite3.connect(path)) as db:
        found = {}
        for name, table, size in db.execute(
                'SELECT s.name, COALESCE(m.tbl_name, s.name), SUM(s.pgsize) FROM dbstat s LEFT JOIN sqlite_master m '
                'ON m.name = s.name GROUP BY s.name'):
            found[table] = found.get(table, 0) + size
    return found


def sizes(variant, work):
    if variant != 'parquet':
        found = sqlite_sizes(work / f'{variant}.sqlite3')
        found['total file'] = (work / f'{variant}.sqlite3').stat().st_size
        return found
    folder = work / 'parquet'
    found = {k: v for k, v in sqlite_sizes(folder / 'dimensions.sqlite3').items()}
    for file in folder.glob('*.parquet'):
        table = file.name.split('.')[0]
        found[table] = found.get(table, 0) + file.stat().st_size
    found['total file'] = sum(f.stat().st_size for f in folder.iterdir() if f.is_file())
    return found


# ---------------------------------------------------------------- queries

class Sqlite:
    def __init__(self, source, path, strings, pragmas=()):
        self.source, self.path, self.strings, self.pragmas = source, path, strings, pragmas

    def run(self, sql, params):
        # A new connection per request, as the dashboard opens one per request.
        with closing(sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True)) as db:
            for pragma in self.pragmas:
                db.execute(pragma)
            deadline = time.monotonic() + LIMIT_S
            db.set_progress_handler(lambda: time.monotonic() > deadline, 100_000)
            return db.execute(sql, params).fetchall()

    def series(self, r, c, col):
        if self.strings:
            rid, cid = self.source.r_id[r], self.source.c_id[c]
            rows = self.run(
                'SELECT tm.t, p.t, k.t, v.value, v.code, v.state FROM result_times tm '
                'LEFT JOIN result_pairs p ON p.result_id=tm.result_id AND p.t=tm.t AND p.contingency_id=? '
                'LEFT JOIN result_time_columns k ON k.result_id=tm.result_id AND k.t=tm.t AND k.column_id=? '
                'LEFT JOIN result_values v ON v.result_id=tm.result_id AND v.t=tm.t AND v.contingency_id=? AND v.column_id=? '
                'WHERE tm.result_id=? ORDER BY tm.t', (cid, col, cid, col, rid))
            state = {s: i for i, s in enumerate(STATES)}
            return [(a, b is not None, k is not None, v, code, None if s is None else state[s]) for a, b, k, v, code, s in rows]
        rows = self.run(
            'SELECT tm.t, p.t, k.t, v.value, v.code, v.state FROM result_times tm '
            'LEFT JOIN result_pairs p ON p.r=tm.r AND p.t=tm.t AND p.c=? '
            'LEFT JOIN result_time_columns k ON k.r=tm.r AND k.t=tm.t AND k.col=? '
            'LEFT JOIN result_values v ON v.r=tm.r AND v.t=tm.t AND v.c=? AND v.col=? WHERE tm.r=? ORDER BY tm.t',
            (c, col, c, col, r))
        return [(a, b is not None, k is not None, v, code, s) for a, b, k, v, code, s in rows]

    def pairs(self, r, start):
        window = '' if start is None else ' AND v.t>=?'
        extra = () if start is None else (start,)
        if self.strings:
            rows = self.run(
                'SELECT v.contingency_id, v.column_id, MAX(v.value), v.t, SUM(CASE WHEN v.value>COALESCE(k.upper,100) THEN 1 '
                'ELSE 0 END) over_n, k.upper FROM result_values v JOIN n1_columns k ON k.result_id=v.result_id AND '
                "k.column_id=v.column_id WHERE v.result_id=? AND k.metric='loading' AND v.contingency_id<>'' AND v.value IS NOT "
                f'NULL{window} GROUP BY v.contingency_id, v.column_id HAVING over_n>0', (self.source.r_id[r], *extra))
            return [(self.source.c[x[0]], *x[1:]) for x in rows]
        return self.run(
            'SELECT v.c, v.col, MAX(v.value), v.t, SUM(CASE WHEN v.value>COALESCE(k.upper,100) THEN 1 ELSE 0 END) over_n, k.upper '
            'FROM result_values v JOIN n1_columns k ON k.r=v.r AND k.col=v.col '
            f"WHERE v.r=? AND k.metric='loading' AND v.c<>0 AND v.value IS NOT NULL{window} GROUP BY v.c, v.col HAVING over_n>0",
            (r, *extra))

    def comparison(self, r, reference):
        if self.strings:
            rows = self.run(
                'SELECT v.contingency_id, v.column_id, v.t, v.value, o.value FROM result_values v '
                'JOIN result_columns c ON c.result_id=v.result_id AND c.column_id=v.column_id '
                'JOIN contingencies ct ON ct.result_id=v.result_id AND ct.id=v.contingency_id '
                'LEFT JOIN result_columns rc ON rc.result_id=? AND rc.element_id=c.element_id AND rc.metric=c.metric '
                'LEFT JOIN result_values o ON o.result_id=rc.result_id AND o.column_id=rc.column_id AND '
                "o.contingency_id=v.contingency_id AND o.t=v.t WHERE v.result_id=? AND c.metric='loading'",
                (self.source.r_id[reference], self.source.r_id[r]))
            return [(self.source.c[x[0]], *x[1:]) for x in rows]
        return self.run(
            'SELECT v.c, v.col, v.t, v.value, o.value FROM result_values v JOIN result_columns c ON c.r=v.r AND c.col=v.col '
            'JOIN contingencies ct ON ct.r=v.r AND ct.c=v.c '
            'LEFT JOIN result_columns rc ON rc.r=? AND rc.element=c.element AND rc.metric=c.metric '
            'LEFT JOIN result_values o ON o.r=rc.r AND o.col=rc.col AND o.c=v.c AND o.t=v.t '
            "WHERE v.r=? AND c.metric='loading'", (reference, r))

    def validation(self, r):
        if self.strings:
            marks = ','.join('?' * len(STATES))
            return self.run(
                "SELECT COALESCE(SUM(v.value IS NOT NULL AND (typeof(v.value) NOT IN ('integer','real') OR "
                "abs(v.value)>1.7976931348623157e308 OR (c.metric IN ('loading','voltage') AND v.value<0))),0),"
                f"COALESCE(SUM(v.state NOT IN ({marks}) OR (v.state='value' AND v.value IS NULL) OR (v.state<>'value' AND "
                'v.value IS NOT NULL)),0), COALESCE(SUM(c.column_id IS NULL),0), COUNT(*) FROM result_values v LEFT JOIN '
                'result_columns c ON c.result_id=v.result_id AND c.column_id=v.column_id WHERE v.result_id=?',
                (*STATES, self.source.r_id[r]))
        return self.run(
            "SELECT COALESCE(SUM(v.value IS NOT NULL AND (abs(v.value)>1.7976931348623157e308 OR (c.metric IN "
            "('loading','voltage') AND v.value<0))),0), COALESCE(SUM(v.state NOT BETWEEN 0 AND 6 OR (v.state=0 AND v.value "
            'IS NULL) OR (v.state<>0 AND v.value IS NOT NULL)),0), COALESCE(SUM(c.col IS NULL),0), COUNT(*) '
            'FROM result_values v LEFT JOIN result_columns c ON c.r=v.r AND c.col=v.col WHERE v.r=?', (r,))


class Parquet:
    def __init__(self, source, folder):
        self.folder = folder
        self.con = duckdb.connect()
        with closing(sqlite3.connect(folder / 'dimensions.sqlite3')) as db:
            for name, sql, schema in (
                    ('times', 'SELECT r,t FROM result_times', (('r', pa.int32()), ('t', pa.int64()))),
                    ('cols', 'SELECT r,col,element,metric FROM result_columns',
                     (('r', pa.int32()), ('col', pa.int32()), ('element', pa.int32()), ('metric', pa.string()))),
                    ('cont', 'SELECT r,c FROM contingencies', (('r', pa.int32()), ('c', pa.int32()))),
                    ('limits', 'SELECT r,col,metric,upper FROM n1_columns',
                     (('r', pa.int32()), ('col', pa.int32()), ('metric', pa.string()), ('upper', pa.float64())))):
                columns = list(zip(*db.execute(sql).fetchall())) or [[] for _ in schema]
                self.con.register('loading', pa.table({n: pa.array(v, k) for (n, k), v in zip(schema, columns)}))
                self.con.execute(f'CREATE TABLE {name} AS SELECT * FROM loading')
                self.con.unregister('loading')

    def file(self, table, r):
        return f"read_parquet('{(self.folder / f'{table}.{r}.parquet').as_posix()}')"

    def run(self, sql, params=()):
        with self.con.cursor() as cursor:
            return cursor.execute(sql, list(params)).fetchall()

    def series(self, r, c, col):
        return self.run(
            f'SELECT tm.t, p.t IS NOT NULL, k.t IS NOT NULL, v.value, v.code, v.state FROM times tm '
            f'LEFT JOIN (SELECT t FROM {self.file("result_pairs", r)} WHERE c=?) p ON p.t=tm.t '
            f'LEFT JOIN (SELECT t FROM {self.file("result_time_columns", r)} WHERE col=?) k ON k.t=tm.t '
            f'LEFT JOIN (SELECT t,value,code,state FROM {self.file("result_values", r)} WHERE c=? AND col=?) v ON v.t=tm.t '
            'WHERE tm.r=? ORDER BY tm.t', (c, col, c, col, r))

    def pairs(self, r, start):
        window = '' if start is None else ' AND v.t>=?'
        extra = () if start is None else (start,)
        return self.run(
            'SELECT v.c, v.col, MAX(v.value), arg_max(v.t, v.value), COUNT(*) FILTER (WHERE v.value>COALESCE(k.upper,100)) over_n, '
            f'k.upper FROM {self.file("result_values", r)} v JOIN limits k ON k.r=? AND k.col=v.col '
            f"WHERE k.metric='loading' AND v.c<>0 AND v.value IS NOT NULL{window} GROUP BY v.c, v.col, k.upper "
            'HAVING COUNT(*) FILTER (WHERE v.value>COALESCE(k.upper,100))>0', (r, *extra))

    def comparison(self, r, reference):
        return self.run(
            f'SELECT v.c, v.col, v.t, v.value, o.value FROM {self.file("result_values", r)} v '
            'JOIN cols c ON c.r=? AND c.col=v.col JOIN cont ct ON ct.r=? AND ct.c=v.c '
            'LEFT JOIN cols rc ON rc.r=? AND rc.element=c.element AND rc.metric=c.metric '
            f'LEFT JOIN {self.file("result_values", reference)} o ON o.col=rc.col AND o.c=v.c AND o.t=v.t '
            "WHERE c.metric='loading'", (r, r, reference))

    def validation(self, r):
        return self.run(
            "SELECT COALESCE(SUM((v.value IS NOT NULL AND (NOT isfinite(v.value) OR (c.metric IN ('loading','voltage') AND "
            'v.value<0)))::INT),0), COALESCE(SUM((v.state NOT BETWEEN 0 AND 6 OR (v.state=0 AND v.value IS NULL) OR (v.state<>0 '
            'AND v.value IS NOT NULL))::INT),0), COALESCE(SUM((c.col IS NULL)::INT),0), COUNT(*) '
            f'FROM {self.file("result_values", r)} v LEFT JOIN cols c ON c.r=? AND c.col=v.col', (r,))


def canonical(query, rows):
    """Order-independent form; for the overload pairs the time of the maximum may differ between ties."""
    if query.startswith('pairs'):
        return sorted((int(a), int(b), float(p), int(n), u) for a, b, p, _t, n, u in rows)
    return sorted((tuple(x) for x in rows), key=repr)


def run_queries(source, work, scale):
    # The same tables plus the one index the comparison query lacks.
    shutil.copy(work / 'today.sqlite3', work / 'today_indexed.sqlite3')
    with closing(sqlite3.connect(work / 'today_indexed.sqlite3')) as db:
        began = time.perf_counter()
        db.execute('CREATE INDEX result_columns_element ON result_columns(result_id, element_id, metric)')
        db.commit()
        index = {'build_s': time.perf_counter() - began,
                 'bytes': db.execute("SELECT SUM(pgsize) FROM dbstat WHERE name='result_columns_element'").fetchone()[0]}
    print('   extra index on today:', index, flush=True)
    engines = {
        'today': Sqlite(source, work / 'today.sqlite3', True),
        'today + index': Sqlite(source, work / 'today_indexed.sqlite3', True),
        'today + mmap/cache': Sqlite(source, work / 'today.sqlite3', True,
                                     ('PRAGMA mmap_size=8589934592', 'PRAGMA cache_size=-262144')),
        'integer': Sqlite(source, work / 'integer.sqlite3', False),
        'parquet': Parquet(source, work / 'parquet'),
    }
    rng = random.Random(5)
    n1 = [source.r[i] for i, kind, _case in source.results if kind in ('n-1', "(n-1)'")]
    case = {source.r[i]: (kind, c) for i, kind, c in source.results}
    reference = {r: next((o for o in n1 if case[o] == ('n-1', case[r][1])), None) for r in n1 if case[r][0] == "(n-1)'"}
    cells = source.values.num_rows
    picks = [source.values.slice(rng.randrange(cells), 1).to_pylist()[0] for _ in range(60)]
    picks = [(p['r'], p['c'], p['col']) for p in picks]
    largest = max(n1, key=lambda r: pc.sum(pc.equal(source.values['r'], r)).as_py())
    prime = max(reference, key=lambda r: pc.sum(pc.equal(source.values['r'], r)).as_py())
    stamps = sorted(source.times.filter(pc.equal(source.times['r'], largest))['t'].to_pylist())
    window = stamps[-7] + (scale - 1) * source.span
    work_list = [
        ('series: one element, one contingency, all times (60 requests)', [('series', p) for p in picks]),
        ('pairs: last 7 study times of one sweep', [('pairs', (largest, window))]),
        ('pairs: whole sweep (as written at import)', [('pairs', (largest, None))]),
        ('comparison: every loading cell with its reference sweep', [('comparison', (prime, reference[prime]))]),
        ('validation scan of every sweep', [('validation', (r,)) for r in n1]),
    ]
    measured = {}
    for title, calls in work_list:
        expected = None
        for variant, engine in engines.items():
            times, found = [], None
            stopped = False
            for _repeat in range(3):
                began = time.perf_counter()
                try:
                    found = [getattr(engine, name)(*args) for name, args in calls]
                except sqlite3.OperationalError as error:
                    if 'interrupted' not in str(error):
                        raise
                    stopped = True
                    break
                times.append((time.perf_counter() - began) * 1000)
            if stopped:
                measured.setdefault(title, {})[variant] = f'stopped after {LIMIT_S} s'
                continue
            form = [canonical(name, rows) for (name, _a), rows in zip(calls, found)]
            if expected is None:
                expected = form
            elif form != expected:
                at = next(i for i, (a, b) in enumerate(zip(form, expected)) if a != b)
                raise SystemExit(f'{variant} differs from today in "{title}", call {at}: '
                                 f'{len(form[at])} vs {len(expected[at])} rows, {form[at][:2]} vs {expected[at][:2]}')
            measured.setdefault(title, {})[variant] = statistics.median(times)
        measured[title]['rows'] = sum(len(x) for x in expected)
        print('  ', title, {k: round(v, 1) if isinstance(v, float) else v for k, v in measured[title].items()}, flush=True)
    return {'extra_index': index, **measured}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('database', type=Path)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--scale', type=int, nargs='+', default=[1])
    parser.add_argument('--out', type=Path, default=Path(__file__).parent / 'results/n1_storage.json')
    args = parser.parse_args()
    began = time.time()
    source = Source(args.database)
    print(f'source loaded in {time.time() - began:.0f} s: {source.values.num_rows:,} cells', flush=True)
    generator = random.Random(11)
    noise = pa.array([1 + generator.uniform(-0.005, 0.005) for _ in range(1 << 16)], pa.float64())
    report = {'machine': {'system': platform.platform(), 'cpus': os.cpu_count(), 'sqlite': sqlite3.sqlite_version,
                          'duckdb': duckdb.__version__, 'pyarrow': pa.__version__},
              'source': args.database.name, 'scales': {}}
    for scale in args.scale:
        work = args.work / f'scale{scale}'
        if work.exists():
            raise SystemExit(f'{work} exists; give an empty work folder.')
        work.mkdir(parents=True)
        entry = {'rows': {n: t.num_rows * scale for n, t in fact_tables(source).items()}}
        print(f'scale {scale}: writing', flush=True)
        entry['write_s'] = {'today': write_sqlite(source, work / 'today.sqlite3', scale, noise, True),
                            'integer': write_sqlite(source, work / 'integer.sqlite3', scale, noise, False),
                            'parquet': write_parquet(source, work / 'parquet', scale, noise)}
        entry['bytes'] = {v: sizes(v, work) for v in ('today', 'integer', 'parquet')}
        for variant in ('today', 'integer', 'parquet'):
            print(f'   {variant:8} write {sum(entry["write_s"][variant].values()):7.1f} s   '
                  f'{entry["bytes"][variant]["total file"] / 1e6:8.1f} MB', flush=True)
        print(f'scale {scale}: queries (ms, median of 3)', flush=True)
        entry['query_ms'] = run_queries(source, work, scale)
        report['scales'][scale] = entry
        args.out.parent.mkdir(exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1) + '\n')
        shutil.rmtree(work)
    print('written', args.out)


if __name__ == '__main__':
    main()
