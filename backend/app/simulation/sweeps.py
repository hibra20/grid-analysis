"""The cells of an n-1 result: one immutable Parquet file per result, `<database>.values/<result id>.parquet`.

SQLite keeps the study times, columns, contingencies and the summaries (n1_columns, n1_pairs, n1_times); `sweep_values`
names the file of a result. A result imported before layout 27 has no entry there and keeps its cells in the SQLite tables
result_values, result_pairs, result_time_columns and n1_hourly. The readers here answer the same for both.

Columns of a file, sorted by column_id, contingency_id, t:

    column_id       result_columns.column_id, or ROWS for a row that says something about the contingency itself
    contingency_id  contingencies.id; '' in a row that says something about the column itself
    t               epoch seconds UTC
    value           the value; NULL when there is none
    code            the return code of PowerFactory for the cell; NULL when it is not known
    state           a cell state (states.py)

A contingency calculated at a study time has a row in ROWS: state 'value' when it converged, 'not_converged' when it did
not. A column that was not recorded at a study time has a row with the state 'missing_column'. A cell that is not
in the file although its contingency converged and its column was recorded lies inside the recording limits.
"""

import json
import os
import stat
from array import array

from app.simulation import values
from app.simulation.names import has_table

ROWS = -1
# Columns collected before they are sorted and written: bounds the memory of the import, not the file.
COLUMNS_PER_GROUP = 256
ROW_GROUP_ROWS = 262_144

TABLES = """
-- n-1 results whose cells live in a Parquet file (path relative to <database>.values), layout 27; see sweeps.py.
CREATE TABLE IF NOT EXISTS sweep_values (
    result_id TEXT PRIMARY KEY REFERENCES assessment_results(id), format TEXT NOT NULL, path TEXT NOT NULL,
    rows INTEGER NOT NULL, bytes INTEGER NOT NULL, sha256 TEXT NOT NULL
);
-- The course of an n-1 result over its study times: the extremes over every element and contingency with where they occur,
-- how many cells, elements and contingencies are beyond a limit, how many contingencies were calculated and how many of
-- them did not converge. Written at import.
CREATE TABLE IF NOT EXISTS n1_times (
    result_id TEXT NOT NULL REFERENCES assessment_results(id), metric TEXT NOT NULL, t INTEGER NOT NULL,
    low REAL, low_column INTEGER, low_contingency TEXT, high REAL, high_column INTEGER, high_contingency TEXT,
    violations INTEGER NOT NULL, elements INTEGER NOT NULL, contingencies INTEGER NOT NULL,
    calculated INTEGER NOT NULL, not_converged INTEGER NOT NULL,
    PRIMARY KEY(result_id, metric, t)
) WITHOUT ROWID;
"""


def cell_schema(pa):
    return pa.schema([
        pa.field('column_id', pa.int32(), nullable=False),
        pa.field('contingency_id', pa.dictionary(pa.int32(), pa.string()), nullable=False),
        pa.field('t', pa.int64(), nullable=False), pa.field('value', pa.float64()), pa.field('code', pa.int16()),
        pa.field('state', pa.dictionary(pa.int32(), pa.string()), nullable=False)])


STATES = ('value', 'not_converged', 'missing_column', 'read_error', 'invalid')
_STATE = {name: number for number, name in enumerate(STATES)}


class SweepWriter:
    """Writes the cells of one result and gathers its summaries on the way.

    `columns` = {column_id: (metric, lower, upper)}, `contingencies` = the ids in the order of their numbers, `times` =
    the study times. First rows(), then cells() once per column, ascending, then close().
    """

    def __init__(self, database, result_id, columns, contingencies, times):
        self.pa, self.pq = values._arrow()
        import pyarrow.compute as pc
        self.pc = pc
        self.result_id, self.columns = result_id, columns
        self.names = list(contingencies)
        self.ids = self.pa.array(self.names, self.pa.string())
        self.states = self.pa.array(STATES, self.pa.string())
        self.times = list(times)
        base = values.folder(database)
        base.mkdir(parents=True, exist_ok=True)
        self.name = result_id + '.parquet'
        self.target, self.partial = base / self.name, base / (self.name + '.partial')
        self.schema = cell_schema(self.pa)
        self.writer = self.pq.ParquetWriter(self.partial, self.schema, compression=values.COMPRESSION, write_statistics=True)
        self.count = 0
        self.pending = []
        # What n1_times needs, per metric, reduced after every group of columns: the lowest and highest cell of a study time,
        # how many cells and elements are beyond a limit there, and which contingencies.
        self.metrics = {metric: {'low': [], 'high': [], 'cells': [], 'elements': [], 'contingencies': []}
                        for metric, _lower, _upper in columns.values()}
        self.column_rows, self.pair_rows = [], []
        self.calculated, self.failed = {}, {}
        self.unreadable = 0

    def _table(self, column, contingency, t, value, code, state):
        pa = self.pa
        # The dictionary holds every contingency and one entry for ''.
        ids = pa.concat_arrays([self.ids, pa.array([''], pa.string())])
        return pa.table([
            column.cast(pa.int32()), pa.DictionaryArray.from_arrays(contingency.cast(pa.int32()), ids), t.cast(pa.int64()),
            value.cast(pa.float64()), code.cast(pa.int16()),
            pa.DictionaryArray.from_arrays(state.cast(pa.int32()), self.states)], schema=self.schema)

    def _write(self, table):
        if table.num_rows:
            self.writer.write_table(table, row_group_size=ROW_GROUP_ROWS)
            self.count += table.num_rows

    def rows(self, present):
        """`present` = [(t, numbers of the contingencies calculated, numbers of those that did not converge)]."""
        pa, pc = self.pa, self.pc
        contingency, t, state = array('i'), array('q'), array('i')
        for moment, calculated, failed in present:
            self.calculated[moment], self.failed[moment] = len(calculated), len(failed)
            contingency.extend(calculated)
            t.extend([moment] * len(calculated))
            state.extend([_STATE['not_converged'] if number in failed else _STATE['value'] for number in calculated])
        found = pa.table({'c': pa.array(contingency, pa.int32()), 't': pa.array(t, pa.int64()), 's': pa.array(state, pa.int32())})
        found = found.take(pc.sort_indices(found, sort_keys=[('c', 'ascending'), ('t', 'ascending')])).combine_chunks()
        count = found.num_rows
        self._write(self._table(pa.repeat(pa.scalar(ROWS, pa.int32()), count), _flat(found['c']), _flat(found['t']),
                                pa.nulls(count, pa.float64()), pa.nulls(count, pa.int16()), _flat(found['s'])))

    def cells(self, column, parts, bad=(), missing=()):
        """The cells of one column: `parts` = [(t, contingency numbers as Arrow int32, values as Arrow float64)], where a
        cell inside the recording limits is -inf and one without a value is +inf. `bad` = [(contingency number, t, code,
        state)] of the cells without a value, `missing` = study times at which the column was not recorded."""
        pa, pc = self.pa, self.pc
        numbers, stamps, found = [], [], []
        for moment, contingency, value in parts:
            numbers.append(contingency)
            stamps.append(pa.repeat(pa.scalar(moment, pa.int64()), len(value)))
            found.append(value)
        if found:
            value = pa.concat_arrays(found)
            finite = pc.is_finite(value)
            table = pa.table({'c': pa.concat_arrays(numbers).filter(finite), 't': pa.concat_arrays(stamps).filter(finite),
                              'v': value.filter(finite)})
        else:
            table = pa.table({'c': pa.array([], pa.int32()), 't': pa.array([], pa.int64()), 'v': pa.array([], pa.float64())})
        count = table.num_rows
        self.unreadable += len(bad)
        extra = [(number, moment, code, _STATE[state]) for number, moment, code, state in bad]
        extra += [(len(self.ids), moment, None, _STATE['missing_column']) for moment in missing]
        table = pa.table({
            'k': pa.repeat(pa.scalar(column, pa.int32()), count), 'c': _flat(table['c']), 't': _flat(table['t']), 'v': _flat(table['v']),
            'e': pa.repeat(pa.scalar(0, pa.int16()), count), 's': pa.repeat(pa.scalar(_STATE['value'], pa.int32()), count)})
        if extra:  # rarely; pa.array() of a list is slow without pandas, it looks for the package every time
            number, moment, code, state = zip(*extra)
            table = pa.concat_tables([table, pa.table({
                'k': pa.repeat(pa.scalar(column, pa.int32()), len(extra)), 'c': pa.array(number, pa.int32()),
                't': pa.array(moment, pa.int64()), 'v': pa.nulls(len(extra), pa.float64()), 'e': pa.array(code, pa.int16()),
                's': pa.array(state, pa.int32())})])
        self.pending.append(table)
        if len(self.pending) >= COLUMNS_PER_GROUP:
            self._flush()

    def _flush(self):
        if not self.pending:
            return
        table = self.pa.concat_tables(self.pending)
        self.pending = []
        table = table.take(self.pc.sort_indices(table, sort_keys=[
            ('k', 'ascending'), ('c', 'ascending'), ('t', 'ascending')]))
        self._write(self._table(*(_flat(table[name]) for name in 'kctves')))
        self._summarise(table.filter(self.pc.equal(table['s'], _STATE['value'])).select(['k', 'c', 't', 'v']).combine_chunks())
        self._reduce()

    def _reduce(self):
        pa, pc = self.pa, self.pc
        for found in self.metrics.values():
            for side, order in (('low', 'ascending'), ('high', 'descending')):
                if len(found[side]) > 1:
                    found[side] = [_first(pc, pa.concat_tables(found[side]), [
                        ('t', 'ascending'), ('v', order), ('k', 'ascending'), ('c', 'ascending')], 't')]
            for name in ('cells', 'elements'):
                if len(found[name]) > 1:
                    found[name] = [pa.concat_tables(found[name]).group_by('t').aggregate([('n', 'sum')]).rename_columns(['t', 'n'])]
            if len(found['contingencies']) > 1:
                found['contingencies'] = [pa.concat_tables(found['contingencies']).group_by(['t', 'c']).aggregate([])]

    def _summarise(self, table):
        """The extremes of the collected columns, at each study time and over all, and their pairs beyond the upper limit.
        All columns of a group at once: one sort instead of several per column."""
        pa, pc = self.pa, self.pc
        present = sorted(pc.unique(table['k']).to_pylist())
        if not present:
            return
        place = pc.index_in(table['k'], pa.array(present, pa.int32()))
        known = [self.columns[column] for column in present]
        lower, upper = (pa.array([limits[side] for limits in known], pa.float64()).take(place) for side in (1, 2))
        beyond = table.filter(pc.or_(pc.fill_null(pc.greater(table['v'], upper), False), pc.fill_null(pc.less(table['v'], lower), False)))
        metrics = pa.array([limits[0] for limits in known], pa.string())
        for metric in sorted({limits[0] for limits in known}):
            own = pa.array([number for number, limits in zip(present, known) if limits[0] == metric], pa.int32())
            cells, gathered = table.filter(pc.is_in(table['k'], own)), self.metrics[metric]
            for side, order in (('low', 'ascending'), ('high', 'descending')):
                gathered[side].append(_first(pc, cells, [('t', 'ascending'), ('v', order), ('k', 'ascending'), ('c', 'ascending')], 't')
                                      .select(['c', 't', 'v', 'k']))
            over = beyond.filter(pc.is_in(beyond['k'], own))
            if over.num_rows:
                for name, rows in (('cells', over), ('elements', over.group_by(['t', 'k']).aggregate([]))):
                    gathered[name].append(rows.group_by('t').aggregate([([], 'count_all')]).rename_columns(['t', 'n']))
                gathered['contingencies'].append(over.select(['t', 'c']))
        best, worst = ({row['k']: row for row in _first(pc, table, [
            ('k', 'ascending'), ('v', order), ('t', 'ascending'), ('c', 'ascending')], 'k').to_pylist()} for order in ('ascending', 'descending'))
        counts = {row['k']: (row['t_count_distinct'], row['t_count']) for row in
                  beyond.group_by('k').aggregate([('t', 'count_distinct'), ('t', 'count')]).to_pylist()}
        for column, (metric, low, high) in zip(present, known):
            least, most = best[column], worst[column]
            excess = [value for value in (None if high is None else most['v'] - high,
                                          None if low is None else low - least['v']) if value is not None]
            self.column_rows.append((
                self.result_id, column, metric, least['v'], least['t'], self._id(least['c']), most['v'], most['t'], self._id(most['c']),
                low, high, max(excess) if excess else None, *counts.get(column, (0, 0))))
        loading = pc.fill_null(pc.equal(metrics.take(place), 'loading'), False)
        over = table.filter(pc.and_(loading, pc.greater(table['v'], pc.fill_null(upper, 100.0))))
        if over.num_rows:
            # Of every column and contingency the highest value, the earliest time first; `table` is in the order of both.
            over = over.append_column('pair', pc.add(pc.multiply(pc.cast(over['k'], pa.int64()), len(self.ids)), over['c']))
            times_over = {row['values']: row['counts'] for row in pc.value_counts(over['pair']).to_pylist()}
            top = _first(pc, over, [('pair', 'ascending'), ('v', 'descending'), ('t', 'ascending')], 'pair')
            self.pair_rows.extend((self.result_id, self._id(row['c']), row['k'], row['v'], row['t'], times_over[row['pair']],
                                   self.columns[row['k']][2]) for row in top.to_pylist())

    def _id(self, number):
        return self.names[number]

    def _time_rows(self):
        """n1_times: one row per metric and study time."""
        self._reduce()
        rows = []
        for metric, found in sorted(self.metrics.items()):
            edges = [{t: (value, column, self._id(number)) for table in found[side] for t, value, column, number in zip(
                *(table[name].to_pylist() for name in 'tvkc'))} for side in ('low', 'high')]
            cells, elements = [{t: n for table in found[name] for t, n in zip(table['t'].to_pylist(), table['n'].to_pylist())}
                               for name in ('cells', 'elements')]
            contingencies = {}
            for table in found['contingencies']:
                for t, _number in set(zip(table['t'].to_pylist(), table['c'].to_pylist())):
                    contingencies[t] = contingencies.get(t, 0) + 1
            for t in self.times:
                rows.append((self.result_id, metric, t, *(value for side in edges for value in side.get(t, (None, None, None))),
                             cells.get(t, 0), elements.get(t, 0), contingencies.get(t, 0), self.calculated.get(t, 0),
                             self.failed.get(t, 0)))
        return rows

    def close(self, db):
        """Finish the file and store its entry and the summaries, inside the transaction of the import."""
        self._flush()
        self.writer.close()
        digest, size = values.checksum(self.partial), self.partial.stat().st_size
        os.replace(self.partial, self.target)
        self.target.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        db.execute('INSERT INTO sweep_values VALUES(?,?,?,?,?,?)',
                   (self.result_id, 'parquet', self.name, self.count, size, digest))
        db.executemany('INSERT INTO n1_columns VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', self.column_rows)
        db.executemany('INSERT INTO n1_pairs VALUES(?,?,?,?,?,?,?)', self.pair_rows)
        db.executemany('INSERT INTO n1_times VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', self._time_rows())

    def abort(self):
        """Remove the file: the result is not stored."""
        try:
            self.writer.close()
        except Exception:
            pass
        self.partial.unlink(missing_ok=True)
        if self.target.exists():
            self.target.chmod(stat.S_IRUSR | stat.S_IWUSR)
            self.target.unlink()


def _flat(column):
    """A table column as one array."""
    combined = column.combine_chunks()
    return combined if not hasattr(combined, 'chunks') else combined.chunk(0) if combined.num_chunks else combined


def _first(pc, table, keys, group):
    """The first row of every value of `group` in the order of `keys`, which begin with `group`."""
    ordered = table.take(pc.sort_indices(table, sort_keys=keys)).combine_chunks()
    marks = _flat(ordered[group])
    if len(marks) < 2:
        return ordered
    changes = pc.not_equal(marks.slice(1), marks.slice(0, len(marks) - 1))
    import pyarrow as pa
    return ordered.filter(pa.concat_arrays([pa.array([True]), changes]))


def location(db, result_id):
    """(file, sha256) of a result with a file of its own; None when its cells are in SQLite."""
    if not has_table(db, 'sweep_values'):
        return None
    row = db.execute('SELECT path, sha256 FROM sweep_values WHERE result_id=?', (result_id,)).fetchone()
    return None if row is None else (values.folder(values.database_of(db)) / row[0], row[1])


def _fetch(sql, params):
    with values._instance().cursor() as cursor:
        return cursor.execute(sql, params).fetchall()


_SERIES_ROW = values._row_type(['t', 'pair_time', 'column_time', 'value', 'code', 'state'])


def series_rows(db, result_id, column, contingency, start=None, end=None, limit=1000, offset=0):
    """One row per study time in [start, end): t, pair_time (NULL: the contingency was not calculated), column_time (NULL:
    the element was not recorded), value, code, state (NULL: inside the recording limits)."""
    condition, params = '', [result_id]
    for operator, bound in (('>=', start), ('<', end)):
        if bound is not None:
            condition += ' AND tm.t' + operator + '?'
            params.append(bound)
    found = location(db, result_id)
    if found is None:
        return db.execute(
            'SELECT tm.t, p.t AS pair_time, c.t AS column_time, v.value, v.code, v.state FROM result_times tm '
            'LEFT JOIN result_pairs p ON p.result_id=tm.result_id AND p.t=tm.t AND p.contingency_id=? '
            'LEFT JOIN result_time_columns c ON c.result_id=tm.result_id AND c.t=tm.t AND c.column_id=? '
            'LEFT JOIN result_values v ON v.result_id=tm.result_id AND v.t=tm.t AND v.contingency_id=? AND v.column_id=? '
            'WHERE tm.result_id=?' + condition + ' ORDER BY tm.t LIMIT ? OFFSET ?',
            (contingency, column, contingency, column, *params, limit, offset)).fetchall()
    times = [row[0] for row in db.execute('SELECT tm.t FROM result_times tm WHERE tm.result_id=?' + condition +
                                          ' ORDER BY tm.t LIMIT ? OFFSET ?', (*params, limit, offset))]
    if not times:
        return []
    recorded = db.execute('SELECT 1 FROM result_columns WHERE result_id=? AND column_id=?', (result_id, column)).fetchone()
    rows, cells, absent = {}, {}, set()
    for number, name, t, value, code, state in _fetch(
            "SELECT column_id, contingency_id, t, value, code, state FROM read_parquet(?) WHERE column_id IN (?,?) "
            "AND contingency_id IN (?,'') AND t BETWEEN ? AND ?",
            [str(found[0]), ROWS, column, contingency, times[0], times[-1]]):
        if number == ROWS:
            rows[t] = state
        elif name == '':
            absent.add(t)
        else:
            cells[t] = value, code, state
    result = []
    for t in times:
        value, code, state = cells.get(t, (None, None, None))
        if state is None and rows.get(t) == 'not_converged':
            state = 'not_converged'
        result.append(_SERIES_ROW._make((t, t if t in rows else None, None if t in absent or recorded is None else t, value, code, state)))
    return result


def _bounded(off):
    """The windows [(key, start, end)] with numbers for the ends an outage leaves open."""
    return [(key, -1e15 if start is None else start, 1e15 if end is None else end) for key, start, end in off]


def overload_pairs(db, result_id, start=None, end=None, off=None):
    """[(contingency, column, highest loading, its time, study times above the limit, limit)] in [start, end], both inclusive.
    With `off` = [(column, start, end)] only of these columns, without the study times in [start, end) of each."""
    found = location(db, result_id)
    window, params = '', []
    for operator, bound in (('>=', start), ('<=', end)):
        if bound is not None:
            window += ' AND v.t' + operator + '?'
            params.append(bound)
    chosen = None if off is None else {column for column, _start, _end in off}
    if chosen is not None:
        window += ' AND NOT EXISTS (SELECT 1 FROM away o WHERE o.key=v.column_id AND v.t>=o.t0 AND v.t<o.t1)'
    if found is None:
        # SQLite returns t of the row that holds the maximum (bare column next to MAX).
        given, only = [], ''
        if chosen is not None:
            given, only = [json.dumps(_bounded(off))], ' AND ' + values.sqlite_in('v.column_id')
        return db.execute(
            ('' if chosen is None else 'WITH ' + AWAY_SQL) +
            'SELECT v.contingency_id, v.column_id, MAX(v.value) post, v.t, '
            'SUM(CASE WHEN v.value > COALESCE(k.upper, 100) THEN 1 ELSE 0 END) over_n, k.upper '
            'FROM result_values v JOIN n1_columns k ON k.result_id=v.result_id AND k.column_id=v.column_id '
            "WHERE v.result_id=? AND k.metric='loading' AND v.contingency_id<>'' AND v.value IS NOT NULL" + window + only +
            ' GROUP BY v.contingency_id, v.column_id HAVING over_n > 0',
            [*given, result_id, *params, *([json.dumps(sorted(chosen))] if only else [])]).fetchall()
    import pyarrow as pa
    limits = db.execute("SELECT column_id, upper FROM n1_columns WHERE result_id=? AND metric='loading' AND "
                        '(violations > 0 OR (upper IS NULL AND high > 100))', (result_id,)).fetchall()
    if chosen is not None:
        limits = [row for row in limits if row[0] in chosen]
    if not limits:
        return []
    with values._instance().cursor() as cursor:
        if chosen is not None:
            cursor.register('away', _away(pa, _bounded(off), pa.int32()))
        cursor.register('limits', pa.table({'column_id': pa.array([row[0] for row in limits], pa.int32()),
                                            'upper': pa.array([row[1] for row in limits], pa.float64())}))
        return cursor.execute(
            'SELECT v.contingency_id, v.column_id, MAX(v.value), MIN_BY(v.t, (-v.value, v.t)), '
            'COUNT(*) FILTER (v.value > COALESCE(k.upper, 100)) AS over_n, ANY_VALUE(k.upper) '
            "FROM read_parquet(?) v JOIN limits k USING(column_id) WHERE v.state='value'" + window +
            ' GROUP BY v.contingency_id, v.column_id HAVING over_n > 0', [str(found[0]), *params]).fetchall()


# How (n-1)' stands against n-1 at one contingency and study time, the most important first (calculation package).
CHANGES = ('new', 'worsened', 'not_comparable', 'pre_existing', 'improved', 'resolved')
# Increase or decrease (percentage points) from which a branch beyond its limit in both sweeps counts as changed.
CHANGE_TOLERANCE = 0.1
_NUMERIC = 1e-9
# The times at which equipment is switched off, [[key, start, end]] as a JSON list (SQLite); DuckDB gets _away.
AWAY_SQL = ("away AS MATERIALIZED (SELECT json_extract(value, '$[0]') AS key, json_extract(value, '$[1]') AS t0, "
            "json_extract(value, '$[2]') AS t1 FROM json_each(?)) ")


def _away(pa, off, kind):
    return pa.table({'key': pa.array([row[0] for row in off], kind), 't0': pa.array([row[1] for row in off], pa.float64()),
                     't1': pa.array([row[2] for row in off], pa.float64())})


def _side_sql(found, side):
    """(FROM and WHERE of the cells v of the branches c, joins of one side to a key k, its state, parameters of each) of a sweep.
    The state is 'value', 'inside' (not recorded: within the recording limits) or 'open' (nothing to compare with)."""
    if found[0] is None:
        # In this order by key: without statistics SQLite would read the whole list of branches for every cell.
        source = ('contingencies g CROSS JOIN compared c CROSS JOIN result_values v ON v.result_id=g.result_id '
                  f'AND v.contingency_id=g.id AND v.column_id=c.{side} WHERE g.result_id=?')
        given = [found[1]]
        joins = (f' LEFT JOIN result_values {side} ON {side}.result_id=? AND {side}.column_id=k.{side} '
                 f'AND {side}.contingency_id=k.contingency_id AND {side}.t=k.t'
                 f' LEFT JOIN result_pairs {side}p ON {side}p.result_id=? AND {side}p.contingency_id=k.contingency_id AND {side}p.t=k.t'
                 f' LEFT JOIN result_time_columns {side}g ON {side}g.result_id=? AND {side}g.column_id=k.{side} AND {side}g.t=k.t')
        absent, failed = f'{side}g.t IS NULL', f"{side}.state='not_converged'"
    else:
        source, given = f'read_parquet(?) v JOIN compared c ON c.{side}=v.column_id WHERE true', [str(found[0])]
        joins = (f' LEFT JOIN read_parquet(?) {side} ON {side}.column_id=k.{side} AND {side}.contingency_id=k.contingency_id '
                 f'AND {side}.t=k.t'
                 f' LEFT JOIN read_parquet(?) {side}p ON {side}p.column_id={ROWS} AND {side}p.contingency_id=k.contingency_id '
                 f'AND {side}p.t=k.t'
                 f" LEFT JOIN read_parquet(?) {side}g ON {side}g.column_id=k.{side} AND {side}g.contingency_id='' AND {side}g.t=k.t")
        absent, failed = f'{side}g.t IS NOT NULL', f"{side}p.state='not_converged'"
    state = (f"CASE WHEN k.{side} IS NULL OR {side}p.t IS NULL OR {absent} OR {failed} THEN 'open' "
             f"WHEN {side}.value IS NOT NULL THEN 'value' WHEN {side}.state IS NOT NULL OR k.{side}_proven=0 THEN 'open' "
             f"ELSE 'inside' END")
    return source, joins, state, given


def changes(db, result_id, reference_id, start=None, end=None, tolerance=CHANGE_TOLERANCE, off=()):
    """(n-1)' against n-1 for every branch beyond its limit in one of them, at the same contingency and study time.

    {element: {status, contingency, t, before, after, limit, counts}}: the most important status of the branch (CHANGES),
    the pair with the highest loading of that status, and how many pairs have each status. new: beyond the limit only in
    (n-1)'; worsened, improved: beyond it in both, higher or lower by more than `tolerance`; pre_existing: in both,
    unchanged; resolved: only in n-1. not_comparable: the other sweep has no result there (contingency not calculated or not
    converged, no value, or a value it did not record although its recording limit lies above the limit).
    `off` = [(element, start, end)] of the equipment the case switches off: not compared in [start, end), nor at the end as
    long as it carries no load in (n-1)' (PowerFactory can switch it on one step later).
    """
    sides = {'s': (location(db, result_id), result_id), 'r': (location(db, reference_id), reference_id)}
    columns, proven = {}, {}
    for side, (_found, identifier) in sides.items():
        recorded = db.execute("SELECT json_extract(metadata, '$.recording_limits.loading[0]') FROM assessment_results WHERE id=?",
                              (identifier,)).fetchone()
        proven[side] = recorded[0] if recorded else None
        for element, column, upper, beyond in db.execute(
                'SELECT c.element_id, c.column_id, n.upper, n.violations > 0 OR (n.upper IS NULL AND n.high > 100) '
                "FROM result_columns c LEFT JOIN n1_columns n ON n.result_id=c.result_id AND n.column_id=c.column_id "
                "WHERE c.result_id=? AND c.metric='loading'", (identifier,)):
            columns.setdefault(element, {})[side] = column, upper, bool(beyond)
    rows, limits = [], {}
    for element, found in columns.items():
        if not any(beyond for _column, _upper, beyond in found.values()):
            continue
        uppers = [upper for _column, upper, _beyond in found.values() if upper is not None]
        limit = limits[element] = uppers[0] if uppers else 100.0
        # Two limits for one branch: neither sweep says what the other one would call a violation.
        same = max(uppers, default=limit) - min(uppers, default=limit) <= _NUMERIC
        rows.append((element, *(found[side][0] if side in found else None for side in 'sr'), limit, int(same),
                     *(int(proven[side] is not None and proven[side] <= limit + _NUMERIC) for side in 'sr')))
    if not rows:
        return {}
    window, bounds = '', []
    for operator, bound in (('>=', start), ('<=', end)):
        if bound is not None:
            window += ' AND v.t' + operator + '?'
            bounds.append(bound)
    parts = {side: _side_sql((found and found[0], identifier), side) for side, (found, identifier) in sides.items()}
    # A key carries what is known of its branch, so that the branches are joined only once.
    keys = ' UNION '.join(
        f"SELECT c.*, v.contingency_id, v.t FROM {parts[side][0]} "
        f"AND v.value > c.upper_limit + {_NUMERIC} AND v.contingency_id<>''" + window for side in 'sr')
    listed_elements = {row[0] for row in rows}
    away = [window for window in _bounded(off) if window[0] in listed_elements]
    kept = (' WHERE NOT EXISTS (SELECT 1 FROM away o WHERE o.key=k.element_id AND k.t>=o.t0 '
            'AND (k.t<o.t1 OR (k.t=o.t1 AND COALESCE(s.value, 0)<=0)))') if away else ''
    sql = (
        f'k AS ({keys}), pairs AS (SELECT k.element_id, k.contingency_id, k.t, k.upper_limit, k.same, s.value AS after, '
        f"r.value AS before, {parts['s'][2]} AS s_state, {parts['r'][2]} AS r_state FROM k"
        f"{parts['s'][1]}{parts['r'][1]}{kept}), judged AS (SELECT element_id, contingency_id, t, before, after, CASE "
        "WHEN same=0 OR s_state='open' OR r_state='open' THEN 2 "
        f"WHEN s_state='value' AND after > upper_limit + {_NUMERIC} THEN CASE "
        f"WHEN r_state='inside' OR before <= upper_limit + {_NUMERIC} THEN 0 WHEN after - before > ? THEN 1 "
        'WHEN before - after > ? THEN 4 ELSE 3 END ELSE 5 END AS grade FROM pairs), '
        'ordered AS (SELECT *, COUNT(*) OVER (PARTITION BY element_id, grade) AS n, ROW_NUMBER() OVER (PARTITION BY element_id, grade '
        'ORDER BY CASE WHEN grade=5 OR after IS NULL THEN before ELSE after END DESC, t, contingency_id) AS place FROM judged) '
        'SELECT element_id, grade, contingency_id, t, before, after, n FROM ordered WHERE place=1 ORDER BY element_id, grade')
    params = [value for side in 'sr' for value in (*parts[side][3], *bounds)]
    params += [value for side in 'sr' for value in parts[side][3] * 3] + [tolerance + _NUMERIC] * 2
    names = ('element_id', 's', 'r', 'upper_limit', 'same', 's_proven', 'r_proven')
    if sides['s'][0] is None:
        listed = ', '.join(f"json_extract(value, '$[{place}]') AS {name}" for place, name in enumerate(names))
        judged = db.execute(f'WITH compared AS MATERIALIZED (SELECT {listed} FROM json_each(?)), ' + (AWAY_SQL + ', ' if away else '')
                            + sql, [json.dumps(rows), *([json.dumps(away)] if away else []), *params]).fetchall()
    else:
        import pyarrow as pa
        kinds = (pa.string(), pa.int32(), pa.int32(), pa.float64(), pa.int8(), pa.int8(), pa.int8())
        with values._instance().cursor() as cursor:
            cursor.register('compared', pa.table([pa.array([row[place] for row in rows], kind) for place, kind in enumerate(kinds)],
                                                 names=names))
            if away:
                cursor.register('away', _away(pa, away, pa.string()))
            judged = cursor.execute('WITH ' + sql, params).fetchall()
    result = {}
    for element, grade, contingency, t, before, after, count in judged:
        entry = result.setdefault(element, {'status': CHANGES[grade], 'contingency': contingency, 't': t, 'before': before,
                                            'after': after, 'limit': limits[element], 'counts': dict.fromkeys(CHANGES, 0)})
        entry['counts'][CHANGES[grade]] = count
    return result


# The columns of the reference sweep by element (rc). Chosen first, so that SQLite looks an element up in this small list:
# joined directly, it reads all columns of the sweep per element (a file without the index result_columns_element) or
# builds the whole view result_columns.
REFERENCE_COLUMNS_SQL = ('WITH rc AS MATERIALIZED (SELECT element_id,column_id FROM result_columns WHERE result_id=? AND metric=?) ')
# The columns of a sweep with their limits and the column of the same element in the reference sweep.
COMPARED_COLUMNS_SQL = (
    REFERENCE_COLUMNS_SQL +
    'SELECT c.column_id,rc.column_id,c.element_id,c.name,c.unit,n.lower,n.upper FROM result_columns c '
    'LEFT JOIN n1_columns n ON n.result_id=c.result_id AND n.column_id=c.column_id '
    'LEFT JOIN rc ON rc.element_id=c.element_id WHERE c.result_id=? AND c.metric=?')


def compared_cells(db, result_id, reference_id, metric, elements=None, end=None):
    """Batches of (contingency id, name, element id, name, unit, t, value, value in the reference sweep, lower, upper, state)."""
    found = location(db, result_id)
    reference = location(db, reference_id) if reference_id else None
    chosen = '' if elements is None else ' AND ' + values.sqlite_in('c.element_id')
    given = [] if elements is None else [json.dumps(sorted(elements))]
    if found is None:
        cursor = db.execute(
            REFERENCE_COLUMNS_SQL + 'SELECT v.contingency_id,ct.name,c.element_id,c.name,c.unit,v.t,v.value,r.value,n.lower,n.upper,v.state '
            'FROM result_values v JOIN result_columns c ON c.result_id=v.result_id AND c.column_id=v.column_id '
            'JOIN contingencies ct ON ct.result_id=v.result_id AND ct.id=v.contingency_id '
            'LEFT JOIN n1_columns n ON n.result_id=v.result_id AND n.column_id=v.column_id '
            'LEFT JOIN rc ON rc.element_id=c.element_id '
            'LEFT JOIN result_values r ON r.result_id=? AND r.column_id=rc.column_id '
            'AND r.contingency_id=v.contingency_id AND r.t=v.t WHERE v.result_id=? AND c.metric=?' + chosen
            + ('' if end is None else ' AND v.t<=?'),
            [reference_id, metric, reference_id, result_id, metric, *given, *([] if end is None else [end])])
        try:
            while batch := cursor.fetchmany(16384):
                yield batch
        finally:
            cursor.close()
        return
    import pyarrow as pa
    columns = db.execute(COMPARED_COLUMNS_SQL + chosen, [reference_id, metric, result_id, metric, *given]).fetchall()
    if not columns:
        return
    names = db.execute('SELECT id,name FROM contingencies WHERE result_id=?', (result_id,)).fetchall()
    with values._instance().cursor() as cursor:
        cursor.register('chosen', pa.table([pa.array([row[place] for row in columns], kind) for place, kind in enumerate(
            (pa.int32(), pa.int32(), pa.string(), pa.string(), pa.string(), pa.float64(), pa.float64()))],
            names=['column_id', 'other', 'element_id', 'name', 'unit', 'lower', 'upper']))
        cursor.register('names', pa.table([pa.array([row[place] for row in names], pa.string()) for place in (0, 1)],
                                          names=['id', 'name']))
        join = '' if reference is None else (
            ' LEFT JOIN read_parquet(?) r ON r.column_id=c.other AND r.contingency_id=v.contingency_id AND r.t=v.t')
        cursor.execute(
            'SELECT v.contingency_id,ct.name,c.element_id,c.name,c.unit,v.t,v.value,' + ('NULL' if reference is None else 'r.value')
            + ',c.lower,c.upper,v.state FROM read_parquet(?) v JOIN chosen c ON c.column_id=v.column_id '
            'JOIN names ct ON ct.id=v.contingency_id' + join + ('' if end is None else ' WHERE v.t<=?'),
            [str(found[0]), *([] if reference is None else [str(reference[0])]), *([] if end is None else [end])])
        while batch := cursor.fetchmany(16384):
            yield batch


def count_cells(db, result_id):
    """How many cells of a result hold a value or an explicit state of their own."""
    found = location(db, result_id)
    if found is None:
        return db.execute('SELECT COUNT(*) FROM result_values WHERE result_id=?', (result_id,)).fetchone()[0]
    return _fetch("SELECT COUNT(*) FROM read_parquet(?) WHERE column_id<>? AND contingency_id<>''", [str(found[0]), ROWS])[0][0]


_COURSE_SQL = (
    'SELECT n.t, n.low, n.low_column, n.low_contingency, n.high, n.high_column, n.high_contingency, n.violations, n.elements, '
    'n.contingencies, n.calculated, n.not_converged FROM n1_times n WHERE n.result_id=? AND n.metric=?')


def course(db, result_id, metric='loading', start=None, end=None, columns=None):
    """One dict per study time in [start, end], both inclusive: the extremes with their element and contingency, how many
    cells, elements and contingencies are beyond a limit, how many contingencies were calculated and did not converge.

    `columns` = the column ids to evaluate (None = all, from the stored n1_times; otherwise counted from the cells). A study
    time without a recorded cell has low = high = None: every value lies inside the recording limits, or there is none.
    None for a result imported before the course was kept."""
    found = location(db, result_id)
    if found is None:
        return None
    window, params = '', []
    for operator, bound in (('>=', start), ('<=', end)):
        if bound is not None:
            window += ' AND n.t' + operator + '?'
            params.append(bound)
    rows = [dict(row) for row in db.execute(_COURSE_SQL + window + ' ORDER BY n.t', (result_id, metric, *params))]
    if columns is not None:
        counted = _filtered_course(db, result_id, found[0], metric, columns, window, params)
        empty = dict.fromkeys(('low', 'low_column', 'low_contingency', 'high', 'high_column', 'high_contingency')) | dict.fromkeys(
            ('violations', 'elements', 'contingencies'), 0)
        rows = [row | counted.get(row['t'], empty) for row in rows]
    elements = {row[0]: row[1] for row in db.execute(
        'SELECT column_id,name FROM result_columns WHERE result_id=? AND metric=?', (result_id, metric))}
    names = dict(db.execute('SELECT id,name FROM contingencies WHERE result_id=?', (result_id,)).fetchall())
    for row in rows:
        for side in ('low', 'high'):
            row[side + '_element'] = elements.get(row.pop(side + '_column'))
            row[side + '_contingency'] = names.get(row[side + '_contingency'], row[side + '_contingency'])
    return rows


def _filtered_course(db, result_id, path, metric, columns, window, params):
    """{t: the columns of n1_times that depend on the elements} over the chosen columns, ties decided as the import does."""
    import pyarrow as pa
    chosen = set(columns)
    limits = [row for row in db.execute(
        'SELECT column_id,lower,upper FROM n1_columns WHERE result_id=? AND metric=?', (result_id, metric)).fetchall() if row[0] in chosen]
    if not limits:
        return {}
    beyond = '(n.value>k.upper OR n.value<k.lower)'
    with values._instance().cursor() as cursor:
        cursor.register('limits', pa.table({'column_id': pa.array([row[0] for row in limits], pa.int32()), **{
            name: pa.array([row[place] for row in limits], pa.float64()) for place, name in ((1, 'lower'), (2, 'upper'))}}))
        rows = cursor.execute(
            'SELECT n.t, MIN(n.value), MIN_BY(n.column_id,(n.value,n.column_id,n.contingency_id)), '
            'MIN_BY(n.contingency_id,(n.value,n.column_id,n.contingency_id)), MAX(n.value), '
            'MIN_BY(n.column_id,(-n.value,n.column_id,n.contingency_id)), MIN_BY(n.contingency_id,(-n.value,n.column_id,n.contingency_id)), '
            f'COUNT(*) FILTER ({beyond}), COUNT(DISTINCT n.column_id) FILTER ({beyond}), COUNT(DISTINCT n.contingency_id) FILTER ({beyond}) '
            "FROM read_parquet(?) n JOIN limits k USING(column_id) WHERE n.state='value'" + window + ' GROUP BY n.t',
            [str(path), *params]).fetchall()
    names = ('low', 'low_column', 'low_contingency', 'high', 'high_column', 'high_contingency', 'violations', 'elements', 'contingencies')
    return {row[0]: dict(zip(names, row[1:])) for row in rows}


def not_converged(db, result_id, start=None, end=None):
    """(total, [{contingency, id, times, first, last}]): the contingencies without a load flow solution at a study time in
    [start, end], both inclusive; the most frequent first."""
    found = location(db, result_id)
    if found is None:
        return 0, []
    window, params = '', []
    for operator, bound in (('>=', start), ('<=', end)):
        if bound is not None:
            window += ' AND t' + operator + '?'
            params.append(bound)
    rows = _fetch("SELECT contingency_id, COUNT(*), MIN(t), MAX(t) FROM read_parquet(?) WHERE column_id=? AND "
                  "state='not_converged'" + window + " GROUP BY contingency_id ORDER BY 2 DESC, 1", [str(found[0]), ROWS, *params])
    names = dict(db.execute('SELECT id,name FROM contingencies WHERE result_id=?', (result_id,)).fetchall())
    return len(rows), [{'contingency': names.get(name, name), 'id': name, 'times': count, 'first': first, 'last': last}
                       for name, count, first, last in rows]


# What can be wrong with the cells of a file: (name, condition). `c` = the column, `k` = the contingency; both NULL when unknown.
_FAULTS = (
    ('value', "v.value IS NOT NULL AND (NOT isfinite(v.value) OR (c.metric IN ('loading','voltage') AND v.value<0))"),
    ('t', 'v.t < -62135596800 OR v.t > 253402300799'),
    ('state', "v.state NOT IN ('value','not_converged','missing_column','read_error','invalid') OR "
              "(v.column_id<>-1 AND (v.state='value') <> (v.value IS NOT NULL)) OR (v.column_id=-1 AND v.value IS NOT NULL)"),
    ('column_id', 'v.column_id<>-1 AND c.column_id IS NULL'),
    ('contingency_id', "v.contingency_id<>'' AND k.id IS NULL"),
)


def faults(db, result_id):
    """{'value' | 't' | 'state' | 'column_id' | 'contingency_id' | 'duplicate': (rows, examples)} of a file, and under 'gaps'
    how many cells have no value because of an error or a contingency that did not converge."""
    import pyarrow as pa
    file = str(location(db, result_id)[0])
    columns = db.execute('SELECT column_id,metric FROM result_columns WHERE result_id=?', (result_id,)).fetchall()
    known = [row[0] for row in db.execute('SELECT id FROM contingencies WHERE result_id=?', (result_id,))]
    with values._instance().cursor() as cursor:
        cursor.register('c', pa.table({'column_id': pa.array([row[0] for row in columns], pa.int32()),
                                       'metric': pa.array([row[1] for row in columns], pa.string())}))
        cursor.register('k', pa.table({'id': pa.array(known, pa.string())}))
        source = ' FROM read_parquet(?) v LEFT JOIN c USING(column_id) LEFT JOIN k ON k.id=v.contingency_id'
        *counts, gaps = cursor.execute('SELECT ' + ','.join(f'COUNT(*) FILTER ({condition})' for _name, condition in _FAULTS)
                                       + ",COUNT(*) FILTER (v.state<>'value')" + source, [file]).fetchone()
        found = {name: (count, [dict(zip(('t', 'column_id', 'contingency_id', 'value', 'state'), row)) for row in cursor.execute(
            'SELECT v.t,v.column_id,v.contingency_id,v.value,v.state' + source + f' WHERE {condition} LIMIT 5', [file]).fetchall()]
            if count else []) for (name, condition), count in zip(_FAULTS, counts)}
        double = cursor.execute('SELECT column_id,contingency_id,t FROM read_parquet(?) GROUP BY ALL HAVING COUNT(*)>1', [file]).fetchall()
        found['duplicate'] = len(double), double[:5]
        found['gaps'] = gaps, []
    return found
