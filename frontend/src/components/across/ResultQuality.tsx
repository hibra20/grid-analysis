import { memo, useMemo, useState } from 'react';
import type { AcrossScenario } from '../../util/across/acrossScenarios';
import { qualityRows, stepUnit, summariseQuality } from '../../util/resultQuality';
import { downloadText, toCsv } from '../../util/csv';
import { filterRows } from '../../util/textFilter';
import TableFilter from '../TableFilter';
import FilterTh, { FilterHead, FilterStatus } from '../table/FilterTh';
import { useColumnFilters } from '../../hooks/useColumnFilters';
import type { ColumnDef } from '../../util/columnFilter';
import type { QualityRow } from '../../util/resultQuality';
import { SectionCard } from './shared';

const count = new Intl.NumberFormat('en-GB');
const share = new Intl.NumberFormat('en-GB', { style: 'percent', minimumFractionDigits: 1, maximumFractionDigits: 2 });
const STAMP = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', dateStyle: 'short', timeStyle: 'short' });
const stamp = (t: number) => `${STAMP.format(new Date(t * 1000))} UTC`;

/**
 * Quality of the results: at how many time steps the load flow of each run converged. A step without a solution
 * (no line or transformer has a value, as the PowerFactory evaluation detects it) has no results; it is neither
 * counted as OK nor as a violation. Steps with single missing series are shown separately.
 */
export default memo(function ResultQuality({ scenarios, codeOf }: { scenarios: AcrossScenario[]; codeOf: (id: string) => string }) {
  const rows = useMemo(() => qualityRows(scenarios, codeOf), [scenarios, codeOf]);
  const summary = useMemo(() => summariseQuality(rows), [rows]);
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState<string | null>(null);
  const searched = useMemo(() => filterRows(rows, query, (r) => [r.code, r.name, r.kind]), [rows, query]);
  const unit = stepUnit(rows.find((r) => r.quality)?.quality?.step_seconds);
  const columns = useMemo<ColumnDef<QualityRow>[]>(() => [
    { key: 'code', label: 'Run', type: 'text', value: (r) => r.code },
    { key: 'name', label: 'Name', type: 'text', value: (r) => r.name },
    { key: 'steps', label: unit, type: 'number', value: (r) => r.quality?.steps },
    { key: 'converged', label: 'converged', type: 'number', value: (r) => r.quality?.converged },
    { key: 'failed', label: 'not converged', type: 'number', value: (r) => r.quality?.not_converged },
    { key: 'share', label: 'converged share %', type: 'number', value: (r) => (r.quality && r.quality.converged !== null && r.quality.steps ? Math.round((r.quality.converged / r.quality.steps) * 10000) / 100 : null) },
    { key: 'missing', label: 'with missing values', type: 'number', value: (r) => r.quality?.steps_with_missing },
    { key: 'expected', label: `expected ${unit}`, type: 'number', value: (r) => r.quality?.expected_steps ?? null },
    { key: 'absent', label: `${unit} without a row`, type: 'number', value: (r) => r.quality?.missing_steps ?? null },
    { key: 'first', label: 'not converged at', type: 'number', value: (r) => r.quality?.not_converged_times[0] ?? null },
  ], [unit]);
  const table = useColumnFilters(searched, columns);
  const listed = table.rows;
  if (!rows.some((r) => r.quality)) {
    return <SectionCard title="Result quality" summary="Load-flow convergence not recorded for these results.">
      <p className="ab-sub">This database has no per-time figures for its runs (older import). Re-import the run to see how many {unit} converged.</p>
    </SectionCard>;
  }
  const statement = summary.tone === 'ok'
    ? `All ${count.format(summary.steps)} ${unit} of ${summary.judged} runs converged.`
    : summary.tone === 'warning'
      ? `${count.format(summary.notConverged)} of ${count.format(summary.steps)} ${unit} did not converge (${share.format(summary.notConverged / summary.steps)}) in ${summary.affectedRuns} of ${summary.judged} runs. These ${unit} have no results; they count neither as OK nor as violation.`
      : 'Convergence cannot be judged: the runs record no line or transformer loading.';
  const exportCsv = () => downloadText('result-quality.csv', toCsv(
    ['Run', 'Name', 'Time steps', 'Converged', 'Not converged', 'Converged share', 'Steps with missing values', 'Expected steps', 'Steps without a row', 'Not converged at (UTC)'],
    listed.map((r) => [r.code, r.name, r.quality?.steps ?? null, r.quality?.converged ?? null, r.quality?.not_converged ?? null,
      r.quality && r.quality.converged !== null && r.quality.steps ? r.quality.converged / r.quality.steps : null,
      r.quality?.steps_with_missing ?? null, r.quality?.expected_steps ?? null, r.quality?.missing_steps ?? null, (r.quality?.not_converged_times ?? []).map((t) => new Date(t * 1000).toISOString()).join(' ')])));
  return (
    <SectionCard
      title="Result quality · load-flow convergence"
      summary={summary.tone === 'ok' ? `${count.format(summary.converged)} / ${count.format(summary.steps)} ${unit} converged`
        : summary.tone === 'warning' ? `${count.format(summary.notConverged)} ${unit} not converged` : 'not judgeable'}
      hint="Convergence comes from PowerFactory's own flag of each time step (b:noconv). The values of a step that did not converge are missing, not zero. Steps with missing values: single series without a valid value; a busbar without voltage is a result of its own and not counted here. Expected steps come from the study period on the grid of the run; a step without a row makes the result incomplete (no positive verdict). n-1: study times requested against calculated, unreadable cells and the recording limits (cells inside them are not recorded)."
      actions={<>
        <TableFilter value={query} onChange={setQuery} label="Filter runs" placeholder="Filter runs" shown={listed.length} total={rows.length} />
        <FilterStatus table={table} noun="runs" />
        <button type="button" className="ab-chip" onClick={exportCsv}>CSV</button>
      </>}
    >
      <p className="ab-progress" role={summary.tone === 'warning' ? 'alert' : 'status'} data-tone={summary.tone === 'warning' ? 'failed' : undefined}>{statement}</p>
      <div className="ab-scroll">
        <table className="ab-table" aria-label="Convergence per run">
          <thead><tr>
            <FilterTh table={table} column="code" /><FilterTh table={table} column="name" /><FilterTh table={table} column="steps" className="ab-num" />
            <FilterTh table={table} column="converged" className="ab-num" /><FilterTh table={table} column="failed" className="ab-num" />
            <FilterTh table={table} column="share" /><FilterTh table={table} column="missing" className="ab-num" />
            <FilterTh table={table} column="expected" className="ab-num" /><FilterTh table={table} column="absent" className="ab-num" />
            <th scope="col"><FilterHead table={table} column="first" format={(v) => stamp(Number(v))} /></th>
          </tr></thead>
          <tbody>
            {listed.map((r) => {
              const q = r.quality;
              const ratio = q && q.converged !== null && q.steps ? q.converged / q.steps : null;
              const times = q?.not_converged_times ?? [];
              return (
                <tr key={r.key}>
                  <td><span className="ab-code">{r.code}</span></td>
                  <td>{r.name}</td>
                  <td className="ab-num">{q ? count.format(q.steps) : '–'}</td>
                  <td className="ab-num">{q?.converged == null ? '–' : count.format(q.converged)}</td>
                  <td className="ab-num" style={q?.not_converged ? { color: 'var(--ab-severe)', fontWeight: 600 } : undefined}>
                    {q?.not_converged == null ? (q ? 'not judgeable' : 'not recorded') : count.format(q.not_converged)}</td>
                  <td>{ratio === null ? '–' : <span className="inline-flex items-center gap-2">
                    <span aria-hidden style={{ display: 'inline-block', width: 80, height: 6, borderRadius: 3, background: 'var(--grid-border)' }}>
                      <span style={{ display: 'block', width: `${ratio * 100}%`, height: '100%', borderRadius: 3, background: ratio < 1 ? 'var(--ab-severe)' : 'var(--ab-ok, #008a45)' }} />
                    </span>{share.format(ratio)}</span>}</td>
                  <td className="ab-num">{q ? count.format(q.steps_with_missing) : '–'}</td>
                  <td className="ab-num" title={q?.expected_from ? `expected from the ${q.expected_from}` : undefined}>{q?.expected_steps === undefined ? '–' : count.format(q.expected_steps)}</td>
                  <td className="ab-num" style={q?.missing_steps ? { color: 'var(--ab-severe)', fontWeight: 600 } : undefined}
                    title={q?.missing_steps ? `before the first row ${q.missing_before ?? 0}, between rows ${q.missing_inside ?? 0}, after the last row ${q.missing_after ?? 0}` : undefined}>
                    {q?.missing_steps === undefined ? '–' : count.format(q.missing_steps)}</td>
                  <td>{times.length === 0 ? '–' : <>
                    {stamp(times[0])}{times.length > 1 && <> <button type="button" className="ab-chip" aria-expanded={open === r.key}
                      onClick={() => setOpen(open === r.key ? null : r.key)}>{open === r.key ? 'hide' : `+${count.format(times.length - 1)} more`}</button></>}
                    {open === r.key && <div className="ab-sub" style={{ maxHeight: 180, overflow: 'auto' }}>{times.map(stamp).join(' · ')}</div>}
                  </>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {listed.length === 0 && <div className="ab-empty">No run matches the filter.</div>}
      </div>
      {scenarios.some((s) => s.n1_quality && Object.keys(s.n1_quality).length > 0) && (
        <div className="ab-scroll mt-3">
          <table className="ab-table" aria-label="n-1 coverage per scenario">
            <thead><tr>
              <th>Scenario</th><th>Sweep</th><th>Status</th><th className="ab-num">Study times calculated</th>
              <th className="ab-num">missing</th><th className="ab-num">Load flows without a solution</th><th className="ab-num">Unreadable cells</th><th>Recording limit (loading / voltage)</th>
            </tr></thead>
            <tbody>{scenarios.flatMap((s) => (["n-1", "(n-1)'"] as const).map((kind) => {
              const n1 = s.n1_quality?.[kind];
              if (!n1) return null;
              const failed = n1.not_converged_loadflows;
              const incomplete = n1.missing > 0 || n1.unreadable_cells > 0;
              return <tr key={`${s.id}|${kind}`}>
                <td><span className="ab-code">{codeOf(s.id)}</span> {s.name}</td><td>{kind}</td>
                <td title={n1.reason ?? undefined}>{n1.status ?? '–'}</td>
                <td className="ab-num" title={n1.method ? `method ${n1.method}` : undefined}>{count.format(n1.calculated)} / {count.format(n1.requested)}{n1.left_out ? ` (${count.format(n1.left_out)} left out by the method)` : ''}</td>
                <td className="ab-num" style={incomplete ? { color: 'var(--ab-severe)', fontWeight: 600 } : undefined}>{count.format(n1.missing)}</td>
                <td className="ab-num" style={failed ? { color: 'var(--ab-severe)', fontWeight: 600 } : undefined}>{failed == null ? 'not recorded'
                  : `${count.format(failed)}${n1.calculated_loadflows ? ` / ${count.format(n1.calculated_loadflows)}` : ''}`}</td>
                <td className="ab-num">{count.format(n1.unreadable_cells)}</td>
                <td>{n1.recording_limits ? `${(n1.recording_limits.loading ?? []).join(', ') || '–'} % / ${(n1.recording_limits.voltage ?? []).join(' – ') || '–'} p.u.` : 'not recorded'}</td>
              </tr>;
            }))}</tbody>
          </table>
        </div>
      )}
    </SectionCard>
  );
});
