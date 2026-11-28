import { useInView } from '../../hooks/useInView';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight } from 'lucide-react';
import api from '../../api/client';
import { ASSESSMENT } from '../../config/assessment';
import { LOADING_LIMITS } from '../../config/loadingBands';
import { downloadText, toCsv } from '../../util/csv';
import { isFiltering, type MapElement, type MapFilter } from '../../util/mapFilter';
import { filterRows, TEXT_FILTER_HELP } from '../../util/textFilter';
import FilterTh, { FilterStatus } from '../table/FilterTh';
import { useColumnFilters } from '../../hooks/useColumnFilters';
import type { ColumnDef } from '../../util/columnFilter';
import CoffeeLoader from '../ui/CoffeeLoader';

/** GET /maps/{name}/values?display=true: m/lo/up only when the layout token is new. */
interface Values { scenario_id: string; t: number; in_window: boolean; v: (number | null)[]; off: number[];
  m?: (0 | 1 | 2 | null)[]; lo?: (number | null)[]; up?: (number | null)[]; layout: string }
type Layout = { token: string; m: (0 | 1 | 2 | null)[]; lo: (number | null)[]; up: (number | null)[] };

interface Row {
  id: string; code: string; name: string;
  /** False for a scenario without QDS time series (n-1 only): it has no map values, every figure is empty. */
  qds: boolean; inWindow: boolean; valued: number; off: number;
  maxLoading: number | null; maxLoadingAt: number | null; warning: number; overload: number;
  minVoltage: number | null; minVoltageAt: number | null; maxVoltage: number | null; maxVoltageAt: number | null; outsideBand: number;
}

const decimals = [1, 3].map((maximumFractionDigits) => new Intl.NumberFormat('de-DE', { minimumFractionDigits: maximumFractionDigits, maximumFractionDigits }));
const integer = new Intl.NumberFormat('de-DE');
const fmt = (v: number | null, d: 0 | 1) => (v === null ? '—' : decimals[d].format(v));
const NO_SERIES = { qds: false, inWindow: false, valued: 0, off: 0, maxLoading: null, maxLoadingAt: null, warning: 0, overload: 0,
  minVoltage: null, minVoltageAt: null, maxVoltage: null, maxVoltageAt: null, outsideBand: 0 } as const;

function evaluate(values: Values, layout: Layout, keep: Uint8Array | null): Omit<Row, 'id' | 'code' | 'name'> {
  const row = { qds: true, inWindow: values.in_window, valued: 0, off: 0, maxLoading: null as number | null, maxLoadingAt: null as number | null,
    warning: 0, overload: 0, minVoltage: null as number | null, minVoltageAt: null as number | null,
    maxVoltage: null as number | null, maxVoltageAt: null as number | null, outsideBand: 0 };
  for (const i of values.off) if (!keep || keep[i]) row.off += 1;
  const off = new Set(values.off);
  for (let i = 0; i < values.v.length; i++) {
    if (keep && !keep[i]) continue;
    const v = values.v[i];
    if (v === null || off.has(i)) continue;
    row.valued += 1;
    if (layout.m[i] === 0) {
      if (row.maxLoading === null || v > row.maxLoading) { row.maxLoading = v; row.maxLoadingAt = i; }
      if (v >= LOADING_LIMITS.warning) row.warning += 1;
      if (v > LOADING_LIMITS.overload) row.overload += 1;
    } else if (layout.m[i] === 1) {
      if (row.minVoltage === null || v < row.minVoltage) { row.minVoltage = v; row.minVoltageAt = i; }
      if (row.maxVoltage === null || v > row.maxVoltage) { row.maxVoltage = v; row.maxVoltageAt = i; }
      const lower = layout.lo[i] ?? ASSESSMENT.voltageBandPu.lower;
      const upper = layout.up[i] ?? ASSESSMENT.voltageBandPu.upper;
      if (v < lower || v > upper) row.outsideBand += 1;
    }
  }
  return row;
}

/**
 * Every scenario at the chosen hour for exactly the equipment the map filter keeps (e.g. only 380 kV, only LK*):
 * the hour's map values of each scenario are read once (30,000 values each, the layout is reused) and reduced here.
 */
export default function MapScenarioComparison({ map, elements, mask, filter, scenarios, codeOf, t, selectedScenario, onPickScenario, onPickElement, revision }: {
  map: string | null;
  elements: readonly MapElement[];
  mask: Uint8Array | null;
  filter: MapFilter;
  /** has_qds false: no QDS time series (n-1 only); listed, never asked for map values. */
  scenarios: { id: string; name: string; has_qds?: boolean }[];
  /** The page's scenario code (S01 …), so a code means the same case everywhere. */
  codeOf: (id: string) => string;
  t: number | null;
  selectedScenario: string | null;
  onPickScenario: (id: string) => void;
  onPickElement: (id: string) => void;
  revision: string;
}) {
  const [loaded, setLoaded] = useState<{ key: string; values: Map<string, Values>; layouts: Map<string, Layout> } | null>(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [sectionRef, visible] = useInView<HTMLElement>({ once: false, rootMargin: '80px' });
  const loadedKey = loaded?.key;
  const layouts = useRef(new Map<string, Layout>());
  // Only scenarios with QDS time series have map values; asking for the others would fail.
  const timed = useMemo(() => scenarios.filter((s) => s.has_qds !== false), [scenarios]);
  const key = `${map}|${t}|${revision}|${timed.map((s) => s.id).join(',')}`;
  const nothingToLoad = t === null || timed.length === 0;

  useEffect(() => {
    if (!visible || loadedKey === key || !map || nothingToLoad) return;
    const controller = new AbortController();
    // A short pause while the clock is stepped through hours: only the hour that stays is read.
    const timer = window.setTimeout(() => {
      setError('');
      Promise.all(timed.map(async (s) => {
        const cached = layouts.current.get(`${map}|${s.id}`);
        const { data } = await api.get<Values>(`/maps/${encodeURIComponent(map)}/values`, {
          signal: controller.signal, params: { scenario: s.id, t, display: true, known_layout: cached?.token },
        });
        if (data.m && data.lo && data.up) layouts.current.set(`${map}|${s.id}`, { token: data.layout, m: data.m, lo: data.lo, up: data.up });
        return [s.id, data] as const;
      })).then((pairs) => { if (!controller.signal.aborted) setLoaded({ key, values: new Map(pairs), layouts: new Map(layouts.current) }); })
        .catch(() => { if (!controller.signal.aborted) setError('Die Szenariowerte dieser Stunde konnten nicht geladen werden.'); });
    }, 180);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [key, map, t, timed, visible, loadedKey, nothingToLoad]);

  const current = loaded?.key === key ? loaded : null;
  const rows = useMemo<Row[]>(() => {
    if (!current && !nothingToLoad) return [];
    return scenarios.flatMap((s) => {
      const head = { id: s.id, code: codeOf(s.id), name: s.name };
      if (s.has_qds === false) return [{ ...head, ...NO_SERIES }];
      const values = current?.values.get(s.id);
      const layout = current?.layouts.get(`${map}|${s.id}`);
      if (!values || !layout || layout.token !== values.layout || layout.m.length !== values.v.length) return [];
      return [{ ...head, ...evaluate(values, layout, mask) }];
    });
  }, [current, scenarios, map, mask, codeOf, nothingToLoad]);
  const searched = useMemo(() => filterRows(rows, query, (r) => [r.code, r.name]), [rows, query]);
  const columns: ColumnDef<Row>[] = [
    { key: 'code', label: 'Szenario', type: 'text', value: (r) => r.code },
    { key: 'name', label: 'Name', type: 'text', value: (r) => r.name },
    { key: 'maxLoading', label: 'Max. Auslastung %', type: 'number', value: (r) => r.maxLoading },
    { key: 'warning', label: `≥ ${LOADING_LIMITS.warning} %`, type: 'number', value: (r) => r.warning },
    { key: 'overload', label: `> ${LOADING_LIMITS.overload} %`, type: 'number', value: (r) => r.overload },
    { key: 'minVoltage', label: 'Min. U', type: 'number', value: (r) => r.minVoltage },
    { key: 'maxVoltage', label: 'Max. U', type: 'number', value: (r) => r.maxVoltage },
    { key: 'outsideBand', label: 'außerhalb Band', type: 'number', value: (r) => r.outsideBand },
    { key: 'off', label: 'abgeschaltet', type: 'number', value: (r) => r.off },
  ];
  const table = useColumnFilters(searched, columns);
  const listed = table.rows;
  const worst = useMemo(() => ({
    loading: Math.max(-Infinity, ...rows.map((r) => r.maxLoading ?? -Infinity)),
    overload: Math.max(0, ...rows.map((r) => r.overload)),
    band: Math.max(0, ...rows.map((r) => r.outsideBand)),
  }), [rows]);
  const kept = mask ? mask.reduce((n, x) => n + x, 0) : elements.length;
  const nameOf = (i: number | null) => (i === null ? '' : elements[i]?.[1] ?? '');
  const idOf = (i: number | null) => (i === null ? null : elements[i]?.[0] ?? null);
  const exportCsv = () => downloadText('szenariovergleich-kartenfilter.csv', toCsv(
    ['Szenario', 'Name', 'Im Ausfallfenster', 'Betriebsmittel mit Wert', 'Abgeschaltet', 'Max. Auslastung %', 'bei', `≥ ${LOADING_LIMITS.warning} %`,
      `> ${LOADING_LIMITS.overload} %`, 'Min. Spannung', 'bei', 'Max. Spannung', 'bei', 'Außerhalb Spannungsband'],
    listed.map((r) => !r.qds ? [r.code, r.name, 'keine QDS-Zeitreihe', '', '', '', '', '', '', '', '', '', '', ''] : [r.code, r.name, r.inWindow ? 'ja' : 'nein', r.valued, r.off, r.maxLoading, nameOf(r.maxLoadingAt), r.warning, r.overload,
      r.minVoltage, nameOf(r.minVoltageAt), r.maxVoltage, nameOf(r.maxVoltageAt), r.outsideBand])));

  const cell = (value: number | null, digits: 0 | 1, at: number | null, highlight: boolean) => (
    <td className={highlight ? 'is-worst' : undefined} title={nameOf(at)}>
      {fmt(value, digits)}
      {at !== null && idOf(at) && <button type="button" className="nw-sort" aria-label={`${nameOf(at)} auf der Karte zeigen`}
        onClick={(e) => { e.stopPropagation(); onPickElement(idOf(at)!); }}> <ArrowRight size={11} /></button>}
    </td>
  );

  return (
    <section ref={sectionRef} className="nw-section" aria-label="Szenariovergleich der gefilterten Betriebsmittel">
      <div className="nw-section-heading"><div><span className="nw-eyebrow">Kartenfilter × Szenarien</span>
        <h2>Szenariovergleich der Auswahl</h2>
        <p>{isFiltering(filter) ? `${integer.format(kept)} von ${integer.format(elements.length)} Betriebsmitteln (Kartenfilter)` : `Alle ${integer.format(elements.length)} Betriebsmittel der Karte`}
          {' '}· Werte zur gewählten Stunde je Szenario · Klick auf eine Zeile wählt das Szenario, der Pfeil zeigt das Betriebsmittel.</p></div>
        <div className="nw-actions"><button className="nw-button" disabled={!listed.length} onClick={exportCsv}>CSV exportieren</button></div></div>
      {timed.length < scenarios.length && <p className="nw-muted">{scenarios.length - timed.length} Szenario(s) ohne QDS-Zeitreihen (nur n-1): keine Kartenwerte verfügbar.</p>}
      <div className="nw-table-controls"><span className="nw-muted">{current || nothingToLoad ? `${rows.length} Szenarien` : ''} <FilterStatus table={table} noun="Szenarien" /></span>
        <input type="search" aria-label="Szenarien filtern" placeholder="Szenario filtern …" title={TEXT_FILTER_HELP} value={query} onChange={(e) => setQuery(e.target.value)} /></div>
      {error && <p className="nw-error" role="alert">{error}</p>}
      {!map ? <p className="nw-empty">Keine Netzkarte geladen.</p>
        : !scenarios.length ? <p className="nw-empty">Keine Szenarien.</p>
        : !current && !error && !nothingToLoad ? <CoffeeLoader label="Szenariowerte werden geladen …" /> :
        <div className="nw-table-scroll"><table className="nw-table nw-compare-table"><thead><tr>
          <FilterTh table={table} column="code" /><FilterTh table={table} column="name" /><FilterTh table={table} column="maxLoading" />
          <FilterTh table={table} column="warning" title="Leitungen und Transformatoren ab der Warngrenze" />
          <FilterTh table={table} column="overload" title="Überlastete Leitungen und Transformatoren" />
          <FilterTh table={table} column="minVoltage" /><FilterTh table={table} column="maxVoltage" />
          <FilterTh table={table} column="outsideBand" title="Sammelschienen außerhalb ihres Spannungsbands" /><FilterTh table={table} column="off" />
        </tr></thead><tbody>
          {listed.map((r) => (
            <tr key={r.id} aria-selected={r.id === selectedScenario} onClick={() => onPickScenario(r.id)} style={{ cursor: 'pointer' }}>
              <td>{r.code}</td><td title={r.name}>{r.name}{!r.qds ? <small className="nw-muted"> · keine Zeitreihen verfügbar (nur n-1)</small> : r.inWindow ? '' : <small className="nw-muted"> · außerhalb des Ausfallfensters</small>}</td>
              {r.qds ? <>
              {cell(r.maxLoading, 0, r.maxLoadingAt, r.maxLoading !== null && r.maxLoading === worst.loading)}
              <td>{integer.format(r.warning)}</td>
              <td className={r.overload > 0 && r.overload === worst.overload ? 'is-worst' : undefined}>{integer.format(r.overload)}</td>
              {cell(r.minVoltage, 1, r.minVoltageAt, false)}{cell(r.maxVoltage, 1, r.maxVoltageAt, false)}
              <td className={r.outsideBand > 0 && r.outsideBand === worst.band ? 'is-worst' : undefined}>{integer.format(r.outsideBand)}</td>
              <td>{integer.format(r.off)}</td></> : <><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td></>}
            </tr>
          ))}
        </tbody></table>{(current || nothingToLoad) && !listed.length && <p className="nw-empty">{rows.length ? 'Kein Szenario passt zum Filter.' : 'Keine Werte für diese Stunde.'}</p>}</div>}
    </section>
  );
}
