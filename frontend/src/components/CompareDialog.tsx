import { useEffect, useMemo, useRef, useState } from 'react';
import api from '../api/client';
import { compare, type AnalysisComparison, type CompareCheck, type ElementDelta, type ScenarioComparison, type ScenarioPair } from '../api/compare';
import { utc } from '../api/views';
import { UNASSIGNED, type AnalysisInfo } from '../hooks/useAnalysis';
import { downloadText, toCsv } from '../util/csv';
import { useGridFilter } from '../hooks/useGridFilter';
import FilterTh, { FilterStatus } from './table/FilterTh';
import { useColumnFilters } from '../hooks/useColumnFilters';
import type { ColumnDef } from '../util/columnFilter';
import CoffeeLoader from './ui/CoffeeLoader';
import { GitCompareArrows } from 'lucide-react';

const ANALYSIS_COLUMNS: ColumnDef<AnalysisInfo>[] = [
  { key: 'created', label: 'Created', type: 'text', value: (a) => a.created_at ?? a.name },
  { key: 'project', label: 'Project / study case', type: 'text', value: (a) => [a.project, a.study_case].filter(Boolean).join(' / ') },
  { key: 'engine', label: 'Engine', type: 'text', value: (a) => a.engine_version },
  { key: 'scenarios', label: 'Scenarios', type: 'number', value: (a) => a.scenarios },
  { key: 'status', label: 'Status', type: 'text', value: (a) => a.status },
  { key: 'start', label: 'Period (UTC)', type: 'number', value: (a) => a.period_start },
];
const PAIR_COLUMNS: ColumnDef<ScenarioPair>[] = [
  { key: 'equipment', label: 'Switched off', type: 'text', value: (p) => p.equipment.join(', ') },
  { key: 'a', label: 'A', type: 'text', value: (p) => p.a?.name },
  { key: 'b', label: 'B', type: 'text', value: (p) => p.b?.name },
  { key: 'peakA', label: 'Peak loading A', type: 'number', value: (p) => p.a?.loading_max },
  { key: 'peakB', label: 'B', type: 'number', value: (p) => p.b?.loading_max },
  { key: 'delta', label: 'Δ', type: 'number', value: (p) => p.delta_loading_max },
  { key: 'vminA', label: 'Lowest voltage A', type: 'number', value: (p) => p.a?.voltage_min },
  { key: 'vminB', label: 'B', type: 'number', value: (p) => p.b?.voltage_min },
  { key: 'overA', label: 'Overloaded times A', type: 'number', value: (p) => p.a?.overloaded_times },
  { key: 'overB', label: 'B', type: 'number', value: (p) => p.b?.overloaded_times },
];
const first = (v: ElementDelta['a']) => (Array.isArray(v) ? v[0] : v);
const second = (v: ElementDelta['a']) => (Array.isArray(v) ? v[1] : v);
/** Rows per request when every element is loaded for the column filters (the server's largest page). */
const ALL_PAGE = 5000;

const PAGE = 200;
const num = (v: number | null | undefined, digits = 1, unit = '') =>
  v === null || v === undefined || !Number.isFinite(v) ? '–' : `${v.toFixed(digits)}${unit}`;
const signed = (v: number | null | undefined, digits = 1, unit = '') =>
  v === null || v === undefined || !Number.isFinite(v) ? '–' : `${v > 0 ? '+' : ''}${v.toFixed(digits)}${unit}`;
const when = (iso: string | null) => {
  const date = iso ? new Date(iso) : null;
  return date && !Number.isNaN(date.getTime()) ? date.toLocaleString('en-GB', { dateStyle: 'short', timeStyle: 'short' }) : '–';
};
const describe = (a: AnalysisInfo) =>
  a.id === UNASSIGNED ? 'Earlier results' : `${a.name ? `${a.name} · ` : ''}${when(a.created_at)}${a.native_run_id ? ` · run ${a.native_run_id}` : ''}`;
const STATE_LABEL: Record<string, string> = { value: '', outaged: 'switched off', only_a: 'only in A', only_b: 'only in B' };
const CHECK_MARK: Record<CompareCheck['status'], string> = { ok: '✓', warning: '⚠', info: 'ℹ' };

/**
 * Analysis browser and comparison: search and filter the analyses of the file, pick two (A and B), see what makes
 * them comparable and their scenarios paired by switched-off equipment, and per pair every element in A and B with
 * the change, largest first.
 */
export default function CompareDialog({ refreshKey }: { refreshKey: number }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [analyses, setAnalyses] = useState<AnalysisInfo[] | null>(null);
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('all');
  const [picked, setPicked] = useState<string[]>([]);
  const [result, setResult] = useState<{ key: string; data: AnalysisComparison } | null>(null);
  const [error, setError] = useState('');
  const [pair, setPair] = useState<ScenarioPair | null>(null);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    api.get<{ analyses: AnalysisInfo[] }>('/analyses', { signal: controller.signal })
      .then((response) => setAnalyses(response.data.analyses ?? []))
      .catch(() => { if (!controller.signal.aborted) setAnalyses([]); });
    return () => controller.abort();
  }, [open, refreshKey]);

  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (analyses ?? []).filter((a) =>
      (status === 'all' || a.status === status)
      && (!needle || [a.name, a.project, a.study_case, a.native_run_id, a.engine_version, a.created_at, a.id]
        .some((v) => v?.toLowerCase().includes(needle))));
  }, [analyses, query, status]);
  const statuses = useMemo(() => [...new Set((analyses ?? []).map((a) => a.status))].sort(), [analyses]);
  const analysisTable = useColumnFilters(shown, ANALYSIS_COLUMNS);

  const key = picked.length === 2 ? picked.join('|') : '';
  useEffect(() => {
    if (!key) return;
    const controller = new AbortController();
    const [a, b] = key.split('|');
    compare.analyses(a, b, controller.signal)
      .then((data) => { setResult({ key, data }); setError(''); })
      .catch(() => { if (!controller.signal.aborted) setError('The two analyses could not be compared.'); });
    return () => controller.abort();
  }, [key]);
  const comparison = result?.key === key ? result.data : null;

  // Two at most: a third choice replaces the older one. The earlier analysis becomes A.
  const toggle = (id: string) => {
    setPair(null);
    setPicked((current) => {
      const next = current.includes(id) ? current.filter((x) => x !== id) : [...current, id].slice(-2);
      const order = new Map((analyses ?? []).map((a, i) => [a.id, i]));
      return next.sort((x, y) => (order.get(y) ?? 0) - (order.get(x) ?? 0));
    });
  };

  return (
    <>
      <button type="button" className="ab-chip topbar-icon" onClick={() => { setOpen(true); dialog.current?.showModal(); }}
        aria-label="Compare" title="Compare: browse the analyses of this file and compare two of them">
        <GitCompareArrows size={16} aria-hidden />
      </button>
      <dialog ref={dialog} className="ab-dialog ab-dialog--wide" aria-label="Analyses and comparison" onClose={() => setOpen(false)}>
        <div className="ab-dialog__head">
          <h3 className="across-card__title">Analyses · compare A against B</h3>
          <button type="button" className="ab-chip" onClick={() => dialog.current?.close()}>Close</button>
        </div>
        <div className="ab-chips">
          <input type="search" className="ab-control" placeholder="Search project, study case, run …" aria-label="Search analyses"
            value={query} onChange={(e) => setQuery(e.target.value)} />
          <select className="ab-control" aria-label="Analysis status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="all">Every status</option>
            {statuses.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <span className="ab-sub">Tick two analyses: the earlier is A, the later B.</span>
        </div>
        {analyses === null && open && <CoffeeLoader size="md" label="Loading analyses …" />}
        {analyses !== null && <FilterStatus table={analysisTable} noun="analyses" />}
        {analyses !== null && (
          <div className="ab-compare__scroll ab-compare__list">
            <table className="ab-table">
              <thead><tr><th /><FilterTh table={analysisTable} column="created" /><FilterTh table={analysisTable} column="project" />
                <FilterTh table={analysisTable} column="engine" /><FilterTh table={analysisTable} column="scenarios" className="ab-num" />
                <FilterTh table={analysisTable} column="status" /><FilterTh table={analysisTable} column="start" format={(v) => utc(Number(v))} /></tr></thead>
              <tbody>
                {analysisTable.rows.map((a) => {
                  const side = picked.indexOf(a.id);
                  return (
                    <tr key={a.id} aria-selected={side >= 0} onClick={() => toggle(a.id)} className="ab-compare__row">
                      <td><input type="checkbox" checked={side >= 0} onChange={() => toggle(a.id)} onClick={(e) => e.stopPropagation()}
                        aria-label={`Compare ${describe(a)}`} /> {side >= 0 && <b>{side === 0 ? 'A' : 'B'}</b>}</td>
                      <td>{describe(a)}</td>
                      <td>{[a.project, a.study_case].filter(Boolean).join(' / ') || '–'}</td>
                      <td>{a.engine_version ?? '–'}</td>
                      <td className="ab-num">{a.scenarios}</td>
                      <td>{a.status}</td>
                      <td>{a.period_start !== null && a.period_end !== null ? `${utc(a.period_start)} – ${utc(a.period_end)}` : '–'}</td>
                    </tr>
                  );
                })}
                {analysisTable.rows.length === 0 && <tr><td colSpan={7} className="ab-sub">No analysis matches.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
        {error && <p role="alert" className="ab-dialog__limits">{error}</p>}
        {picked.length === 2 && !comparison && !error && <CoffeeLoader size="md" label="Comparing …" />}
        {comparison && <AnalysisResult data={comparison} pair={pair} onPair={setPair} />}
      </dialog>
    </>
  );
}

function Checks({ checks }: { checks: CompareCheck[] }) {
  return (
    <ul className="ab-compare__checks" aria-label="Comparability">
      {checks.map((c) => (
        <li key={c.check} data-status={c.status}><span aria-hidden>{CHECK_MARK[c.status]}</span> <b>{c.check}</b> {c.detail}</li>
      ))}
    </ul>
  );
}

function AnalysisResult({ data, pair, onPair }: { data: AnalysisComparison; pair: ScenarioPair | null; onPair: (p: ScenarioPair | null) => void }) {
  const pairTable = useColumnFilters(data.pairs, PAIR_COLUMNS);
  return (
    <section className="ab-compare" aria-label="Comparison of the two analyses">
      <h4 className="across-card__title">Comparability</h4>
      <Checks checks={data.checks} />
      {data.settings.length > 0 && (
        <details>
          <summary className="ab-sub">{data.settings.length} setting(s) differ</summary>
          <table className="ab-table"><thead><tr><th>Setting</th><th>A</th><th>B</th></tr></thead>
            <tbody>{data.settings.map((s) => <tr key={s.setting}><td>{s.setting}</td><td>{JSON.stringify(s.a)}</td><td>{JSON.stringify(s.b)}</td></tr>)}</tbody>
          </table>
        </details>
      )}
      <h4 className="across-card__title">Scenarios (largest change of the peak loading first)</h4>
      <FilterStatus table={pairTable} noun="scenario pairs" />
      <div className="ab-compare__scroll">
        <table className="ab-table">
          <thead>
            <tr>
              {PAIR_COLUMNS.map((c, i) => <FilterTh key={c.key} table={pairTable} column={c.key} className={i > 2 ? 'ab-num' : undefined} />)}<th />
            </tr>
          </thead>
          <tbody>
            {pairTable.rows.map((p) => {
              const id = `${p.a?.id}|${p.b?.id}`;
              const chosen = pair !== null && `${pair.a?.id}|${pair.b?.id}` === id;
              return (
                <tr key={id} aria-selected={chosen}>
                  <td>{p.equipment.join(', ') || '–'}{p.a && p.b && !p.windows_equal && <span className="ab-sub">other outage window</span>}</td>
                  <td>{p.a ? p.a.name : <span className="ab-sub">not in A</span>}</td>
                  <td>{p.b ? p.b.name : <span className="ab-sub">not in B</span>}</td>
                  <td className="ab-num">{num(p.a?.loading_max, 1, ' %')}</td>
                  <td className="ab-num">{num(p.b?.loading_max, 1, ' %')}</td>
                  <td className="ab-num">{signed(p.delta_loading_max, 1, ' pp')}</td>
                  <td className="ab-num">{num(p.a?.voltage_min, 3)}</td>
                  <td className="ab-num">{num(p.b?.voltage_min, 3)}</td>
                  <td className="ab-num">{p.a?.overloaded_times ?? '–'}</td>
                  <td className="ab-num">{p.b?.overloaded_times ?? '–'}</td>
                  <td>{p.a && p.b && (
                    <button type="button" className="ab-chip" aria-pressed={chosen} onClick={() => onPair(chosen ? null : p)}>Elements</button>
                  )}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {pair?.a && pair.b && <ElementComparison key={`${pair.a.id}|${pair.b.id}`} a={pair.a.id} b={pair.b.id} />}
    </section>
  );
}

const value = (v: ElementDelta['a'], metric: 'loading' | 'voltage') =>
  Array.isArray(v) ? `${num(v[0], 3)} … ${num(v[1], 3)}` : num(v, metric === 'loading' ? 1 : 3, metric === 'loading' ? ' %' : '');

export function ElementComparison({ a, b }: { a: string; b: string }) {
  const [metric, setMetric] = useState<'loading' | 'voltage'>('loading');
  const { grid, kv, scope } = useGridFilter();  // the evaluation's filters
  const scopeKey = JSON.stringify(scope);
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(PAGE);
  const [result, setResult] = useState<{ key: string; data: ScenarioComparison } | null>(null);
  const [error, setError] = useState('');
  const key = `${metric}|${query}|${limit}|${grid}|${kv}|${scopeKey}`;

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      compare.scenarios(a, b, metric, { limit, offset: 0, q: query.trim() }, { grid, kv, scope }, controller.signal)
        .then((data) => { setResult({ key, data }); setError(''); })
        .catch(() => { if (!controller.signal.aborted) setError('The two scenarios could not be compared.'); });
    }, 200);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [a, b, metric, query, limit, key, grid, kv, scope]);
  const data = result?.key === key ? result.data : result?.data ?? null;
  const loading = metric === 'loading';
  const elementColumns = useMemo<ColumnDef<ElementDelta>[]>(() => [
    { key: 'name', label: 'Element', type: 'text', value: (r) => r.name },
    { key: 'type', label: 'Type', type: 'text', value: (r) => r.type },
    { key: 'grid', label: 'Grid', type: 'text', value: (r) => r.grid },
    { key: 'kv', label: 'kV', type: 'number', value: (r) => r.nominal_kv },
    ...(loading ? [
      { key: 'a', label: 'A', type: 'number', value: (r) => first(r.a) },
      { key: 'b', label: 'B', type: 'number', value: (r) => first(r.b) },
    ] as ColumnDef<ElementDelta>[] : [
      { key: 'a', label: 'A min', type: 'number', value: (r) => first(r.a) },
      { key: 'aMax', label: 'A max', type: 'number', value: (r) => second(r.a) },
      { key: 'b', label: 'B min', type: 'number', value: (r) => first(r.b) },
      { key: 'bMax', label: 'B max', type: 'number', value: (r) => second(r.b) },
    ] as ColumnDef<ElementDelta>[]),
    { key: 'delta', label: 'B − A', type: 'number', value: (r) => r.delta },
    { key: 'state', label: 'State', type: 'text', value: (r) => STATE_LABEL[r.state] ?? r.state },
  ], [loading]);
  // A column filter or sort needs every element, not one page: load them all once.
  const [all, setAll] = useState<{ key: string; rows: ElementDelta[] } | null>(null);
  const allKey = `${metric}|${query}|${grid}|${kv}|${scopeKey}`;
  const table = useColumnFilters(all?.key === allKey ? all.rows : data?.rows ?? [], elementColumns);
  useEffect(() => {
    if (!table.engaged || all?.key === allKey) return;
    const controller = new AbortController();
    (async () => {
      const rows: ElementDelta[] = [];
      for (let offset = 0; ; offset += ALL_PAGE) {
        const page = await compare.scenarios(a, b, metric, { limit: ALL_PAGE, offset, q: query.trim() }, { grid, kv, scope }, controller.signal);
        rows.push(...page.rows);
        if (rows.length >= page.filtered || page.rows.length === 0) break;
      }
      setAll({ key: allKey, rows });
    })().catch(() => { if (!controller.signal.aborted) setError('The two scenarios could not be compared.'); });
    return () => controller.abort();
  }, [table.engaged, all?.key, allKey, a, b, metric, query, grid, kv, scope]);
  const everything = all?.key === allKey;
  const listed = everything ? table.rows.slice(0, limit) : table.rows;
  const listedTotal = everything ? table.rows.length : data?.filtered ?? 0;
  const unit = loading ? ' pp' : ' p.u.';

  const exportCsv = () => {
    if (!data) return;
    const flat = (v: ElementDelta['a']) => (Array.isArray(v) ? v.map((x) => x ?? '').join(' … ') : v);
    downloadText(`compare-${metric}.csv`, toCsv(['Element', 'Type', 'Grid', 'kV', 'A', 'B', 'Change', 'State'],
      (everything ? table.rows : data.rows).map((r) => [r.name, r.type, r.grid, r.nominal_kv, flat(r.a), flat(r.b), r.delta, r.state])));
  };

  return (
    <section className="ab-compare" aria-label="Elements of the two scenarios">
      <div className="ab-dialog__head">
        <h4 className="across-card__title">Elements: {data ? `${data.a.name} (A) against ${data.b.name} (B)` : '…'}</h4>
        <div className="ab-chips">
          {(['loading', 'voltage'] as const).map((m) => (
            <button key={m} type="button" className="ab-chip" aria-pressed={metric === m} onClick={() => { setMetric(m); setLimit(PAGE); }}>
              {m === 'loading' ? 'Loading' : 'Voltage'}
            </button>
          ))}
          <input type="search" className="ab-control" placeholder="Element name …" aria-label="Search elements" value={query}
            onChange={(e) => { setQuery(e.target.value); setLimit(PAGE); }} />
          <button type="button" className="ab-chip" onClick={exportCsv} disabled={!data}>CSV</button>
        </div>
      </div>
      {error && <p role="alert" className="ab-dialog__limits">{error}</p>}
      {!data && !error && <CoffeeLoader size="md" label="Comparing elements …" />}
      {data && (
        <>
          <Checks checks={data.checks} />
          <p className="ab-sub">
            {data.counts.both} of {data.counts.total} elements in both · {data.counts.higher} higher and {data.counts.lower} lower in B
            (more than {data.tolerance}{unit}) · {loading ? 'highest loading in the outage window' : 'lowest … highest voltage in the outage window'}
          </p>
          <FilterStatus table={table} noun="elements" />
          {table.engaged && !everything && <CoffeeLoader size="sm" label="Loading every element for the column filters …" />}
          <div className="ab-compare__scroll">
            <table className="ab-table">
              <thead><tr><FilterTh table={table} column="name" /><FilterTh table={table} column="grid" /><FilterTh table={table} column="kv" className="ab-num" />
                {loading
                  ? <><FilterTh table={table} column="a" className="ab-num" /><FilterTh table={table} column="b" className="ab-num" /></>
                  : <><FilterTh table={table} column="a" className="ab-num">A</FilterTh><FilterTh table={table} column="b" className="ab-num">B</FilterTh></>}
                <FilterTh table={table} column="delta" className="ab-num" /><FilterTh table={table} column="state" /></tr></thead>
              <tbody>
                {listed.map((r) => (
                  <tr key={r.element_id}>
                    <td>{r.name}<span className="ab-sub">{r.type}</span></td>
                    <td>{r.grid}</td>
                    <td className="ab-num">{r.nominal_kv ?? '–'}</td>
                    <td className="ab-num">{value(r.a, metric)}</td>
                    <td className="ab-num">{value(r.b, metric)}</td>
                    <td className="ab-num">{signed(r.delta, loading ? 1 : 3, unit)}</td>
                    <td className="ab-sub">{STATE_LABEL[r.state] ?? r.state}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {listed.length < listedTotal && (
            <button type="button" className="ab-chip" onClick={() => setLimit((l) => l + PAGE)}>
              Show more ({listed.length} of {listedTotal})
            </button>
          )}
        </>
      )}
    </section>
  );
}
