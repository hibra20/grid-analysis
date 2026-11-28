import { memo, useEffect, useMemo, useState } from 'react';
import api from '../../api/client';
import { downloadText, toCsv } from '../../util/csv';
import CoffeeLoader from '../ui/CoffeeLoader';

export interface BreakdownQuery {
  metric: 'loading' | 'voltage';
  view: 'full' | 'excess' | 'low' | 'high';
  lower: number | null;
  upper: number | null;
  /** What the table lists, e.g. "Loading (100, 110] %" or "Loading above 100 %". */
  title: string;
}

interface BreakdownSeries { id: string; name: string }
interface BreakdownElement { id: string; name: string; grid: string; nominal_kv: number | null; series: Record<string, { hours: number; max: number; min: number }> }
interface Breakdown { series: BreakdownSeries[]; elements: BreakdownElement[] }

const fmt = (value: number, digits = 1) => value.toLocaleString('en-GB', { maximumFractionDigits: digits });

/**
 * The elements behind one class or threshold of the distribution (GET /across-scenarios/distribution/elements): per
 * element its id, name, grid and voltage level and, for REF and every scenario, the hours in the class and the highest
 * value there. Elements that appear in several scenarios show how the cases act together; the hours sum to the bar or
 * curve point the table was opened from.
 */
export default memo(function ElementBreakdown({ query, base, onClose }: {
  query: BreakdownQuery; base: Record<string, unknown>; onClose: () => void;
}) {
  const params = useMemo(() => ({ ...base, metric: query.metric, view: query.view,
    ...(query.lower === null ? {} : { lower: query.lower }), ...(query.upper === null ? {} : { upper: query.upper }) }), [base, query]);
  const key = JSON.stringify(params);
  const [result, setResult] = useState<{ key: string; data: Breakdown | null } | null>(null);
  const [search, setSearch] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    api.get<Breakdown>('/across-scenarios/distribution/elements', { params, signal: controller.signal, paramsSerializer: { indexes: null } })
      .then(({ data }) => setResult({ key, data }))
      .catch((error: { name?: string }) => { if (error.name !== 'CanceledError') setResult({ key, data: null }); });
    return () => controller.abort();
  }, [key, params]);
  const data = result?.key === key ? result.data : null;
  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return (data?.elements ?? []).filter((e) => !needle || e.name.toLowerCase().includes(needle) || e.id.toLowerCase().includes(needle) || e.grid.toLowerCase().includes(needle));
  }, [data, search]);
  const unit = query.metric === 'loading' ? '%' : 'p.u.';
  const exportCsv = () => data && downloadText('elements.csv', toCsv(
    ['Element ID', 'Element', 'Grid', 'Nominal kV', 'Scenarios', ...data.series.flatMap((s) => [`${s.name} hours`, `${s.name} max ${unit}`])],
    rows.map((e) => [e.id, e.name, e.grid, e.nominal_kv, Object.keys(e.series).length,
      ...data.series.flatMap((s) => [e.series[s.id]?.hours ?? null, e.series[s.id]?.max ?? null])]),
  ));
  return (
    <section className="ab-sm__detail" aria-live="polite">
      <header>
        <strong>{query.title}{data ? ` · ${data.elements.length} elements` : ''}</strong>
        <span className="flex gap-2">
          <input className="ab-control" placeholder="Search name, ID or grid" value={search} onChange={(event) => setSearch(event.target.value)} />
          <button type="button" className="ab-chip" onClick={exportCsv} disabled={!data}>CSV</button>
          <button type="button" className="ab-chip" onClick={onClose}>Close</button>
        </span>
      </header>
      {!result || result.key !== key ? <CoffeeLoader label="Loading the elements …" />
        : !data ? <p role="alert">The elements could not be loaded.</p>
          : data.elements.length === 0 ? <p className="ab-sub">No element in this class.</p> : (
            <div className="ab-scroll" style={{ maxHeight: 420 }}>
              <table className="ab-table">
                <thead><tr>
                  <th>Element</th><th>ID</th><th>Grid</th><th>kV</th><th title="In how many results (REF and scenarios) the element lies in this class">Results</th>
                  {data.series.map((s) => <th key={s.id} title={s.name}>{s.name}<br /><span className="ab-sub">h · max {unit}</span></th>)}
                </tr></thead>
                <tbody>{rows.map((e) => (
                  <tr key={e.id}>
                    <th scope="row">{e.name}</th><td className="ab-sub" title={e.id}>{e.id.length > 14 ? `${e.id.slice(0, 12)}…` : e.id}</td><td>{e.grid || '–'}</td>
                    <td className="ab-num">{e.nominal_kv ?? '–'}</td><td className="ab-num">{Object.keys(e.series).length}</td>
                    {data.series.map((s) => {
                      const cell = e.series[s.id];
                      return <td key={s.id} className="ab-num">{cell ? `${fmt(cell.hours)} h · ${fmt(cell.max, query.metric === 'loading' ? 1 : 3)}` : '–'}</td>;
                    })}
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
    </section>
  );
});
