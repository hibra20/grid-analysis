"""Validate the existing SQLite/Parquet contract without repairing or rewriting input data."""

from contextlib import closing
from datetime import datetime
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import sqlite3

from pydantic import ValidationError

from app.analysis import checked, metadata
from app.analysis.models import Element, Metric, Run, RunBundle
from app.core.cache import TTLCache
from app.core.errors import StorageUnavailableError
from app.core.validation import describe, issue, report, require_valid, schema_errors, reject_nonfinite_json
from app.simulation.names import EARLIER, current_names

# Both keys hold every input of the check (database, WAL and Parquet file identities, stored checksum), so an entry
# can never describe other data than its key; it is kept until evicted by newer entries instead of expiring. Expiry
# used to re-run the whole check every 5 minutes (seconds on 30,000 assets) and the raw scan every hour (minutes).
_reports = TTLCache(max_entries=16, ttl_seconds=float('inf'))
_raw = TTLCache(max_entries=128, ttl_seconds=float('inf'))
BASE_TABLES = {"schema_migrations", "analysis_runs", "analysis_elements", "analysis_metrics", "analysis_series",
               "analysis_values", "study_catalog", "calculation_jobs", "scenarios", "scenario_runs", "element_limits"}


@lru_cache(maxsize=1)
def expected_tables():
    # The same DDL and migrations used by the running application, not a second schema definition.
    from app.simulation.store import ScenarioStore
    store = ScenarioStore(":memory:")
    try:
        return {name: [tuple(row) for row in store.db.execute(f'PRAGMA table_info("{name}")')]
                for (name,) in store.db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")} | {
                    name: metadata.columns(name) for name in metadata.LOGICAL}
    finally:
        store.close()


def structure(db, source, *, upgrade=False):
    from app.analysis.schema import SCHEMA_VERSION
    from app.simulation.store import ADDED_COLUMNS, LAYOUT_VERSION
    result = report(source)
    actual = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') UNION SELECT name FROM sqlite_temp_master WHERE type IN ('table','view')")}
    layout = db.execute("PRAGMA user_version").fetchone()[0]
    older = upgrade and layout < LAYOUT_VERSION
    added = {(table, name) for table, name, _ in ADDED_COLUMNS}
    begun_before = metadata.begun_before(db)
    for table, fields in expected_tables().items():
        if begun_before and table in metadata.STORED:
            continue
        if table not in actual:
            if older and (table not in BASE_TABLES or EARLIER.get(table, table).startswith('pf_')):
                continue  # existing supported layouts are extended by ScenarioStore after this check
            issue(result, table, {row[1]: row[2] for row in fields}, {"type": "missing_table"},
                  "Die vollständige Ergebnisdatenbank bzw. das vollständige Archiv verwenden; fehlende Tabellen erneut exportieren.", code="missing_table")
            continue
        columns = {row[1]: row[2].upper() for row in db.execute(f'PRAGMA table_info("{table}")')}
        adapted = db.execute("SELECT 1 FROM sqlite_temp_master WHERE type='view' AND name=?", (table,)).fetchone()
        for _, name, declared, *_ in fields:
            if adapted and (table, name) in added and columns.get(name) == '':
                continue  # SQLite reports no declared type for a derived compatibility expression.
            if older and (table, name) in added and name not in columns:
                continue
            if name not in columns or columns[name] != declared.upper():
                issue(result, f"{table}.{name}", declared, columns.get(name, "missing"),
                      "Pflichtspalte mit dem Datentyp des Backend-Schemas ergänzen und die Daten erneut exportieren.",
                      code="missing_field" if name not in columns else "invalid_type")
    if "schema_migrations" in actual and "version" in {r[1] for r in db.execute('PRAGMA table_info(schema_migrations)')}:
        version = db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        if version != SCHEMA_VERSION:
            issue(result, "schema_migrations.version", SCHEMA_VERSION, version,
                  "Mit einer passenden Anwendungsversion öffnen oder aus der Quelle neu importieren.", code="schema_version")
    if layout > LAYOUT_VERSION:
        issue(result, "PRAGMA user_version", f"Layout <= {LAYOUT_VERSION}", layout,
              "Eine Anwendungsversion verwenden, die dieses Datenbanklayout unterstützt.", code="schema_version")
    return result


def _stat(path):
    try:
        st = Path(path).stat()
        return st.st_ino, st.st_size, st.st_mtime_ns
    except FileNotFoundError:
        return None
    except PermissionError as exc:
        raise StorageUnavailableError('Kein Zugriff auf die Ergebnisdatei. Dateiberechtigungen und Speicherort prüfen.') from exc


def inspect_database(source, analysis=None, *, all_analyses=False, upgrade=False):
    path = Path(source).expanduser().resolve()
    from app.simulation.values import folder
    key = (str(path), _stat(path), _stat(str(path) + '-wal'), analysis, all_analyses, upgrade,
           tuple((f.name, _stat(f)) for f in sorted(folder(path).glob('*.parquet'))))

    def inspect():
        result = report(path, analysis)
        if not path.is_file():
            issue(result, "database", "Absoluter Pfad einer vorhandenen SQLite-Ergebnisdatenbank", "missing",
                  "Den Dateipfad korrigieren oder zuerst Ergebnisse importieren.", code="missing_file")
            return result
        try:
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
                db.row_factory = sqlite3.Row
                db.execute('PRAGMA busy_timeout=5000')
                current_names(db)
                from app.simulation.store import LAYOUT_VERSION
                if not upgrade and db.execute('PRAGMA user_version').fetchone()[0] < LAYOUT_VERSION:
                    # Check the actual structure before installing connection-local read adapters.
                    actual = structure(db, path, upgrade=True)
                    if actual['errors']:
                        actual['analysis'] = analysis
                        return actual
                    from app.simulation.legacy import adapt
                    adapt(db)
                result = structure(db, path, upgrade=upgrade)
                result['analysis'] = analysis
                if result['errors']:
                    return result
                if upgrade:
                    return result
                if analysis is None and not all_analyses:
                    from app.simulation.across import default_analysis
                    default = default_analysis(db)
                    if default is not None:
                        # The page asks without a name first and for this analysis by name right after: one check for both.
                        return inspect_database(path, default)
                _inspect_contents(db, path, analysis, result, all_analyses)
        except sqlite3.DatabaseError as exc:
            # Lock/access errors are operational failures, not claims that stored data are invalid.
            if 'locked' in str(exc).lower() or 'busy' in str(exc).lower():
                raise
            issue(result, "database", "Lesbare SQLite-Ergebnisdatenbank", str(exc),
                  "Eine intakte Kopie der Ergebnisdatenbank verwenden.", code="invalid_database")
        return result

    return _reports.get_or_compute(key, inspect)


def _json(result, field, value, expected, scenario=None, model=None):
    try:
        parsed = json.loads(value, parse_constant=reject_nonfinite_json)
        if not isinstance(parsed, expected):
            raise ValueError(f"JSON {expected.__name__} erwartet")
        return parsed
    except (ValueError, TypeError) as exc:
        issue(result, field, f"Gültiges JSON ({expected.__name__})", {"value": str(value)[:500], "reason": str(exc)},
              "Metadaten in der angegebenen JSON-Struktur erneut exportieren.", scenario=scenario, model=model)
        return None


def _inspect_contents(db, path, analysis, result, all_analyses):
    from app.simulation import across
    chosen = across.resolve_analysis(db, analysis) if not all_analyses else None
    if chosen is None and not all_analyses:
        newest = db.execute('SELECT id FROM assessments ORDER BY created_at DESC,rowid DESC LIMIT 1').fetchone()
        chosen = newest[0] if newest else None
    result['analysis'] = chosen
    assessments = db.execute('SELECT * FROM assessments' + ('' if all_analyses else ' WHERE id=?'),
                             () if all_analyses else (chosen,)).fetchall()
    if analysis and analysis != across.UNASSIGNED and not assessments:
        issue(result, 'analysis', 'Kennung einer vorhandenen Analyse', analysis,
              'Eine vorhandene Analyse auswählen oder die fehlende Analyse importieren.', code='missing_analysis')
        return
    for a in assessments:
        name = a['id']
        for field in ('native_run_id', 'project', 'study_case', 'source_system'):
            if not isinstance(a[field], str) or not a[field].strip():
                issue(result, f'assessments[{name}].{field}', 'Nichtleere Text-Metadaten', describe(a[field]),
                      'Pflichtmetadaten der Analyse ergänzen und erneut importieren.', code='missing_field', model=a['project'])
        for field, kind in (('settings', dict), ('configuration', dict), ('calculation_types', list)):
            parsed = _json(result, f'assessments[{name}].{field}', a[field], kind, model=a['project'])
            if field == 'calculation_types' and parsed is not None and any(not isinstance(item, str) for item in parsed):
                issue(result, f'assessments[{name}].{field}', 'Liste von Berechnungsarten als Text', describe(parsed),
                      'Berechnungsarten gemäß dem vorhandenen Importvertrag exportieren.', code='invalid_type', model=a['project'])
            if field == 'configuration' and parsed is not None and 'analysis_name' in parsed and not isinstance(parsed['analysis_name'], str):
                issue(result, f'assessments[{name}].configuration.analysis_name', 'Analysename als Text', describe(parsed['analysis_name']),
                      'Den Analysenamen als Text übergeben.', code='invalid_type', model=a['project'])
        if a['status'] != 'complete':
            issue(result, f'assessments[{name}].status', 'complete', a['status'],
                  'Import/Berechnung abschließen oder gespeicherte native Ergebnisse erneut importieren. Nur vorhandene Ergebnisse sind auswertbar.',
                  severity='warning', code='incomplete_analysis', model=a['project'])
        for case in db.execute("SELECT name,status,reason FROM cases WHERE assessment_id=? AND status IN ('IMPORT FAILED','FAILED')", (name,)):
            try:
                native_report = json.loads(case['reason'])
            except (ValueError, TypeError):
                native_report = None
            if isinstance(native_report, dict) and isinstance(native_report.get('issues'), list):
                for item in native_report['issues']:
                    if (not isinstance(item, dict) or not {'field', 'expected', 'actual', 'solution', 'code', 'severity'} <= item.keys()
                            or item['severity'] not in ('error', 'warning') or not isinstance(item['field'], str)):
                        issue(result, f'cases[{case["name"]}].reason', 'Vollständiger Validierungsbefund', describe(item),
                              'Den fehlgeschlagenen Import erneut ausführen.', code='invalid_diagnostic', scenario=case['name'], model=a['project'])
                        continue
                    issue(result, item['field'], item['expected'], item['actual'], item['solution'], code=item['code'],
                          severity=item['severity'], scenario=item.get('scenario') or case['name'], model=item.get('model') or a['project'])
            else:
                issue(result, f'cases[{case["name"]}].status', 'Vollständig importierte Ergebnisse', case['reason'] or case['status'],
                      'Fehlerursache der Berechnung bzw. des Imports beheben und erneut importieren.',
                      severity='warning', code='failed_case', scenario=case['name'], model=a['project'])
        try:
            stamp = datetime.fromisoformat(a['created_at'].replace('Z', '+00:00'))
            if stamp.utcoffset() is None:
                raise ValueError('Zeitzone fehlt')
        except (ValueError, TypeError, AttributeError):
            issue(result, f'assessments[{name}].created_at', 'ISO-8601-Zeitstempel mit Zeitzone', describe(a['created_at']),
                  'Erstellungszeitpunkt mit Zeitzone ergänzen.', model=a['project'])
        start, end = a['period_start'], a['period_end']
        if start is not None and end is not None and (not isinstance(start, int) or not isinstance(end, int) or end < start):
            issue(result, f'assessments[{name}].period', 'UTC-Epoch-Sekunden; Ende >= Beginn', [start, end],
                  'Simulationszeitraum als UTC-Epoch-Sekunden korrigieren.', model=a['project'])
    scenarios = db.execute('SELECT * FROM scenarios' + ('' if all_analyses else ' WHERE analysis_id IS ?'),
                           () if all_analyses else (None if chosen == across.UNASSIGNED else chosen,)).fetchall()
    run_ids = set()
    for s in scenarios:
        context = dict(scenario=s['name'], model=s['project'])
        outages = _json(result, f'scenarios[{s["id"]}].outages', s['outages'], list, **context)
        if outages is not None and any(not isinstance(item, str) for item in outages):
            issue(result, f'scenarios[{s["id"]}].outages', 'JSON-Liste von Ausfallkennungen (Text)', describe(outages),
                  'Ausfälle als Liste gültiger Kennungen exportieren.', code='invalid_type', **context)
        provenance = db.execute('SELECT payload FROM scenario_provenance WHERE scenario_id=?', (s['id'],)).fetchone()
        if provenance:
            catalog = _json(result, f'scenario_provenance[{s["id"]}]', provenance[0], dict, **context)
        else:
            fallback = db.execute('SELECT payload FROM study_catalog WHERE id=1').fetchone()
            catalog = _json(result, 'study_catalog.payload', fallback[0], dict, **context) if fallback else None
        if catalog:
            _catalog(result, catalog, s['id'], outages, context)
        linked = db.execute('SELECT run_id FROM scenario_runs WHERE scenario_id=?', (s['id'],)).fetchall()
        if not linked:
            issue(result, f'scenario_runs[{s["id"]}]', 'Referenz auf gespeicherte QDS- oder native n-1-Ergebnisse', 'missing',
                  'Das Szenario mit Ergebnissen erneut importieren.', severity='warning', code='missing_results', **context)
        for (run_id,) in linked:
            run_ids.add(run_id)
    if all_analyses or chosen in (None, across.UNASSIGNED):
        run_ids.update(r[0] for r in db.execute('SELECT id FROM analysis_runs WHERE NOT EXISTS '
                                               '(SELECT 1 FROM scenario_runs sr WHERE sr.run_id=analysis_runs.id)'))
    for run_id in sorted(run_ids):
        owners = [s['name'] for s in scenarios if db.execute('SELECT 1 FROM scenario_runs WHERE scenario_id=? AND run_id=?',
                                                            (s['id'], run_id)).fetchone()]
        _inspect_run(db, path, run_id, result, ', '.join(owners) or run_id)
    # Native n-1-only analyses have no analysis_runs. Validate their own recorded contract as well.
    for a in assessments:
        if not db.execute('SELECT 1 FROM assessment_results WHERE assessment_id=? LIMIT 1', (a['id'],)).fetchone():
            issue(result, f'assessment_results[{a["id"]}]', 'Gespeicherte Simulationsergebnisse', 'missing',
                  'Berechnung und Import abschließen; für diese Analyse sind noch keine Ergebnisse verfügbar.',
                  severity='warning', code='missing_results', model=a['project'])
        for r in db.execute('SELECT * FROM assessment_results WHERE assessment_id=?', (a['id'],)):
            _json(result, f'assessment_results[{r["id"]}].metadata', r['metadata'], dict, r['case_id'], a['project'])
            if r['status'] != 'completed':
                issue(result, f'assessment_results[{r["id"]}].status', 'completed', {'status': r['status'], 'reason': r['reason']},
                      'Fehlende oder nicht berechnete Ergebnisse im Fallmanager prüfen und erneut importieren.',
                      severity='warning', code='incomplete_result', scenario=r['case_id'], model=a['project'])
            for c in db.execute("SELECT column_id,metric,unit FROM result_columns WHERE result_id=? AND metric IN ('loading','voltage')", (r['id'],)):
                validate_unit(result, f'result_columns[{r["id"]},{c[0]}].unit', c[1], c[2], r['case_id'], a['project'])
            unresolved = db.execute('SELECT COUNT(*) FROM unresolved_rows WHERE result_id=?', (r['id'],)).fetchone()[0]
            if unresolved:
                issue(result, f'assessment_results[{r["id"]}].contingencies', 'Eindeutig zugeordnete Ausfälle', {'unresolved_rows': unresolved},
                      'Ausfallzuordnung in PowerFactory korrigieren und neu importieren.', severity='warning', code='unresolved_results',
                      scenario=r['case_id'], model=a['project'])
            _native_values(db, path, r, result, a['project'])


def _catalog(result, catalog, scenario_id, selected, context):
    outages = catalog.get('outages', [])
    if not isinstance(outages, list):
        issue(result, f'provenance[{scenario_id}].outages', 'Liste von Ausfalldefinitionen', describe(outages),
              'Ausfalldefinitionen mit Kennung und UTC-Zeitfenster exportieren.', **context)
        return
    known = set()
    for i, outage in enumerate(outages):
        if not isinstance(outage, dict):
            issue(result, f'provenance[{scenario_id}].outages.{i}', 'Objekt mit id, start und end', describe(outage),
                  'Die vollständige Ausfalldefinition exportieren.', **context)
            continue
        if isinstance(outage.get('id'), str):
            known.add(outage['id'])
        else:
            issue(result, f'provenance[{scenario_id}].outages.{i}.id', 'Ausfallkennung als Text', describe(outage.get('id')),
                  'Die Ausfallkennung ergänzen.', code='missing_field', **context)
        start, end = outage.get('start'), outage.get('end')
        if start is not None and end is not None and (isinstance(start, bool) or isinstance(end, bool)
                or not isinstance(start, (float, int)) or not isinstance(end, (float, int))
                or not math.isfinite(start) or not math.isfinite(end) or end < start):
            issue(result, f'provenance[{scenario_id}].outages.{i}.window', 'UTC-Epoch-Sekunden mit Ende >= Beginn',
                  {'start': describe(start), 'end': describe(end)}, 'Ausfallzeitraum als numerische UTC-Zeitpunkte korrigieren.', code='invalid_time', **context)
    for selected_id in selected or []:
        if isinstance(selected_id, str) and selected_id not in known:
            issue(result, f'provenance[{scenario_id}].outages', 'Definition des ausgewählten Ausfalls', selected_id,
                  'Ausfalldefinition ergänzen. Bei diesen älteren Ergebnissen ist nur die gesamte gespeicherte Simulation auswertbar; das Ausfallzeitfenster ist unbekannt.',
                  severity='warning', code='missing_outage_metadata', **context)


def _sweep_values(db, path, stored, native, result, model):
    """The cells of an n-1 result in its own file: that the file is the imported one, and what it holds."""
    from app.simulation import sweeps, values
    import duckdb
    import pyarrow as pa
    import pyarrow.parquet as pq
    identifier, context = native['id'], dict(scenario=native['case_id'], model=model)
    file = values.folder(path) / stored['path']
    if not file.resolve().is_relative_to(values.folder(path).resolve()) or not file.is_file():
        issue(result, f'sweep_values[{identifier}].path', 'Vorhandene Parquet-Datei im zugehörigen .values-Ordner', str(file),
              'Die SQLite-Datei zusammen mit ihrem vollständigen .values-Ordner kopieren.', code='missing_file', **context)
        return
    try:
        with pq.ParquetFile(file) as parquet:
            expected = sweeps.cell_schema(pa)
            if not parquet.schema_arrow.equals(expected, check_metadata=False):
                issue(result, str(file), str(expected), str(parquet.schema_arrow),
                      'Spalten und Datentypen an das Schema der n-1-Zellen anpassen.', code='invalid_schema', **context)
                return
        key = (str(file), _stat(file), _stat(path), _stat(str(path) + '-wal'), identifier, 'sweep')

        def check():
            digest = values.checksum(file)
            # Everything of the database the check reads (sweeps.faults).
            listed = hashlib.sha256(repr([sorted(map(tuple, db.execute(sql, (identifier,)))) for sql in (
                'SELECT column_id,metric FROM result_columns WHERE result_id=?', 'SELECT id FROM contingencies WHERE result_id=?')]
                ).encode()).hexdigest()
            return {'sha256': digest, 'faults': checked.remembered(path, ['sweep', digest, listed, repr(sweeps._FAULTS)], lambda: {
                name: [count, [list(e) if isinstance(e, tuple) else e for e in examples]]
                for name, (count, examples) in sweeps.faults(db, identifier).items()})}
        scanned = _raw.get_or_compute(key, check)
    except PermissionError as exc:
        raise StorageUnavailableError('Kein Lesezugriff auf die Parquet-Ergebnisdatei. Dateiberechtigungen prüfen.') from exc
    except (pa.ArrowException, duckdb.Error, OSError) as exc:
        issue(result, str(file), 'Lesbare n-1-Zellen im Backend-Schema', str(exc),
              'Die beschädigte oder inkompatible Ergebnisdatei erneut exportieren.', code='invalid_parquet', **context)
        return
    if scanned['sha256'] != stored['sha256']:
        issue(result, str(file) + '.sha256', stored['sha256'], scanned['sha256'],
              'Die unveränderte Ergebnisdatei aus demselben Import verwenden; die Datei wurde verändert.', code='checksum_mismatch', **context)
    gaps, _examples = scanned['faults']['gaps']
    for field, (count, examples) in scanned['faults'].items():
        if count and field != 'gaps':
            issue(result, f'sweep_values[{identifier}].{field}', 'Gültige und eindeutig zugeordnete n-1-Zellen',
                  {'invalid_rows': count, 'examples': examples},
                  'Native Messwerte und ihre Zuordnung korrigieren und erneut importieren.', code='invalid_native_data', **context)
    if gaps:
        issue(result, f'sweep_values[{identifier}].state', 'Gültige Messwerte oder explizite Lücken', {'missing_or_invalid_rows': gaps},
              'Nicht konvergierte Ausfälle und Lesefehler prüfen; diese Zellen werden als fehlend behandelt.',
              severity='warning', code='missing_native_values', **context)


def _native_values(db, path, native, result, model):
    from app.simulation.states import CELL_STATES
    identifier = native['id']
    stored = db.execute('SELECT * FROM sweep_values WHERE result_id=?', (identifier,)).fetchone()
    if stored:
        _sweep_values(db, path, stored, native, result, model)
        return
    key = (str(path), _stat(path), _stat(str(path) + '-wal'), identifier, 'native')
    # Chosen before the LEFT JOIN: SQLite would otherwise build the whole view result_columns for every result.
    columns = 'WITH c AS MATERIALIZED (SELECT column_id,metric FROM result_columns WHERE result_id=?) '
    def scan():
        placeholders = ','.join('?' for _ in CELL_STATES)
        return tuple(db.execute(
            columns + "SELECT COALESCE(SUM(v.value IS NOT NULL AND (typeof(v.value) NOT IN ('integer','real') OR abs(v.value)>1.7976931348623157e308 "
            "OR (c.metric IN ('loading','voltage') AND v.value<0))),0),"
            "COALESCE(SUM(typeof(v.t)<>'integer' OR v.t < -62135596800 OR v.t > 253402300799),0),"
            f"COALESCE(SUM(v.state NOT IN ({placeholders}) OR (v.state='value' AND v.value IS NULL) OR (v.state<>'value' AND v.value IS NOT NULL)),0),"
            "COALESCE(SUM(c.column_id IS NULL),0),"
            "COALESCE(SUM(v.state IN ('invalid','read_error','missing_row','missing_column','invalid_or_missing')),0) "
            "FROM result_values v LEFT JOIN c ON c.column_id=v.column_id WHERE v.result_id=?",
            (identifier, *CELL_STATES, identifier)).fetchone())
    counts = _raw.get_or_compute(key, scan)
    conditions = (
        "v.value IS NOT NULL AND (typeof(v.value) NOT IN ('integer','real') OR abs(v.value)>1.7976931348623157e308 OR (c.metric IN ('loading','voltage') AND v.value<0))",
        "typeof(v.t)<>'integer' OR v.t < -62135596800 OR v.t > 253402300799",
        f"v.state NOT IN ({','.join('?' for _ in CELL_STATES)}) OR (v.state='value' AND v.value IS NULL) OR (v.state<>'value' AND v.value IS NOT NULL)",
        'c.column_id IS NULL',
    )
    for count, field, expected, condition in zip(counts[:4], ('value','t','state','column_id'),
                                    ('Endliche numerische Messwerte; Auslastung/Spannung >= 0', 'UTC-Epoch-Sekunden als Ganzzahl',
                                     CELL_STATES, 'Kennung einer gespeicherten Ergebnisspalte'), conditions):
        if count:
            examples = [dict(row) for row in db.execute(
                columns + 'SELECT v.t,v.column_id,v.value,v.state FROM result_values v LEFT JOIN c '
                f'ON c.column_id=v.column_id WHERE v.result_id=? AND ({condition}) LIMIT 5',
                (identifier, identifier, *(CELL_STATES if field == 'state' else ())))]
            issue(result, f'result_values[{identifier}].{field}', expected, {'invalid_rows': count, 'examples': examples},
                  'Native Messwerte und ihre Zuordnung korrigieren und erneut importieren.', code='invalid_native_data',
                  scenario=native['case_id'], model=model)
    if counts[4]:
        issue(result, f'result_values[{identifier}].state', 'Gültige Messwerte oder explizite Lücken', {'missing_or_invalid_rows': counts[4]},
              'Native Berechnungs- und Lesefehler prüfen; diese Zellen werden als fehlend behandelt.',
              severity='warning', code='missing_native_values', scenario=native['case_id'], model=model)


def validate_unit(result, field, metric, unit, scenario, model):
    allowed = {'loading': {'%'}, 'voltage': {'p.u.', 'pu', 'p.u', 'kV', 'kv'}}
    if isinstance(metric, str) and metric in allowed and (not isinstance(unit, str) or unit not in allowed[metric]):
        issue(result, field, sorted(allowed[metric]), describe(unit),
              "Auslastung als numerischen Prozentwert (loading_percent, z. B. 87.5) mit Einheit '%' liefern; Spannung in p.u. oder kV.",
              code='invalid_unit', scenario=scenario, model=model)


def _inspect_run(db, path, run_id, result, scenario):
    r = db.execute('SELECT * FROM analysis_runs WHERE id=?', (run_id,)).fetchone()
    if r is None:
        issue(result, f'analysis_runs[{run_id}]', 'Vorhandener Simulationslauf', 'missing',
              'Fehlenden Simulationslauf samt Ergebnissen erneut importieren.', scenario=scenario, code='missing_run')
        return
    context = dict(scenario=scenario, model=r['project'])
    if r['status'] not in ('completed', 'partial', 'incomplete', 'not_converged', 'failed'):
        issue(result, f'analysis_runs[{run_id}].status', 'completed, partial, incomplete, not_converged oder failed', r['status'],
              'Den tatsächlichen Berechnungsstatus exportieren.', code='invalid_status', **context)
    elif r['status'] != 'completed':
        issue(result, f'analysis_runs[{run_id}].status', 'completed', r['status'],
              'Berechnungsfehler prüfen und fehlende Ergebnisse erneut importieren.', severity='warning', code='incomplete_run', **context)
    try:
        Run.model_validate(dict(r) | {'status': 'completed'})  # stored run states also include native convergence states
    except ValidationError as exc:
        schema_errors(result, exc.errors(), Run.model_json_schema(), prefix=f'analysis_runs[{run_id}].', **context)
    for table, cls in (('analysis_elements', Element), ('analysis_metrics', Metric)):
        for row in db.execute(f'SELECT * FROM {table} WHERE run_id=?', (run_id,)):
            obj = dict(row)
            obj.pop('run_id')
            try:
                cls.model_validate(obj)
            except ValidationError as exc:
                schema_errors(result, exc.errors(), cls.model_json_schema(), prefix=f'{table}[{run_id},{row["id"]}].', **context)
            if table == 'analysis_metrics':
                validate_unit(result, f'{table}[{run_id},{row["id"]}].unit', row['id'], row['unit'], **context)
    series = [tuple(row) for row in db.execute('SELECT id,metric_id,element_id FROM analysis_series WHERE run_id=?', (run_id,))]
    if not series:
        issue(result, f'analysis_series[{run_id}]', 'Mindestens eine Zeitreihe mit Messgröße und Betriebsmittel', 'missing',
              'Messgrößen in PowerFactory aktivieren und Ergebnisse erneut importieren.',
              severity='warning' if r['status'] in ('failed', 'not_converged') else 'error', code='missing_series', **context)
        return
    broken = db.execute('SELECT s.id FROM analysis_series s WHERE s.run_id=? AND ('
                        'NOT EXISTS (SELECT 1 FROM analysis_elements e WHERE e.run_id=s.run_id AND e.id=s.element_id) OR '
                        'NOT EXISTS (SELECT 1 FROM analysis_metrics m WHERE m.run_id=s.run_id AND m.id=s.metric_id))', (run_id,)).fetchall()
    for (series_id,) in broken:
        issue(result, f'analysis_series[{series_id}]', 'Vorhandenes Betriebsmittel und vorhandene Messgröße', 'dangling reference',
              'Fehlende Betriebsmittel-/Messgrößenmetadaten ergänzen.', code='missing_reference', **context)
    raw_file = db.execute('SELECT * FROM run_values WHERE run_id=?', (run_id,)).fetchone()
    if raw_file:
        _inspect_parquet(db, path, raw_file, series, result, context)
    else:
        rows = db.execute('SELECT v.t,v.value,s.metric_id,s.id FROM analysis_series s JOIN analysis_values v ON v.series_id=s.id WHERE s.run_id=?', (run_id,))
        counts = dict(rows=0, missing=0, invalid_value=0, invalid_time=0)
        examples = {}
        seen = set()
        for t, value, metric, series_id in rows:
            seen.add(series_id)
            counts['rows'] += 1
            if not isinstance(t, int) or not -62135596800 <= t <= 253402300799:
                counts['invalid_time'] += 1
                examples['invalid_time'] = describe(t)
            if value is None:
                counts['missing'] += 1
            elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or (metric in ('loading', 'voltage') and value < 0):
                counts['invalid_value'] += 1
                examples['invalid_value'] = describe(value)
        counts['missing_series'] = len(series) - len(seen)
        examples['missing_series'] = [s[0] for s in series if s[0] not in seen]
        _value_issues(result, run_id, counts, examples, context)


def _value_issues(result, run_id, counts, examples, context):
    for key, expected, fix in (
        ('invalid_value', 'Endliche numerische Messwerte; Auslastung und Spannung >= 0',
         "loading_percent als Zahl liefern. Im Backend: metric_id='loading', value=87.5, unit='%'; keine Prozentzeichen oder Textwerte."),
        ('invalid_time', 'UTC-Epoch-Sekunden als Ganzzahl im gültigen Datumsbereich', 'Zeitstempel ins UTC-Epoch-Sekundenformat umwandeln.'),
        ('orphan', 'series_id einer Zeitreihe dieses Laufs', 'Fehlende Zeitreihenmetadaten ergänzen bzw. fremde Serien entfernen.'),
        ('missing_series', 'Messwerte für jede deklarierte Zeitreihe', 'Fehlende Zeitreihen vollständig exportieren und erneut importieren.'),
    ):
        if counts.get(key):
            issue(result, f'analysis_values[{run_id}].{key}', expected, {'count': counts[key], 'example': examples.get(key)},
                  fix, code=key, **context)
    if not counts['rows']:
        issue(result, f'analysis_values[{run_id}]', 'Messwerte für die gespeicherten Zeitreihen', 'empty',
              'Zeitreihen vollständig exportieren und erneut importieren.', code='missing_values', **context)
    if counts.get('missing'):
        issue(result, f'analysis_values[{run_id}].value', 'Gültiger Messwert oder explizite Datenlücke', {'null_values': counts['missing']},
              'Berechnungs-/Konvergenzstatus prüfen. Fehlende Werte werden als Lücke behandelt und dürfen nicht als gültig bewertet werden.',
              code='missing_values', severity='warning', **context)


_BAD_TIME = "t IS NULL OR t < -62135596800 OR t > 253402300799"
# Rows, NULL values, invalid values (non-finite; negative loading/voltage), invalid times, rows of unknown series, the
# series found, and one example of each defect. -inf counts once (non-finite), as in a row-by-row check.
_RAW_SCAN = (
    "WITH per AS (SELECT series_id, COUNT(*) AS n, COUNT(*) FILTER (WHERE value IS NULL) AS nulls,"
    " COUNT(*) FILTER (WHERE NOT isfinite(value)) AS nonfinite, COUNT(*) FILTER (WHERE isfinite(value) AND value < 0) AS negative,"
    f" COUNT(*) FILTER (WHERE {_BAD_TIME}) AS bad_t, any_value(value) FILTER (WHERE NOT isfinite(value)) AS nonfinite_example,"
    " any_value(value) FILTER (WHERE isfinite(value) AND value < 0) AS negative_example,"
    f" any_value(t) FILTER (WHERE {_BAD_TIME}) AS t_example FROM read_parquet(?) GROUP BY series_id),"
    " checked AS (SELECT per.*, s.id AS known, nonfinite + CASE WHEN s.metric IN ('loading','voltage') THEN negative ELSE 0 END AS invalid,"
    " CASE WHEN nonfinite > 0 THEN nonfinite_example ELSE negative_example END AS invalid_example"
    " FROM per LEFT JOIN series s ON s.id = per.series_id)"
    " SELECT COALESCE(SUM(n), 0), COALESCE(SUM(nulls), 0), COALESCE(SUM(invalid), 0), COALESCE(SUM(bad_t), 0),"
    " COALESCE(SUM(n) FILTER (WHERE known IS NULL), 0), list(known) FILTER (WHERE known IS NOT NULL),"
    " any_value(invalid_example) FILTER (WHERE invalid > 0), any_value(t_example) FILTER (WHERE bad_t > 0),"
    " any_value(series_id) FILTER (WHERE known IS NULL) FROM checked")


def _inspect_parquet(db, path, stored, series, result, context):
    from app.simulation import values
    file = values.folder(path) / stored['path']
    if not file.resolve().is_relative_to(values.folder(path).resolve()) or not file.is_file():
        issue(result, f'run_values[{stored["run_id"]}].path', 'Vorhandene Parquet-Datei im zugehörigen .values-Ordner', str(file),
              'Die SQLite-Datei zusammen mit ihrem vollständigen .values-Ordner kopieren.', code='missing_file', **context)
        return
    import pyarrow as pa
    import pyarrow.parquet as pq
    import duckdb
    try:
        # Readers use these optional snapshots when present. Missing snapshots fall back to SQLite.
        for table, sql in values._METADATA.items():
            side = values.find_sidecar(values.folder(path), stored['path'], table)
            if side.exists():
                expected_metadata = values._metadata_table(pa, table, db.execute(sql, (stored['run_id'],)).fetchall())
                with pq.ParquetFile(side) as metadata:
                    actual_metadata = metadata.read()
                keys = [(row[1], 'ascending') for row in expected_tables()[table] if row[5]]
                same = actual_metadata.schema.equals(expected_metadata.schema, check_metadata=False)
                if same:
                    same = actual_metadata.sort_by(keys).equals(expected_metadata.sort_by(keys), check_metadata=False)
                if not same:
                    issue(result, str(side), str(expected_metadata.schema),
                          {'schema': str(actual_metadata.schema), 'rows': actual_metadata.num_rows},
                          'Die unveränderten Metadaten aus demselben Import kopieren oder die Analyse erneut importieren.',
                          code='inconsistent_metadata', **context)
        with pq.ParquetFile(file) as parquet:
            expected = values.value_schema(pa)
            if not parquet.schema_arrow.equals(expected, check_metadata=False):
                issue(result, str(file), str(expected), str(parquet.schema_arrow),
                      'Spalten und Datentypen an das Zeitreihenschema des Backends anpassen.', code='invalid_schema', **context)
                return
            if parquet.metadata.num_rows != stored['rows'] or file.stat().st_size != stored['bytes']:
                issue(result, str(file), {'rows': stored['rows'], 'bytes': stored['bytes']},
                      {'rows': parquet.metadata.num_rows, 'bytes': file.stat().st_size},
                      'Unveränderte Ergebnisdateien aus demselben Import zusammen verwenden.', code='incomplete_file', **context)
        listed = hashlib.sha256(repr(series).encode()).hexdigest()
        key = (str(file), _stat(file), stored['sha256'], listed)
        def scan():
            # Aggregate per series first (tens of thousands of groups) and only then join the series list: the same
            # counts as a row-by-row join, about ten times faster on all cores (393 M values: 21 s -> 1.7 s).
            with duckdb.connect() as connection:
                connection.register('series', pa.table({'id': [r[0] for r in series], 'metric': [r[1] for r in series]}))
                row = connection.execute(_RAW_SCAN, [str(file)]).fetchone()
                found = set(row[5] or [])
                missing = [s[0] for s in series if s[0] not in found]
                return {'counts': dict(zip(('rows','missing','invalid_value','invalid_time','orphan'), row[:5])) | {'missing_series': len(missing)},
                        'examples': {'invalid_value': describe(row[6]), 'invalid_time': describe(row[7]),
                                     'orphan': describe(row[8]), 'missing_series': missing}}

        def check():
            digest = values.checksum(file)
            return checked.remembered(path, ['run', digest, listed, _RAW_SCAN], scan) | {'sha256': digest}
        scanned = _raw.get_or_compute(key, check)
        if scanned['sha256'] != stored['sha256']:
            issue(result, str(file) + '.sha256', stored['sha256'], scanned['sha256'],
                  'Die unveränderte Ergebnisdatei aus demselben Import verwenden; die Datei wurde verändert.', code='checksum_mismatch', **context)
        _value_issues(result, stored['run_id'], scanned['counts'], scanned['examples'], context)
    except PermissionError as exc:
        raise StorageUnavailableError('Kein Lesezugriff auf die Parquet-Ergebnisdatei. Dateiberechtigungen prüfen.') from exc
    except (pa.ArrowException, duckdb.Error, OSError) as exc:
        issue(result, str(file), 'Lesbare Parquet-Zeitreihen im Backend-Schema', str(exc),
              'Die beschädigte oder inkompatible Ergebnisdatei erneut exportieren.', code='invalid_parquet', **context)


def validate_bundle(data, source='RunBundle', *, with_report=False):
    result = report(source, data.get('run', {}).get('id') if isinstance(data, dict) and isinstance(data.get('run'), dict) else None)
    scenario = data.get('run', {}).get('name') if isinstance(data, dict) and isinstance(data.get('run'), dict) else None
    model = data.get('run', {}).get('project') if isinstance(data, dict) and isinstance(data.get('run'), dict) else None
    context = dict(scenario=scenario, model=model)
    try:
        bundle = RunBundle.model_validate(data)
    except ValidationError as exc:
        schema_errors(result, exc.errors(), RunBundle.model_json_schema(), **context)
        bundle = None
    if isinstance(data, dict):
        if isinstance(data.get('run'), dict) and data['run'].get('status') in ('partial', 'failed'):
            issue(result, 'run.status', 'completed', data['run']['status'],
                  'Berechnungsstatus prüfen; der Lauf ist ausdrücklich unvollständig oder fehlgeschlagen.',
                  severity='warning', code='incomplete_run', **context)
        if bundle is None:
            for field in ('elements', 'metrics'):
                seen_ids = set()
                entries = data.get(field)
                for i, item in enumerate(entries if isinstance(entries, list) else []):
                    identifier = item.get('id') if isinstance(item, dict) else None
                    if not isinstance(identifier, str):
                        continue
                    if identifier in seen_ids:
                        issue(result, f'{field}.{i}.id', 'Eindeutige Kennung', identifier,
                              'Doppelte Metadatenkennungen entfernen oder korrigieren.', code='duplicate_id', **context)
                    seen_ids.add(identifier)
        metrics = data.get('metrics')
        if isinstance(metrics, list):
            for i, metric in enumerate(metrics):
                if isinstance(metric, dict):
                    validate_unit(result, f'metrics.{i}.unit', metric.get('id'), metric.get('unit'), scenario, model)
        samples = data.get('samples')
        if isinstance(samples, list):
            if not samples:
                issue(result, 'samples', 'Mindestens ein Messwert für die importierten Zeitreihen', 'empty',
                      'Die Zeitreihen zusammen mit den Metadaten exportieren.', code='missing_series', **context)
            missing = 0
            non_ok = 0
            keys = set()
            elements = {x.get('id') for x in data.get('elements', []) if isinstance(x, dict) and isinstance(x.get('id'), str)} if isinstance(data.get('elements'), list) else set()
            metric_ids = {x.get('id') for x in metrics if isinstance(x, dict) and isinstance(x.get('id'), str)} if isinstance(metrics, list) else set()
            for i, sample in enumerate(samples):
                if not isinstance(sample, dict):
                    continue
                value = sample.get('value')
                if sample.get('metric_id') in ('loading', 'voltage') and isinstance(value, (int, float)) and value < 0:
                    issue(result, f'samples.{i}.value', 'Auslastung/Spannung >= 0', describe(value),
                          'Messwert und Einheit korrigieren; keine stillschweigende Umrechnung.', code='invalid_value', **context)
                if value is None and 'value' in sample:
                    missing += 1
                if sample.get('status') in ('warning', 'failed'):
                    non_ok += 1
                if bundle is None:
                    for field, known in (('element_id', elements), ('metric_id', metric_ids)):
                        ref = sample.get(field)
                        if isinstance(ref, str) and ref not in known:
                            issue(result, f'samples.{i}.{field}', 'Kennung aus elements[].id bzw. metrics[].id', ref,
                                  'Die referenzierten Pflichtmetadaten ergänzen oder die Kennung korrigieren.', code='missing_reference', **context)
                    try:
                        stamp = sample.get('timestamp')
                        stamp = datetime.fromisoformat(stamp.replace('Z', '+00:00')) if isinstance(stamp, str) else stamp
                        if (isinstance(stamp, datetime) and stamp.utcoffset() is not None
                                and isinstance(sample.get('element_id'), str) and isinstance(sample.get('metric_id'), str)):
                            key = sample['element_id'], sample['metric_id'], stamp
                            if key in keys:
                                issue(result, f'samples.{i}', 'Eindeutiger Schlüssel (Betriebsmittel, Messgröße, UTC-Zeitpunkt)',
                                      {'element_id': key[0], 'metric_id': key[1], 'timestamp': stamp.isoformat()},
                                      'Doppelte Messungen entfernen; Zeitzonen werden vor dem Vergleich normalisiert.', code='duplicate_sample', **context)
                            keys.add(key)
                    except (ValueError, TypeError):
                        pass  # invalid timestamps already have their own schema diagnostic
            if missing:
                issue(result, 'samples.value', 'Numerische Messwerte oder explizite Datenlücken', {'null_values': missing},
                      'Berechnungsstatus prüfen; fehlende Werte werden als Lücke angezeigt.', code='missing_values', severity='warning', **context)
            if non_ok:
                issue(result, 'samples.status', 'ok', {'warning_or_failed_samples': non_ok},
                      'Berechnungsstatus prüfen; fehlgeschlagene Messungen werden als Lücke gespeichert.',
                      code='incomplete_samples', severity='warning', **context)
    require_valid(result)
    return (bundle, result) if with_report else bundle
