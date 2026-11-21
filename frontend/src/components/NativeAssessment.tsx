import { useDeferredValue, useEffect, useMemo, useState } from 'react';
import { gridlens, type NativeAssessment as Assessment, type NativeCase, type NativeResult, type SourceEvaluation } from '../api/gridlens';
import { useAnalysis, UNASSIGNED } from '../hooks/useAnalysis';
import { SectionCard } from './across/shared';
import TableFilter from './TableFilter';
import FilterTh, { FilterStatus } from './table/FilterTh';
import { useColumnFilters } from '../hooks/useColumnFilters';
import type { ColumnDef } from '../util/columnFilter';

type Extreme = Awaited<ReturnType<typeof gridlens.extremes>>['rows'][number];
const EXTREME_COLUMNS: ColumnDef<Extreme>[] = [
  { key: 'name', label: 'Equipment', type: 'text', value: (r) => r.name },
  { key: 'variable', label: 'Quantity', type: 'text', value: (r) => `${r.variable} (${r.unit})` },
  { key: 'low', label: 'Minimum', type: 'number', value: (r) => r.low },
  { key: 'high', label: 'Maximum', type: 'number', value: (r) => r.high },
  { key: 'lower', label: 'Lower limit', type: 'number', value: (r) => r.lower },
  { key: 'upper', label: 'Upper limit', type: 'number', value: (r) => r.upper },
  { key: 'times', label: 'Study times outside limits', type: 'number', value: (r) => r.violation_times },
];
/** Rows per request when every extreme is loaded for the column filters (the server's largest page). */
const ALL_PAGE = 1000;
import { filterRows } from '../util/textFilter';

type Detail = Assessment & { cases: NativeCase[]; results: NativeResult[]; evaluations: Record<string, SourceEvaluation> };

function SweepExtremes({ result }: { result: NativeResult }) {
  // Loaded when opened: a calculation has one sweep per case and kind, and the page should not wait for all of them.
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(0);
  const [query, setQuery] = useState('');
  const filter = useDeferredValue(query);
  const [data, setData] = useState<Awaited<ReturnType<typeof gridlens.extremes>> | null>(null);
  const [error, setError] = useState('');
  const [all, setAll] = useState<{ key: string; rows: Extreme[] } | null>(null);
  const table = useColumnFilters(all?.key === `${result.id}|${filter}` ? all.rows : data?.rows ?? [], EXTREME_COLUMNS);
  const allKey = `${result.id}|${filter}`;
  // A column filter or sort needs every quantity, not one page: load them all once, page by page.
  useEffect(() => {
    if (!table.engaged || all?.key === allKey) return;
    const controller = new AbortController();
    (async () => {
      const rows: Extreme[] = [];
      for (let offset = 0; ; offset += ALL_PAGE) {
        const page = await gridlens.extremes(result.id, offset, controller.signal, filter, ALL_PAGE);
        rows.push(...page.rows);
        if (rows.length >= page.total || page.rows.length === 0) break;
      }
      setAll({ key: allKey, rows });
    })().catch(() => { if (!controller.signal.aborted) setError('Could not load contingency extremes.'); });
    return () => controller.abort();
  }, [table.engaged, all?.key, allKey, result.id, filter]);
  const everything = all?.key === allKey;
  const pageRows = everything ? table.rows.slice(page * 50, page * 50 + 50) : table.rows;
  const total = everything ? table.rows.length : data?.total ?? 0;
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    // The server filters before paging, so pages and the total cover every matching quantity.
    gridlens.extremes(result.id, page * 50, controller.signal, filter).then(setData).catch(() => {
      if (!controller.signal.aborted) setError('Could not load contingency extremes.');
    });
    return () => controller.abort();
  }, [open, result.id, page, filter]);
  return <details className="ab-sub" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
    <summary>{result.kind} · {result.status}{result.reason ? ` · ${result.reason}` : ''} · contingency extremes</summary>
    {Number(result.metadata.unresolved_rows) > 0 && <p role="alert">
      {Number(result.metadata.unresolved_rows)} rows could not be assigned to a contingency. The result is incomplete.
      {' '}<a href={`/api/simulation/gridlens/results/${encodeURIComponent(result.id)}/unresolved-rows`} target="_blank" rel="noreferrer">Inspect retained rows and diagnostics</a>
    </p>}
    {!open ? null : error ? <p role="alert">{error}</p> : !data ? <p role="status">Loading extremes …</p> : <>
      <TableFilter value={query} onChange={(value) => { setQuery(value); setPage(0); }} label="Filter contingency extremes"
        placeholder="Filter equipment, quantity" />
      <FilterStatus table={table} noun="quantities" />
      {table.engaged && !everything && <p role="status">Loading every quantity for the column filters …</p>}
      <p>{total} {filter.trim() || table.active ? 'matching ' : ''}quantities with explicit extremes · ranked by limit exceedance. {total === 0 && !filter.trim() && !table.active && 'No explicit extremes available. Check the recording limits and import status; sparse code-3 cells have no stored numeric value.'}</p>
      <div className="overflow-x-auto"><table className="ab-table"><thead><tr>
        {EXTREME_COLUMNS.map((c) => <FilterTh key={c.key} table={table} column={c.key} />)}
      </tr></thead><tbody>{pageRows.map((row, index) => <tr key={index}>
        <td>{row.name}</td><td>{row.variable} ({row.unit})</td><td>{row.low ?? '–'}</td><td>{row.high ?? '–'}</td>
        <td>{row.lower ?? '–'}</td><td>{row.upper ?? '–'}</td><td>{row.violation_times}</td>
      </tr>)}</tbody></table></div>
      <div className="ab-chips"><button type="button" className="ab-chip" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
        <span>Page {page + 1} / {Math.max(1, Math.ceil(total / 50))}</span>
        <button type="button" className="ab-chip" disabled={(page + 1) * 50 >= total} onClick={() => setPage(page + 1)}>Next</button></div>
    </>}
  </details>;
}

type Episode = NonNullable<SourceEvaluation['episodes']>[number];
const EPISODE_COLUMNS: ColumnDef<Episode>[] = [
  { key: 'element', label: 'Equipment', type: 'text', value: (e) => e.element_name },
  { key: 'location', label: 'Location', type: 'text', value: (e) => e.location_text },
  { key: 'criterion', label: 'Finding', type: 'text', value: (e) => e.criterion },
  { key: 'start', label: 'Start', type: 'text', value: (e) => e.start_text },
  { key: 'end', label: 'End', type: 'text', value: (e) => e.end_text },
  { key: 'peak', label: 'Peak', type: 'text', value: (e) => e.peak_text },
  { key: 'status', label: 'Status', type: 'text', value: (e) => e.status },
];

function EpisodesTable({ episodes, total }: { episodes: Episode[]; total: number }) {
  const [query, setQuery] = useState('');
  const filter = useDeferredValue(query);
  const searched = useMemo(() => filterRows(episodes, filter, (e) => [e.element_name, e.location_text, e.criterion, e.status]), [episodes, filter]);
  const table = useColumnFilters(searched, EPISODE_COLUMNS);
  const rows = table.rows;
  return <details><summary>{episodes.length} of {total} n-0 violation episodes</summary>
    <TableFilter value={query} onChange={setQuery} label="Filter violation episodes" placeholder="Filter equipment, finding"
      shown={rows.length} total={episodes.length} /> <FilterStatus table={table} noun="episodes" />
    <div className="overflow-x-auto"><table className="ab-table"><thead><tr>
      {EPISODE_COLUMNS.map((c) => <FilterTh key={c.key} table={table} column={c.key} />)}
    </tr></thead><tbody>{rows.map((episode, index) => <tr key={index}>
      <td>{episode.element_name}</td><td>{episode.location_text}</td><td>{episode.criterion}</td>
      <td>{episode.start_text}</td><td>{episode.end_text}</td><td>{episode.peak_text}</td><td>{episode.status}</td>
    </tr>)}</tbody></table></div></details>;
}

/** Original source judgments cover the saved run and its network scope, independent of browser limits. */
export default function NativeAssessment({ refreshKey }: { refreshKey: number }) {
  const { analysis } = useAnalysis();
  const [state, setState] = useState<{ scope: string | null; detail: Detail | null; error: string } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const id = analysis ?? (await gridlens.sweeps(null, controller.signal)).analysis;
        const detail = id && id !== UNASSIGNED ? await gridlens.assessment(id, controller.signal) : null;
        if (controller.signal.aborted) return;
        setState({ scope: analysis, detail, error: '' });
        if (detail && (['importing', 'evaluating'].includes(detail.status) || Object.values(detail.evaluations).some((e) => e.status === 'pending'))) {
          timer = setTimeout(load, 3000);
        }
      } catch {
        if (!controller.signal.aborted) setState({ scope: analysis, detail: null, error: 'Could not load the source assessment.' });
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [analysis, refreshKey]);
  if (!state || state.scope !== analysis) return <p role="status">Loading source assessment …</p>;
  if (state.error) return <p role="alert">{state.error}</p>;
  const detail = state.detail;
  if (!detail) return null;
  const sweeps = detail.results.filter((r) => r.kind !== 'QDS');
  const requested = Array.isArray(detail.configuration.assessments) && detail.configuration.assessments.some((a) => a === 'n-1');
  return <SectionCard title={`${detail.name} · PowerFactory results ${detail.engine_version}`} summary="Calculated and exported by PowerFactory; every evaluation is done by this dashboard">
    <a className="ab-chip" href={`/api/simulation/gridlens/assessments/${encodeURIComponent(detail.id)}`} download={`assessment-${detail.id}.json`}>Download stored results (JSON)</a>
    <p className="ab-sub">Stored contingency results: {sweeps.filter((r) => r.kind === 'n-1').length} n-1 · {sweeps.filter((r) => r.kind === "(n-1)'").length} (n-1)'</p>
    {sweeps.length === 0 && <p role="status">{detail.status === 'importing' ? 'n-1 results have not been imported yet.'
      : requested ? 'n-1 was requested, but no native n-1 results were stored. Reimport the kept run from PowerFactory Results.'
        : 'No n-1 results were imported for this calculation. Select a calculation with n-1 results or calculate and import n-1 in PowerFactory.'}</p>}
    <p className="ab-sub">PowerFactory only calculates and exports its results to the database; the verdicts, key figures and charts of this dashboard are evaluated here with the limits of the Limits dialog.</p>
    {[...(detail.evaluations.REF ? [{ case_id: 'REF', name: 'Reference' }] : []), ...detail.cases].map((item) => {
      const evaluation = detail.evaluations[item.case_id];
      if ((!evaluation || evaluation.status === 'not_evaluated') && !sweeps.some((r) => r.case_id === item.case_id)) return null;
      return <article key={item.case_id} className="grid gap-2 my-3">
        <h4>{item.case_id} · {item.name}</h4>
        {!evaluation || evaluation.status === 'not_evaluated' ? null : <>
          <p>{evaluation.status === 'pending' ? 'Original assessment is being evaluated …' : evaluation.status}
            {evaluation.reason ? ` · ${evaluation.reason}` : ''}</p>
          <p>n-0: <strong>{item.case_id === 'REF' ? 'Baseline' : evaluation.n0?.assessment ?? 'Not evaluated'}</strong></p>
          {evaluation.n1 && (evaluation.n1.status || evaluation.n1.summary) && <p>{evaluation.n1.kind ?? 'n-1'}: <strong>{evaluation.n1.summary ?? evaluation.n1.status}</strong>
            {evaluation.n1.reason ? ` · ${evaluation.n1.reason}` : ''}</p>}
          {!!evaluation.episodes?.length && <EpisodesTable episodes={evaluation.episodes} total={evaluation.episodes_total ?? evaluation.episodes.length} />}
        </>}
        {detail.results.filter((r) => r.case_id === item.case_id && r.kind !== 'QDS').map((result) => <SweepExtremes key={result.id} result={result} />)}
      </article>;
    })}
  </SectionCard>;
}
