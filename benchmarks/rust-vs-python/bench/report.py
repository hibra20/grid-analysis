"""Turn results/*.jsonl into results/MESSWERTE.md (all numbers), results/summary.json and charts (PNG).

    .venv/bin/python bench/report.py
"""

import json
import math
import re
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

from common import RESULTS, ROOT  # noqa: E402

PY, RS, PY4 = 'python', 'rust', 'python-4w'
COLOUR = {PY: '#2563eb', RS: '#c2410c', PY4: '#7c3aed'}
NAME = {PY: 'Python', RS: 'Rust', PY4: 'Python (4 Prozesse)'}


def disturbed(name):
    """Line ranges [from_line, to_line) of a result file that were measured while the computer did other work
    (results/disturbed.json); they stay in the file and are left out of the evaluation."""
    path = RESULTS / 'disturbed.json'
    ranges = json.loads(path.read_text()) if path.exists() else []
    return [r for r in ranges if r.get('file', 'api.jsonl') == name]


def read(name):
    path = RESULTS / name
    if not path.exists():
        return []
    skip = disturbed(name)
    return [json.loads(line) for number, line in enumerate(path.read_text().splitlines())
            if line.strip() and not any(r['from_line'] <= number < r['to_line'] for r in skip)]


def quantile(data, p):
    data = sorted(data)
    at = (len(data) - 1) * p
    low, high = math.floor(at), math.ceil(at)
    return data[low] + (data[high] - data[low]) * (at - low)


def median(data):
    return statistics.median(data) if data else float('nan')


def ms(value):
    if value is None or value != value:
        return '–'
    if value >= 10_000:
        return f'{value / 1000:,.1f} s'.replace(',', ' ')
    return f'{value:.0f}' if value >= 100 else f'{value:.1f}' if value >= 10 else f'{value:.2f}'


def size(bytes_):
    for unit in ('B', 'kB', 'MB', 'GB'):
        if bytes_ < 1000 or unit == 'GB':
            return f'{bytes_:.0f} {unit}' if unit == 'B' else f'{bytes_:.1f} {unit}'
        bytes_ /= 1000


def ratio(python, rust):
    """How many times faster Rust is (below 1: Python is faster)."""
    if not python or not rust or python != python or rust != rust:
        return '–'
    return f'{python / rust:.2f}×'


def table(header, rows, align=None):
    align = align or ['---'] + ['--:'] * (len(header) - 1)
    return '\n'.join(['| ' + ' | '.join(header) + ' |', '|' + '|'.join(align) + '|',
                      *('| ' + ' | '.join(str(c).replace('|', '/') for c in row) + ' |' for row in rows)]) + '\n'


def collect(records, phase, key):
    found = defaultdict(list)
    for r in records:
        if r['phase'] == phase:
            found[key(r)].append(r)
    return found


def pooled(runs, field='ms'):
    return [v for r in runs for v in r[field]]


def round_medians(runs):
    by_round = defaultdict(list)
    for r in runs:
        by_round[r['round']].extend(r['ms'])
    return [median(v) for v in by_round.values()]


def server_part(runs, name):
    values = [v for r in runs for v in r['server'].get(name, [])]
    return median(values) if values else 0.0


# ------------------------------------------------------------------ API

def api_sections(records, summary):
    out = []
    startup = collect(records, 'startup', lambda r: r['backend'])
    if startup:
        out.append('## 1. Backend-Start\n\nVom Prozessstart bis zur ersten Antwort auf `/health` (Median).\n')
        rows = []
        for backend in (PY, RS):
            runs = startup[backend]
            rows.append([NAME[backend], ms(median([r['ready_ms'] for r in runs])), ms(median([r['startup_ms'] for r in runs])),
                         f'{median([r["idle_rss_mb"] for r in runs]):.0f}', len(runs)])
            summary.setdefault('startup', {})[backend] = {'ready_ms': median([r['ready_ms'] for r in runs]),
                                                          'idle_rss_mb': median([r['idle_rss_mb'] for r in runs])}
        out.append(table(['Backend', 'Prozessstart → bereit (ms)', 'davon im Programm (ms)', 'Speicher im Leerlauf (MB)', 'n'], rows))

    cold = collect(records, 'cold', lambda r: (r['case'], r['variant'], r['backend']))
    if cold:
        out.append('## 2. Erste Anfrage nach einem Neustart (kalter Prozess, warmer Dateicache des Betriebssystems)\n')
        rows = []
        for case, variant in dict.fromkeys((k[0], k[1]) for k in cold):
            p, r = median(pooled(cold[case, variant, PY])), median(pooled(cold[case, variant, RS]))
            warm = [x for x in records if x['phase'] == 'latency' and x['case'] == case and x['variant'] == variant]
            pw = median(pooled([x for x in warm if x['backend'] == PY]))
            rw = median(pooled([x for x in warm if x['backend'] == RS]))
            rows.append([case, variant.replace('|', ' · '), ms(p), ms(pw), ms(r), ms(rw), ratio(p, r)])
        out.append(table(['Abfrage', 'Variante', 'Python kalt', 'Python warm', 'Rust kalt', 'Rust warm', 'Rust schneller (kalt)'], rows))

    latency = collect(records, 'latency', lambda r: (r['group'], r['case'], r['variant'], r['backend']))
    if latency:
        out.append('## 3. Antwortzeiten, eine Anfrage nach der anderen (warm)\n\n'
                   'HTTP-Antwortzeit in ms bis zum letzten Byte (Lastgenerator in Rust, Loopback). P99 nur ab 100 Messungen. '
                   '„Rust schneller“ = Median Python / Median Rust. Variante: Implementierung · Format · Rechenort.\n')
        groups = dict.fromkeys(k[0] for k in latency)
        for group in groups:
            rows = []
            for case, variant in dict.fromkeys((k[1], k[2]) for k in latency if k[0] == group):
                runs = {b: latency[group, case, variant, b] for b in (PY, RS)}
                if not runs[PY] or not runs[RS]:
                    continue
                values = {b: pooled(runs[b]) for b in runs}
                p99 = lambda v: ms(quantile(v, 0.99)) if len(v) >= 100 else '–'
                spread = {b: round_medians(runs[b]) for b in runs}
                rows.append([case, variant.replace('|', ' · '),
                             ms(median(values[PY])), ms(quantile(values[PY], 0.95)), p99(values[PY]),
                             ms(median(values[RS])), ms(quantile(values[RS], 0.95)), p99(values[RS]),
                             ratio(median(values[PY]), median(values[RS])),
                             size(median(pooled(runs[PY], 'bytes'))),
                             f'{len(values[PY])}/{len(values[RS])}'])
                summary.setdefault('latency', []).append({
                    'group': group, 'case': case, 'variant': variant,
                    **{b: {'p50': median(values[b]), 'p95': quantile(values[b], 0.95), 'n': len(values[b]),
                           'p99': quantile(values[b], 0.99) if len(values[b]) >= 100 else None,
                           'round_min': min(spread[b]), 'round_max': max(spread[b]),
                           'bytes': median(pooled(runs[b], 'bytes')),
                           'cpu_ms': 1000 * sum(r['cpu_s'] for r in runs[b]) / sum(r['requests'] for r in runs[b]),
                           'peak_rss_mb': max(r['peak_rss_mb'] for r in runs[b]),
                           'server': {n: server_part(runs[b], n) for n in ('ids', 'db', 'map', 'compute', 'serialize', 'gzip', 'total')}}
                       for b in runs}})
            out.append(f'### 3.{list(groups).index(group) + 1} {group}\n\n' + table(
                ['Abfrage', 'Variante', 'Py P50', 'Py P95', 'Py P99', 'Rust P50', 'Rust P95', 'Rust P99', 'Rust schneller', 'Antwort', 'n Py/Rs'], rows))

        out.append('## 4. Wo die Zeit im Backend bleibt (Server-Timing, Median in ms)\n\n'
                   '`ids` Betriebsmittel-IDs in SQLite auflösen · `db` DuckDB-Abfrage samt Abholen · `map` Zuordnung auf die '
                   'Kartenreihenfolge · `compute` Rechnen in Python/Rust · `serialize` Antwort erzeugen · `HTTP` Rest bis zum Client.\n')
        rows = []
        for item in summary['latency']:
            if item['variant'].split('|')[1] == 'binary' and item['group'] not in ('series', 'hour', 'block'):
                continue
            for backend in (PY, RS):
                s = item[backend]['server']
                rows.append([item['case'], item['variant'].replace('|', ' · '), NAME[backend], ms(s['ids']), ms(s['db']), ms(s['map']),
                             ms(s['compute']), ms(s['serialize'] + s['gzip']), ms(max(0.0, item[backend]['p50'] - s['total']))])
        out.append(table(['Abfrage', 'Variante', 'Backend', 'ids', 'db', 'map', 'compute', 'serialize/gzip', 'HTTP'], rows,
                         ['---', '---', '---'] + ['--:'] * 6))

        out.append('## 5. CPU-Zeit je Anfrage und Spitzenspeicher\n')
        rows = []
        for item in summary['latency']:
            rows.append([item['case'], item['variant'].replace('|', ' · '), ms(item[PY]['cpu_ms']), ms(item[RS]['cpu_ms']),
                         f'{item[PY]["peak_rss_mb"]:.0f}', f'{item[RS]["peak_rss_mb"]:.0f}'])
        out.append(table(['Abfrage', 'Variante', 'CPU-ms Python', 'CPU-ms Rust', 'Peak MB Python', 'Peak MB Rust'], rows)
                   + '\nSpitzenspeicher = höchster beobachteter Wert während dieser Abfragereihe; nicht freigegebener Speicher '
                     'früherer Abfragen desselben Serverlaufs zählt mit.\n')

    parallel = collect(records, 'concurrency', lambda r: (r['case'], r['variant'], r['concurrency'], r['backend']))
    if parallel:
        out.append('## 6. Parallele Abfragen\n\nDurchsatz = beantwortete Anfragen je Sekunde.\n')
        rows = []
        for case, variant, level in dict.fromkeys((k[0], k[1], k[2]) for k in parallel):
            cells = [case, variant.split('|')[0], level]
            entry = {'case': case, 'impl': variant.split('|')[0], 'concurrency': level}
            for backend in (PY, PY4, RS):
                runs = parallel.get((case, variant, level, backend), [])
                if not runs:
                    cells += ['–'] * 4
                    continue
                rate = median([1000 * r['requests'] / r['wall_ms'] for r in runs])
                values = pooled(runs)
                memory = max(r['peak_rss_mb'] for r in runs)
                cells += [f'{rate:.1f}', ms(median(values)), ms(quantile(values, 0.95)), f'{memory:.0f}']
                entry[backend] = {'rate': rate, 'p50': median(values), 'p95': quantile(values, 0.95),
                                  'p99': quantile(values, 0.99) if len(values) >= 100 else None, 'peak_rss_mb': memory,
                                  'cpu_cores': sum(r['cpu_s'] for r in runs) / (sum(r['wall_ms'] for r in runs) / 1000)}
            rows.append(cells)
            summary.setdefault('concurrency', []).append(entry)
        header = ['Last', 'Impl.', 'parallel']
        for backend in (PY, PY4, RS):
            short = {PY: 'Py', PY4: 'Py×4', RS: 'Rs'}[backend]
            header += [f'{short} /s', f'{short} P50', f'{short} P95', f'{short} MB']
        out.append(table(header, rows, ['---', '---'] + ['--:'] * (len(header) - 2)))
        rows = [[e['case'], e['impl'], e['concurrency'],
                 *(ms(e[b]['p99']) if b in e else '–' for b in (PY, PY4, RS)),
                 *(f'{e[b]["cpu_cores"]:.1f}' if b in e else '–' for b in (PY, PY4, RS))] for e in summary['concurrency']]
        out.append('### P99 und belegte CPU-Kerne\n\n' + table(
            ['Last', 'Impl.', 'parallel', 'Py P99', 'Py×4 P99', 'Rs P99', 'Py Kerne', 'Py×4 Kerne', 'Rs Kerne'], rows,
            ['---', '---'] + ['--:'] * 7))

    levers = collect(records, 'settings', lambda r: (r['case'], r['variant'], r['setting'], r['backend']))
    if levers:
        out.append('## 7. Sprachunabhängige Stellschrauben (Median ms)\n\n'
                   '„Messlauf“ ist Abschnitt 3 (preserve_insertion_order=false, alle Threads). Daneben dieselben Abfragen mit '
                   'DuckDBs Standard preserve_insertion_order=true, mit nur einem DuckDB-Thread und mit dem Parquet-Metadaten-Cache.\n')
        rows = []
        for case, variant in dict.fromkeys((k[0], k[1]) for k in levers):
            cells = [case, variant.replace('|', ' · ')]
            entry = {'case': case, 'variant': variant}
            for backend in (PY, RS):
                normal = median(pooled([r for r in records if r['phase'] == 'latency' and r['case'] == case
                                        and r['variant'] == variant and r['backend'] == backend]))
                other = [median(pooled(levers.get((case, variant, setting, backend), []))) for setting in
                         ('DuckDB default: preserve insertion order', '1 DuckDB thread', 'Parquet metadata cache')]
                cells += [ms(normal), *map(ms, other)]
                entry[backend] = dict(zip(('run', 'preserve_order', 'one_thread', 'metadata_cache'), [normal, *other]))
            rows.append(cells)
            summary.setdefault('settings', []).append(entry)
        out.append(table(['Abfrage', 'Variante', *(f'{b} {s}' for b in ('Py', 'Rs') for s in ('Messlauf', 'Reihenfolge bewahren', '1 Thread', 'Metadaten-Cache'))], rows))
    return out


# ------------------------------------------------------------------ browser

def label(options):
    text = []
    for key, value in options.items():
        if key in ('steps', 'count', 'seconds', 'frames'):
            continue
        text.append({'strategy': '{}', 'view': {'overview': 'Gesamtnetz', 'detail': 'Ausschnitt'}.get(value, value),
                     'mode': {'all': 'alle Elemente färben', 'viewport': 'sichtbare färben'}.get(value, value),
                     'rate': '{} h/s'}.get(key, f'{key}={value}').format(value))
    return ', '.join(text) or 'Standard'


def browser_sections(records, summary):
    out = []
    runs = defaultdict(list)
    for r in records:
        if r['scenario'] in ('server', 'browser'):
            continue
        runs[r['scenario'], json.dumps({k: v for k, v in r['options'].items()}, sort_keys=True), f'{r["format"]}/{r["impl"]}', r['backend']].append(r)
    if not runs:
        return out
    keys = list(dict.fromkeys((k[0], k[1], k[2]) for k in runs))

    def each(scenario):
        for name, options, encoding in keys:
            if name == scenario:
                yield json.loads(options), encoding, {b: runs.get((name, options, encoding, b), []) for b in (PY, RS)}

    out.append('## 8. Netzkarte laden (50.000 Betriebsmittel, Chromium)\n\nMedian in ms.\n')
    parts = [('svgFetchMs', 'SVG laden'), ('svgServerMs', '… davon Server'), ('mappingRequestMs', 'Zuordnung laden'),
             ('mappingServerMs', '… davon Server'), ('mappingDecodeMs', 'Zuordnung dekodieren'), ('sanitizeMs', 'SVG prüfen (DOMPurify)'),
             ('idMappingMs', 'IDs im DOM zuordnen'), ('domInsertMs', 'ins DOM einfügen'), ('viewportIndexMs', 'Ansichtsindex'),
             ('firstViewMs', 'erste Ansicht'), ('totalMs', 'gesamt bis sichtbar')]
    for _options, encoding, found in each('load'):
        rows = []
        entry = {'encoding': encoding}
        for key, title in parts:
            values = {b: median([r['result'][key] for r in found[b]]) for b in (PY, RS)}
            rows.append([title, ms(values[PY]), ms(values[RS])])
            for b in (PY, RS):
                entry.setdefault(b, {})[key] = values[b]
        for b in (PY, RS):
            if found[b]:
                entry[b].update(domNodes=found[b][0]['result']['domNodes'], svgBytes=found[b][0]['result']['svgBytes'],
                                mappingBytes=found[b][0]['result']['mappingBytes'],
                                heapMb=median([r['browser']['after']['heapMb'] for r in found[b]]))
        rows.append(['JS-Speicher danach (MB)', f'{entry[PY]["heapMb"]:.0f}', f'{entry[RS]["heapMb"]:.0f}'])
        summary.setdefault('load', []).append(entry)
        out.append(f'### {encoding}\n\n' + table(['Schritt', 'Python', 'Rust'], rows))

    out.append('## 9. Bedienaktionen der Netzkarte\n\n„gesamt“ = Aktion bis das neue Bild gezeichnet ist (inkl. zwei Frames), '
               'Median / P95 in ms über alle Schritte. Die anderen Spalten sind Mediane nicht gepufferter Schritte.\n')
    for scenario, title in (('hours', 'Fortlaufende Stundenwechsel'), ('jumps', 'Sprünge zu beliebigen Zeitpunkten'),
                            ('metrics', 'Wechsel zwischen P, Q, I, U'), ('filters', 'Grid-/Spannungsfilter'),
                            ('allMetrics', 'Alle 50.000 × P, Q, I, U zu einem Zeitpunkt')):
        rows = []
        for options, encoding, found in each(scenario):
            cells = [label(options), encoding]
            entry = {'scenario': scenario, 'options': options, 'encoding': encoding}
            for b in (PY, RS):
                steps = [s for r in found[b] for s in r['result']['steps']]
                if not steps:
                    cells += ['–'] * 6
                    continue
                fresh = [s for s in steps if not s.get('cached')] or steps
                total = [s['totalMs'] for s in steps]
                values = {'p50': median(total), 'p95': quantile(total, 0.95), 'server': median([s['serverMs'] for s in fresh]),
                          'request': median([s['requestMs'] for s in fresh]), 'decode': median([s['decodeMs'] for s in fresh]),
                          'paint': median([s.get('paintMs', 0) for s in steps]), 'bytes': median([s['bytes'] for s in fresh]),
                          'n': len(steps)}
                entry[b] = values
                cells += [f'{ms(values["p50"])} / {ms(values["p95"])}', ms(values['server']), ms(values['request']),
                          ms(values['decode']), ms(values['paint']) if scenario != 'allMetrics' else '–', size(values['bytes'])]
            rows.append(cells)
            summary.setdefault('steps', []).append(entry)
        header = ['Variante', 'Format/Impl.']
        for short in ('Py', 'Rs'):
            header += [f'{short} gesamt', f'{short} Server', f'{short} Anfrage', f'{short} Dekod.', f'{short} Zeichnen', f'{short} Daten']
        out.append(f'### {title}\n\n' + table(header, rows, ['---', '---'] + ['--:'] * 12))

    for scenario, title in (('playback', 'Automatische Wiedergabe'), ('combined', 'Benchmark C: Karte, vier Diagramme, Filterwechsel und Detailabrufe gleichzeitig')):
        rows = []
        for options, encoding, found in each(scenario):
            cells = [label(options), encoding]
            entry = {'scenario': scenario, 'options': options, 'encoding': encoding}
            for b in (PY, RS):
                results = [r['result'] for r in found[b]]
                if not results:
                    cells += ['–'] * (5 if scenario == 'playback' else 7)
                    continue
                steps = [s['totalMs'] for r in results for s in r['steps']]
                values = {'rate': median([r['achievedRate'] for r in results]), 'p50': median(steps), 'p95': quantile(steps, 0.95),
                          'fps': median([r['frames']['fps'] for r in results]),
                          'dropped': median([r['frames']['droppedFrames'] for r in results]),
                          'frameP95': median([r['frames']['frameP95'] for r in results])}
                cells += [f'{values["rate"]:.1f}', f'{ms(values["p50"])} / {ms(values["p95"])}', f'{values["fps"]:.0f}',
                          f'{values["dropped"]:.0f}']
                if scenario == 'combined':
                    charts = [c['totalMs'] for r in results for c in r['chartRounds']]
                    detail = [v for r in results for v in r['detailMs']]
                    values.update(chart_p50=median(charts), chart_p95=quantile(charts, 0.95), detail_p50=median(detail),
                                  detail_p95=quantile(detail, 0.95), chart_rounds=len(charts) / len(results))
                    cells += [f'{ms(values["chart_p50"])} / {ms(values["chart_p95"])}', f'{ms(values["detail_p50"])} / {ms(values["detail_p95"])}',
                              f'{values["chart_rounds"]:.1f}']
                else:
                    cells += [ms(values['frameP95'])]
                entry[b] = values
            rows.append(cells)
            summary.setdefault(scenario, []).append(entry)
        header = ['Variante', 'Format/Impl.']
        for short in ('Py', 'Rs'):
            header += [f'{short} h/s erreicht', f'{short} Schritt P50/P95', f'{short} FPS', f'{short} ausgel. Frames']
            header += [f'{short} Diagramme P50/P95', f'{short} Detail P50/P95', f'{short} Diagrammrunden'] if scenario == 'combined' else [f'{short} Frame P95']
        number = '10' if scenario == 'playback' else '11'
        out.append(f'## {number}. {title}\n\n' + table(header, rows, ['---', '---'] + ['--:'] * (len(header) - 2)))

    out.append('## 12. Reines Rendering: Zoom, Verschieben, Mouseover, Auswahl\n')
    rows = []
    for options, encoding, found in each('zoomPan'):
        cells = [label(options)]
        entry = {'scenario': 'zoomPan', 'options': options}
        for b in (PY, RS):
            results = [r['result'] for r in found[b]]
            if not results:
                cells += ['–'] * 4
                continue
            values = {'fps': median([r['frames']['fps'] for r in results]), 'frameP95': median([r['frames']['frameP95'] for r in results]),
                      'dropped': median([r['frames']['droppedFrames'] for r in results]),
                      'script': median([v for r in results for v in r['scriptMs']])}
            entry[b] = values
            cells += [f'{values["fps"]:.0f}', ms(values['frameP95']), f'{values["dropped"]:.0f}', ms(values['script'])]
        rows.append(cells)
        summary.setdefault('render', []).append(entry)
    out.append('### Zoom und Verschieben\n\n' + table(
        ['Variante', 'Py-Lauf FPS', 'Frame P95', 'ausgel.', 'JS je Frame', 'Rs-Lauf FPS', 'Frame P95', 'ausgel.', 'JS je Frame'], rows)
        + '\nDabei wird kein Backend angefragt; Unterschiede zwischen den Läufen zeigen die Messstreuung.\n')
    for scenario, title in (('hover', 'Mouseover'), ('select', 'Auswahl mit Jahreszeitreihe')):
        rows = []
        for options, encoding, found in each(scenario):
            cells = [encoding]
            entry = {'scenario': scenario, 'encoding': encoding}
            for b in (PY, RS):
                results = [r['result'] for r in found[b]]
                if not results:
                    cells += ['–'] * 3
                    continue
                if scenario == 'hover':
                    total = [v for r in results for v in r['totalMs']]
                    handler = [v for r in results for v in r['handlerMs']]
                    values = {'p50': median(total), 'p95': quantile(total, 0.95), 'handler': median(handler)}
                    cells += [ms(values['p50']), ms(values['p95']), ms(values['handler'])]
                else:
                    steps = [s for r in results for s in r['steps']]
                    values = {k: median([s[k] for s in steps]) for k in ('totalMs', 'serverMs', 'requestMs', 'decodeMs', 'chartMs', 'bytes')}
                    cells += [ms(values['totalMs']), f'{ms(values["serverMs"])} / {ms(values["requestMs"])}', ms(values['chartMs'])]
                entry[b] = values
            rows.append(cells)
            summary.setdefault('render', []).append(entry)
        header = ['Format/Impl.'] + (['Py P50', 'Py P95', 'Py Handler', 'Rs P50', 'Rs P95', 'Rs Handler'] if scenario == 'hover'
                                     else ['Py gesamt', 'Py Server/Anfrage', 'Py Diagramm', 'Rs gesamt', 'Rs Server/Anfrage', 'Rs Diagramm'])
        out.append(f'### {title}\n\n' + table(header, rows))

    servers = defaultdict(list)
    for r in records:
        if r['scenario'] == 'server':
            servers[r['backend']].append(r['result'])
    if servers:
        out.append('### Backend während der Browser-Läufe\n\n' + table(
            ['Backend', 'CPU-Sekunden je Lauf', 'Spitzenspeicher (MB)'],
            [[NAME[b], f'{median([s["cpu_s"] for s in v]):.1f}', f'{max(s["peak_rss_mb"] for s in v):.0f}'] for b, v in servers.items()]))
        summary['browser_server'] = {b: {'cpu_s': median([s['cpu_s'] for s in v]), 'peak_rss_mb': max(s['peak_rss_mb'] for s in v)}
                                     for b, v in servers.items()}
    info = next((r['result'] for r in records if r['scenario'] == 'browser'), None)
    summary['browser'] = info
    return out


# ------------------------------------------------------------------ charts

def bar_chart(path, title, rows, backends=(PY, RS), unit='ms', log=True):
    """Horizontal grouped bars: rows = [(label, {backend: value})]."""
    rows = [r for r in rows if all(b in r[1] for b in backends)]
    if not rows:
        return None
    height = 0.8 / len(backends)
    figure, axes = plt.subplots(figsize=(10, 1.2 + 0.42 * len(rows)))
    for k, backend in enumerate(backends):
        positions = [i + k * height for i in range(len(rows))]
        values = [r[1][backend] for r in rows]
        axes.barh(positions, values, height=height, color=COLOUR[backend], label=NAME[backend])
        for y, v in zip(positions, values):
            axes.text(v, y, f' {ms(v)}', va='center', fontsize=7)
    axes.set_yticks([i + 0.4 - height / 2 for i in range(len(rows))], [r[0] for r in rows], fontsize=8)
    axes.invert_yaxis()
    if log:
        axes.set_xscale('log')
    axes.set_xlabel(unit + (' (logarithmisch)' if log else ''))
    axes.set_title(title, fontsize=11)
    axes.legend(fontsize=8)
    axes.margins(x=0.12)
    figure.tight_layout()
    figure.savefig(RESULTS / path, dpi=140)
    plt.close(figure)
    return path


def charts(summary):
    made = []
    latency = summary.get('latency', [])
    for impl, name in (('rows', 'Zeilenweise (wie Produktivcode)'), ('columnar', 'Spaltenweise (optimiert)')):
        chosen = [(x['case'], {b: x[b]['p50'] for b in (PY, RS)}) for x in latency
                  if x['group'] in ('series', 'hour', 'filter', 'block', 'map') and x['variant'].startswith(impl)
                  and x['variant'].split('|')[1] == 'binary']
        made.append(bar_chart(f'chart-data-{impl}.png', f'Datenabfragen, binär, P50 · {name}', chosen))
    for compute, name in (('sql', 'Rechnen in DuckDB'), ('host', 'Rechnen in der Backend-Sprache')):
        for impl in ('rows', 'columnar'):
            chosen = [(x['case'], {b: x[b]['p50'] for b in (PY, RS)}) for x in latency
                      if x['group'] in ('statistics', 'correlation', 'aggregate') and x['variant'] == f'{impl}|json|{compute}']
            made.append(bar_chart(f'chart-stats-{compute}-{impl}.png', f'Statistik, P50 · {name} · {impl}', chosen))
    parallel = summary.get('concurrency', [])
    names = list(dict.fromkeys(e['case'] for e in parallel))[:4]
    if names:
        figure, grid = plt.subplots(len(names), 2, figsize=(11, 2.8 * len(names)), squeeze=False)
        for row, case in enumerate(names):
            for column, impl in enumerate(('rows', 'columnar')):
                axes = grid[row][column]
                chosen = [e for e in parallel if e['case'] == case and e['impl'] == impl]
                for backend in (PY, PY4, RS):
                    points = [(e['concurrency'], e[backend]['rate']) for e in chosen if backend in e]
                    if points:
                        axes.plot(*zip(*points), marker='o', color=COLOUR[backend], label=NAME[backend])
                axes.set_title(f'{case} · {impl}', fontsize=9)
                axes.set_xlabel('parallele Anfragen', fontsize=8)
                axes.set_ylabel('Anfragen/s', fontsize=8)
                axes.set_ylim(bottom=0)
                axes.legend(fontsize=7)
        figure.tight_layout()
        figure.savefig(RESULTS / 'chart-throughput.png', dpi=140)
        plt.close(figure)
        made.append('chart-throughput.png')
    steps = [e for e in summary.get('steps', []) if e['scenario'] == 'hours' and e['options'].get('view', 'detail') == 'detail']
    made.append(bar_chart('chart-map-steps.png', 'Stundenwechsel bis sichtbar, P50',
                          [(f'{e["options"]["strategy"]} · {e["encoding"]}', {b: e[b]['p50'] for b in (PY, RS) if b in e}) for e in steps], log=False))
    return [m for m in made if m]


def code_size():
    def lines(paths):
        return sum(1 for p in paths for line in p.read_text().splitlines()
                   if line.strip() and not re.match(r'\s*(#|//)', line))
    python = [ROOT / 'python_backend/app.py']
    rust = sorted((ROOT / 'rust_backend/src').glob('*.rs'))
    lock = (ROOT / 'rust_backend/Cargo.lock').read_text()
    binary = ROOT / 'rust_backend/target/release/bench-backend'
    return {'python_lines': lines(python), 'rust_lines': lines(rust), 'rust_crates': lock.count('[[package]]'),
            'rust_binary_mb': round(binary.stat().st_size / 1e6, 1) if binary.exists() else None}


def main():
    summary = {'code': code_size()}
    api = read('api.jsonl')
    browser = read('browser.jsonl')
    environment = next((r for r in api if r['phase'] == 'environment'), {})
    summary['environment'] = environment
    sections = ['# Messwerte: Rust- gegen Python-Backend\n\nErzeugt von `bench/report.py` aus `api.jsonl` und `browser.jsonl`. '
                'Zeiten in ms, falls nicht anders angegeben. Bewertung und Einordnung: [REPORT.md](../REPORT.md).\n']
    sections += api_sections(api, summary)
    sections += browser_sections(browser, summary)
    made = charts(summary)
    sections.append('## Diagramme\n\n' + '\n'.join(f'![{m}]({m})' for m in made) + '\n')
    (RESULTS / 'MESSWERTE.md').write_text('\n'.join(sections))
    (RESULTS / 'summary.json').write_text(json.dumps(summary, indent=1))
    print('written', RESULTS / 'MESSWERTE.md', 'charts:', len(made), json.dumps(summary['code']))


if __name__ == '__main__':
    main()
