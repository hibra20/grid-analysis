"""Explicit hourly Redispatch deliveries. Never inferred from power-flow differences.

Each import is an immutable, complete delivery revision; the latest revision is displayed. Missing rows mean
unknown, including missing hours, never zero. MWh and EUR/MWh are supplied with their signs; Decimal multiplication
and summation preserve them. This contract accepts already integrated UTC hours only, so no energy is invented.
"""

import csv
import io
import sqlite3
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext

from app.simulation.imports import serialized

PLANT_CLASSES = ("ElmSym", "ElmGenstat", "ElmPvsys")
FIELDS = ("scenario_id", "element_id", "start_utc", "end_utc", "energy_mwh", "price_eur_per_mwh")
TABLES = """
CREATE TABLE IF NOT EXISTS redispatch_imports (
    id TEXT PRIMARY KEY, analysis_id TEXT NOT NULL REFERENCES assessments(id),
    source TEXT NOT NULL, quantity_kind TEXT NOT NULL CHECK(quantity_kind IN ('requested','planned','delivered')),
    created_at TEXT NOT NULL, contract_version INTEGER NOT NULL CHECK(contract_version=1), rows INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS redispatch_imports_analysis ON redispatch_imports(analysis_id,created_at);
CREATE TABLE IF NOT EXISTS redispatch_hours (
    import_id TEXT NOT NULL REFERENCES redispatch_imports(id), scenario_id TEXT NOT NULL REFERENCES scenarios(id),
    element_id TEXT NOT NULL, start_t INTEGER NOT NULL, end_t INTEGER NOT NULL,
    energy_mwh TEXT NOT NULL, price_eur_per_mwh TEXT NOT NULL, cost_eur TEXT NOT NULL,
    CHECK(end_t=start_t+3600 AND start_t%3600=0), PRIMARY KEY(import_id,scenario_id,element_id,start_t)
);
"""


REFERENCE_TABLE = """
CREATE TABLE IF NOT EXISTS redispatch_reference_hours (
    import_id TEXT NOT NULL REFERENCES redispatch_imports(id), run_id TEXT NOT NULL REFERENCES analysis_runs(id),
    element_id TEXT NOT NULL, start_t INTEGER NOT NULL, end_t INTEGER NOT NULL,
    energy_mwh TEXT NOT NULL, price_eur_per_mwh TEXT NOT NULL, cost_eur TEXT NOT NULL,
    CHECK(end_t=start_t+3600 AND start_t%3600=0), PRIMARY KEY(import_id,run_id,element_id,start_t)
) WITHOUT ROWID;
"""


def reference_runs(db, analysis):
    return dict(db.execute("SELECT sr.scenario_id,sr.run_id FROM scenario_runs sr "
                           "JOIN scenarios s ON s.id=sr.scenario_id WHERE s.analysis_id=? AND sr.kind='REF'",
                           (analysis,)))


def _time(text):
    try:
        value = datetime.fromisoformat(text.replace('Z', '+00:00'))
        if value.tzinfo is None or value.utcoffset().total_seconds() != 0 or value.microsecond:
            raise ValueError()
        return int(value.timestamp())
    except (ValueError, AttributeError, OverflowError):
        raise ValueError('Times must have an explicit UTC offset, e.g. 2025-04-12T05:00:00Z.') from None


def _decimal(text):
    try:
        value = Decimal(text)
        if not value.is_finite() or value.copy_abs() > Decimal('1e12') or value.as_tuple().exponent < -9:
            raise ValueError()
        return value
    except (InvalidOperation, ValueError):
        raise ValueError('Energy and price must be finite decimal numbers (decimal point, at most 9 decimal places).') from None


def product(energy, price):
    with localcontext() as context:
        context.prec = 64  # two bounded 21-digit inputs plus their scale; no default-context rounding
        return energy * price


def import_csv(store, analysis, source, quantity_kind, content):
    return import_rows(store, analysis, source, quantity_kind, io.StringIO(content.lstrip('\ufeff')), max_rows=50_000)


def import_rows(store, analysis, source, quantity_kind, stream, max_rows=None):
    from app.simulation import across
    analysis = across.resolve_analysis(store.db, analysis)
    if analysis == across.UNASSIGNED or not store.db.execute('SELECT 1 FROM assessments WHERE id=?', (analysis,)).fetchone():
        raise ValueError('Select a named calculation for Redispatch.')
    if quantity_kind not in ('requested', 'planned', 'delivered'):
        raise ValueError('Choose requested, planned or delivered quantities.')
    scenarios = {r['id'] for r in across._scenario_rows(store.db, analysis)}
    references = {run for scenario, run in reference_runs(store.db, analysis).items() if scenario in scenarios}
    ref_keys = {"REF:" + run: run for run in references}
    if len(references) == 1:
        ref_keys["REF"] = next(iter(references))
    plants = {r[0] for r in store.db.execute(
        "SELECT element_id FROM elements WHERE assessment_id=? AND class_name IN ('ElmSym','ElmGenstat','ElmPvsys')", (analysis,))}
    reader = csv.DictReader(stream)
    if reader.fieldnames != list(FIELDS):
        raise ValueError('CSV columns must be: ' + ','.join(FIELDS))
    identifier = uuid.uuid4().hex
    with serialized(store.path), store.db:
        store.ensure_current_layout()
        store.db.execute('INSERT INTO redispatch_imports VALUES(?,?,?,?,?,?,?)', (
            identifier, analysis, source, quantity_kind, datetime.now(timezone.utc).isoformat(), 1, 0))
        count = 0
        for number, row in enumerate(reader, 2):
            try:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError('Unexpected number of columns.')
                owner = row['scenario_id']
                if owner == 'REF' and len(references) != 1:
                    raise ValueError('Use the specific REF:<run_id> from the mapping for this analysis.')
                ref = ref_keys.get(owner)
                if (owner not in scenarios and ref is None) or row['element_id'] not in plants:
                    raise ValueError('Unknown scenario or generator ID in this calculation. Use the mapping CSV.')
                start, end = _time(row['start_utc']), _time(row['end_utc'])
                if start % 3600 or end != start + 3600:
                    raise ValueError('Each row must cover exactly one complete UTC hour [start, end).')
                energy, price = _decimal(row['energy_mwh']), _decimal(row['price_eur_per_mwh'])
                table = 'redispatch_reference_hours' if ref else 'redispatch_hours'
                store.db.execute('INSERT INTO ' + table + ' VALUES(?,?,?,?,?,?,?,?)',
                                 (identifier, ref or owner, row['element_id'], start, end,
                                  str(energy), str(price), str(product(energy, price))))
                count += 1
                if max_rows is not None and count > max_rows:
                    raise ValueError('At most 50,000 hourly rows per JSON delivery. Use the CSV upload for larger files.')
            except sqlite3.IntegrityError as exc:
                if exc.sqlite_errorcode not in (sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY, sqlite3.SQLITE_CONSTRAINT_UNIQUE):
                    raise
                raise ValueError(f'CSV row {number}: Duplicate scenario/generator/hour.') from None
            except ValueError as exc:
                raise ValueError(f'CSV row {number}: {exc}') from None
        if not count:
            raise ValueError('The CSV has no hourly rows.')
        store.db.execute('UPDATE redispatch_imports SET rows=? WHERE id=?', (count, identifier))
    return {'id': identifier, 'analysis_id': analysis, 'rows': count}


def latest(db, analysis):
    row = db.execute('SELECT * FROM redispatch_imports WHERE analysis_id=? ORDER BY created_at DESC,rowid DESC LIMIT 1', (analysis,)).fetchone()
    return dict(row) if row else None


def amounts(rows):
    rows = list(rows)
    with localcontext() as context:
        context.prec = 64
        return {'energy_mwh': float(sum((Decimal(r['energy_mwh']) for r in rows), Decimal(0))),
                'cost_eur': float(sum((Decimal(r['cost_eur']) for r in rows), Decimal(0))), 'hours': len(rows)} if rows else None


def for_hour(db, delivery, t):
    if delivery is None:
        return {}
    hour = t - t % 3600
    return {(r['scenario_id'], r['element_id']): dict(r) for r in db.execute(
        'SELECT * FROM redispatch_hours WHERE import_id=? AND start_t=?', (delivery['id'], hour))}


class Energy:
    """Supplied energy by direction, exact: increase sum(max(E, 0)), decrease sum(max(-E, 0)) as an amount, net sum(E) and
    the sum of the amounts sum(|E|), in MWh. An increase and an equal decrease are never read as a net need."""

    def __init__(self):
        self.up = self.down = Decimal(0)

    def add(self, energy):
        value = Decimal(energy)
        if value > 0:
            self.up += value
        else:
            self.down -= value

    def as_dict(self):
        return {'up_mwh': str(self.up), 'down_mwh': str(self.down), 'net_mwh': str(self.up - self.down),
                'absolute_mwh': str(self.up + self.down)}


def comparison(db, scenarios, refs, delivery, allowed=None, start=None, end=None):
    """One pass over supplied costs. Only identical UTC hour and generator keys contribute to a delta.

    ``allowed`` (a set of element ids, or None for the whole network) restricts scenario and REF costs alike to the
    generators inside the chosen grid/voltage-level scope; amounts stay exact Decimals. ``start``/``end`` (UTC epoch
    seconds) restrict scenario and REF alike to the delivered hours lying completely inside [start, end]; an hour cut by
    the range is left out, never split."""
    span, bounds = "", ()
    if start is not None:
        span += " AND {t}start_t>=?"
        bounds += (start,)
    if end is not None:
        span += " AND {t}end_t<=?"
        bounds += (end,)
    rows = []
    with localcontext() as context:
        context.prec = 64
        totals, counts, ref_energy = {}, {}, {}
        for run, cost, plant, energy in db.execute(
                "SELECT run_id,cost_eur,element_id,energy_mwh FROM redispatch_reference_hours WHERE import_id=?"
                + span.format(t=""), (delivery['id'], *bounds)):
            if allowed is not None and plant not in allowed:
                continue
            totals[run] = totals.get(run, Decimal(0)) + Decimal(cost)
            counts[run] = counts.get(run, 0) + 1
            ref_energy.setdefault(run, Energy()).add(energy)
        for scenario in scenarios:
            sid = scenario['id']
            run = refs.get(sid)
            total = Decimal(0)
            energy = Energy()
            matched_scenario = matched_ref = Decimal(0)
            n = matched = 0
            if run in totals:
                samples = db.execute(
                    "SELECT s.cost_eur,r.cost_eur,s.element_id,s.energy_mwh FROM redispatch_hours s LEFT JOIN redispatch_reference_hours r "
                    "ON r.import_id=s.import_id AND r.run_id=? AND r.element_id=s.element_id AND r.start_t=s.start_t "
                    "WHERE s.import_id=? AND s.scenario_id=?" + span.format(t="s."), (run, delivery['id'], sid, *bounds))
            else:
                samples = db.execute("SELECT cost_eur,NULL,element_id,energy_mwh FROM redispatch_hours WHERE import_id=? AND scenario_id=?"
                                     + span.format(t=""), (delivery['id'], sid, *bounds))
            for cost, baseline, plant, supplied in samples:
                if allowed is not None and plant not in allowed:
                    continue
                energy.add(supplied)
                amount = Decimal(cost)
                total += amount
                n += 1
                if baseline is not None:
                    matched_scenario += amount
                    matched_ref += Decimal(baseline)
                    matched += 1
            rows.append({'id': sid, 'name': scenario['name'], 'scenario_eur': str(total) if n else None,
                         'scenario_rows': n, 'ref_eur': str(totals[run]) if run in totals else None,
                         'ref_rows': counts.get(run, 0), 'matched_scenario_eur': str(matched_scenario) if matched else None,
                         'matched_ref_eur': str(matched_ref) if matched else None,
                         'delta_eur': str(matched_scenario - matched_ref) if matched else None, 'matched_rows': matched,
                         'scenario_energy': energy.as_dict() if n else None,
                         'ref_energy': ref_energy[run].as_dict() if run in ref_energy else None})
    return rows


# Time buckets of the cost profile: UTC calendar month or day of the start of a delivered hour.
PROFILE_BUCKETS = {'month': '%Y-%m', 'day': '%Y-%m-%d'}


def profile(db, scenarios, refs, delivery, allowed=None, start=None, end=None, resolution='month'):
    """Known net cost and energy by direction per UTC month or day, for REF (once per REF run) and every scenario, with
    the exact running total of the cost. A bucket without a delivered hour stays None (unknown), never 0; amounts are
    exact decimal strings. Scope and time range as in :func:`comparison` (whole delivered hours only)."""
    if resolution not in PROFILE_BUCKETS:
        raise ValueError('resolution must be month or day')
    span, bounds = "", ()
    if start is not None:
        span += " AND start_t>=?"
        bounds += (start,)
    if end is not None:
        span += " AND end_t<=?"
        bounds += (end,)
    bucket = "strftime('{}', start_t, 'unixepoch')".format(PROFILE_BUCKETS[resolution])
    with localcontext() as context:
        context.prec = 64

        def collect(sql, params):
            found = {}
            for key, plant, cost, energy in db.execute(sql, params):
                if allowed is not None and plant not in allowed:
                    continue
                entry = found.setdefault(key, [Decimal(0), Energy(), 0])
                entry[0] += Decimal(cost)
                entry[1].add(energy)
                entry[2] += 1
            return found
        series, buckets = [], set()
        used_refs = []
        for scenario in scenarios:
            run = refs.get(scenario['id'])
            if run is not None and run not in used_refs:
                used_refs.append(run)
        for number, run in enumerate(used_refs, 1):
            found = collect("SELECT " + bucket + ",element_id,cost_eur,energy_mwh FROM redispatch_reference_hours"
                            " WHERE import_id=? AND run_id=?" + span, (delivery['id'], run, *bounds))
            buckets.update(found)
            series.append(('REF' if len(used_refs) == 1 else 'REF {}'.format(number), 'REF', found))
        for scenario in scenarios:
            found = collect("SELECT " + bucket + ",element_id,cost_eur,energy_mwh FROM redispatch_hours"
                            " WHERE import_id=? AND scenario_id=?" + span, (delivery['id'], scenario['id'], *bounds))
            buckets.update(found)
            series.append((scenario['name'], scenario['id'], found))
        ordered = sorted(buckets)
        result = []
        for name, ident, found in series:
            running, cumulative, seen = Decimal(0), [], False
            for key in ordered:
                if key in found:
                    running += found[key][0]
                    seen = True
                # Before the first delivered hour of a series its total is unknown, not 0.
                cumulative.append(str(running) if seen else None)
            result.append({'id': ident, 'name': name,
                           'cost_eur': [str(found[key][0]) if key in found else None for key in ordered],
                           'energy': [found[key][1].as_dict() if key in found else None for key in ordered],
                           'hours': [found[key][2] if key in found else 0 for key in ordered],
                           'cumulative_eur': cumulative})
    return {'resolution': resolution, 'buckets': ordered, 'series': result}
