import { memo, useMemo, useState, type CSSProperties, type ReactNode } from 'react';
import type { AcrossScenario } from '../../util/across/acrossScenarios';
import { downloadText, toCsv } from '../../util/csv';
import { filterRows } from '../../util/textFilter';
import TableFilter from '../TableFilter';
import FilterTh, { FilterHead, FilterStatus } from '../table/FilterTh';
import { useColumnFilters } from '../../hooks/useColumnFilters';
import type { ColumnDef } from '../../util/columnFilter';
import { SectionCard } from './shared';
import { setTimeRange, useTimeRange } from '../../hooks/useTimeRange';
import { WHOLE_PERIOD } from '../../util/timeRange';
import { caseDescription } from '../../util/across/caseDescription';
import { scenarioConvergence, stepUnit } from '../../util/resultQuality';

const DAY = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', day: '2-digit', month: '2-digit' });
const STAMP = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', dateStyle: 'short', timeStyle: 'short' });
const stamp = (t: number | null) => (t === null ? '–' : STAMP.format(new Date(t * 1000)));
const iso = (t: number | null) => (t === null ? null : new Date(t * 1000).toISOString());
const duration = (start: number | null, end: number | null) => {
  if (start === null || end === null || end < start) return '–';
  const hours = (end - start + 1) / 3600;
  return hours >= 48 ? `${(hours / 24).toLocaleString('en-GB', { maximumFractionDigits: 1 })} days` : `${hours.toLocaleString('en-GB', { maximumFractionDigits: 1 })} h`;
};
const STATUS: Record<string, string> = {
  completed: 'calculated', incomplete: 'calculated, values missing', not_converged: 'not converged', failed: 'failed',
};
const statusText = (s: AcrossScenario) => STATUS[s.status ?? 'completed'] ?? s.status;
const count = new Intl.NumberFormat('en-GB');
const percent = (value: number) => `${value.toLocaleString('en-GB', { maximumFractionDigits: 1 })} %`;

/** Share of the case run that the load flow solved, as a bar; the calculation status only when it says more. */
function Convergence({ scenario }: { scenario: AcrossScenario }) {
  const result = scenarioConvergence(scenario.quality);
  const note = (scenario.status ?? 'completed') === 'completed' ? null : statusText(scenario);
  if (!result) return <span className="ab-sub">{note ?? 'not recorded'}</span>;
  const unit = stepUnit(scenario.quality?.OUTAGE?.step_seconds);
  const color = result.percent < 100 ? 'var(--ab-severe)' : 'var(--ab-ok, #008a45)';
  return (
    <span title={`${count.format(result.converged)} of ${count.format(result.expected)} ${unit} converged`
      + (result.missing ? `; ${count.format(result.missing)} without results` : '')}>
      <span className="flex items-center gap-2">
        <span aria-hidden style={{ flex: 1, height: 6, borderRadius: 3, overflow: 'hidden', background: 'var(--grid-border)' }}>
          <span style={{ display: 'block', width: `${result.percent}%`, height: '100%', background: color }} />
        </span>
        <span className="font-semibold tabular-nums" style={result.percent < 100 ? { color } : undefined}>{percent(result.percent)}</span>
      </span>
      {result.reference !== null && <span className="ab-sub block">reference run {percent(result.reference)}</span>}
      {note && <span className="ab-sub block">{note}</span>}
    </span>
  );
}

/**
 * Scenario information only: what each scenario switches off, when and for how long, and whether its runs were
 * calculated. Verdicts, loadings and criticality belong to the assessment, not here.
 */
export default memo(function ScenarioInfo({ scenarios, codeOf, selectedId, onSelect, periodHours, period, context }: {
  scenarios: AcrossScenario[];
  codeOf: (id: string) => string;
  selectedId: string | null;
  onSelect: (id: string) => void;
  periodHours: number;
  period: [number, number] | null | undefined;
  /** Small calculation-context strip shown above the table (model, study case, source), so both live in one card. */
  context?: ReactNode;
}) {
  const [query, setQuery] = useState('');
  const range = useTimeRange();
  const searched = useMemo(() => filterRows(scenarios, query, (s) => [codeOf(s.id), s.name, s.description, statusText(s),
    ...s.outages.flatMap((o) => [o.name, o.equipment_name])]), [scenarios, query, codeOf]);
  const columns = useMemo<ColumnDef<AcrossScenario>[]>(() => [
    { key: 'scenario', label: 'Scenario', type: 'text', value: (s) => `${codeOf(s.id)} ${s.name}` },
    { key: 'convergence', label: 'Convergence %', type: 'number', value: (s) => scenarioConvergence(s.quality)?.percent ?? null },
    { key: 'equipment', label: 'Switched off', type: 'text', value: (s) => [...new Set(s.outages.map((o) => o.equipment_name ?? o.name))].join(', ') },
    { key: 'start', label: 'Start (UTC)', type: 'number', value: (s) => (s.outages.length ? Math.min(...s.outages.map((o) => o.start ?? Infinity)) : null) },
    { key: 'end', label: 'End (UTC)', type: 'number', value: (s) => (s.outages.length ? Math.max(...s.outages.map((o) => o.end ?? -Infinity)) : null) },
    { key: 'hours', label: 'Duration h', type: 'number', value: (s) => s.outages.reduce((n, o) => n + (o.start !== null && o.end !== null ? (o.end - o.start + 1) / 3600 : 0), 0) || null },
  ], [codeOf]);
  const table = useColumnFilters(searched, columns);
  const rows = table.rows;
  const axis = useMemo(() => {
    const windows = scenarios.flatMap((s) => s.outages).filter((o) => o.start !== null && o.end !== null) as { start: number; end: number }[];
    // Always the whole study period, never the chosen time range of the evaluation: the windows keep their place when
    // a range is set. The period of the index, else the first and last time step of the runs, else the windows.
    const runs = scenarios.flatMap((s) => [s.quality?.REF, s.quality?.OUTAGE]).filter((q) => q && q.steps > 0);
    const known = period && period[0] != null && period[1] != null ? [period[0], period[1]] as const
      : runs.length ? [Math.min(...runs.map((q) => q!.first)), Math.max(...runs.map((q) => q!.last + (q!.step_seconds ?? 0)))] as const
        : null;
    const start = known ? known[0] : windows.length ? Math.min(...windows.map((o) => o.start)) : 0;
    const seconds = known ? known[1] - known[0] : periodHours > 0 ? periodHours * 3600
      : windows.length ? Math.max(...windows.map((o) => o.end)) - start : 0;
    const days = Math.max(1, Math.round(seconds / 86400));
    const every = Math.max(1, Math.ceil(days / 4));
    return { start, seconds, ticks: Array.from({ length: Math.floor(days / every) + 1 }, (_, i) => i * every).filter((d) => d < days || d === 0) };
  }, [scenarios, period, periodHours]);
  const pos = (t: number) => Math.min(Math.max(((t - axis.start) / axis.seconds) * 100, 0), 100);
  const current = scenarios.find((s) => s.id === selectedId) ?? scenarios[0];
  const exportCsv = () => downloadText('scenarios.csv', toCsv(
    ['Scenario', 'Name', 'Outage', 'Equipment', 'Start (UTC)', 'End (UTC)', 'Calculation', 'Convergence %'],
    rows.flatMap((s) => (s.outages.length ? s.outages : [null]).map((o) => [codeOf(s.id), s.name, o?.name ?? null, o?.equipment_name ?? null,
      iso(o?.start ?? null), iso(o?.end ?? null), statusText(s) ?? null, scenarioConvergence(s.quality)?.percent ?? null]))));
  return (
    <SectionCard
      title="Scenario overview"
      summary={`${scenarios.length} scenarios · what is switched off, when and for how long`}
      hint="Information only: the planned outages of each scenario and how much of its calculation converged (share of the study period with a load-flow solution in the run with the outages). The assessment of the results is in the Assessment section."
      actions={<>
        <TableFilter value={query} onChange={setQuery} label="Filter scenarios" placeholder="Filter scenario, equipment" shown={rows.length} total={scenarios.length} />
        <FilterStatus table={table} noun="scenarios" />
        <button type="button" className="ab-chip" onClick={exportCsv}>CSV</button>
      </>}
    >
      {context}
      <div className="ab-scroll ab-table-wide">
        <table className="ab-table ab-scenario-table" aria-label="Scenarios and their outages">
          <colgroup><col style={{ width: '24%' }} /><col style={{ width: '15%' }} /><col style={{ width: '15%' }} /><col style={{ width: '26%' }} /><col style={{ width: '20%' }} /></colgroup>
          <thead><tr>
            <FilterTh table={table} column="scenario" />
            <FilterTh table={table} column="convergence" />
            <FilterTh table={table} column="equipment" />
            <th scope="col"><span className="block mb-2"><FilterHead table={table} column="start" format={(v) => stamp(Number(v))}>Outage window (UTC)</FilterHead></span><div className="ab-axis">
              {axis.seconds > 0 && axis.ticks.map((d) => <span key={d} style={{ left: `${((d * 86400) / axis.seconds) * 100}%` }}>{DAY.format(new Date((axis.start + d * 86400) * 1000))}</span>)}
            </div></th>
            <th scope="col"><span className="inline-flex flex-wrap gap-1">
              <FilterHead table={table} column="end" format={(v) => stamp(Number(v))}>From – to</FilterHead>
              <FilterHead table={table} column="hours">· duration</FilterHead></span></th>
          </tr></thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id} aria-selected={s.id === current?.id}>
                <td><button type="button" className="ab-scenario-select" aria-pressed={s.id === current?.id} onClick={() => onSelect(s.id)}>
                  <span className="ab-ov__title"><span className="ab-code">{codeOf(s.id)}</span><span>{s.name}</span></span>
                  {(() => {
                    const note = caseDescription(s.description);
                    return note && <span className="ab-sub mt-0.5 truncate" title={note.full}>{note.short}</span>;
                  })()}</button></td>
                <td><Convergence scenario={s} /></td>
                <td><span className="ab-ov__contents">
                  {s.outages.length === 0 && <span className="ab-sub">no outage saved</span>}
                  {[...new Set(s.outages.map((o) => o.equipment_name ?? o.name))].map((name) => <span key={name} className="ab-tag">{name}</span>)}
                </span></td>
                <td><span className="ab-timeline" style={{ '--day': axis.seconds > 0 ? `${(86400 / axis.seconds) * 100}%` : '100%', '--c': 'var(--grid-primary)' } as CSSProperties} role="img"
                  aria-label={`Outage window ${s.outages.map((o) => `${o.equipment_name ?? o.name}: ${stamp(o.start)} to ${stamp(o.end)}`).join('; ')}`}>
                  {axis.seconds > 0 && s.outages.map((o) => o.start === null || o.end === null ? null : (
                    <span key={o.id} className="ab-timeline__win" style={{ left: `${pos(o.start)}%`, width: `${Math.max(pos(o.end) - pos(o.start), 0)}%` }}
                      title={`${o.equipment_name ?? o.name}\n${stamp(o.start)} – ${stamp(o.end)}`} />
                  ))}
                </span></td>
                <td>{s.outages.map((o) => <div key={o.id}>{stamp(o.start)} – {stamp(o.end)} <span className="ab-sub">· {duration(o.start, o.end)}</span>
                  {o.start !== null && o.end !== null && (() => {
                    const active = range.from === o.start && range.to === o.end;
                    return (
                      <button type="button" className="ab-chip ml-1" aria-pressed={active}
                        title={active ? 'The whole evaluation covers this window; click to evaluate the whole period again'
                          : 'Evaluate only this outage window: sets the time range of the whole evaluation (as the filter in the header)'}
                        onClick={() => setTimeRange(active ? WHOLE_PERIOD : { from: o.start, to: o.end })}>
                        {active ? 'Time range ✓' : 'Use as time range'}</button>
                    );
                  })()}</div>)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <div className="ab-empty">No scenario matches the filter.</div>}
      </div>
      {current && (current.outages.length > 0 || caseDescription(current.description)) && (
        <div className="mt-3">
          <h4 className="across-card__title">{codeOf(current.id)} · {current.name} · planned outages</h4>
          {(() => {
            const note = caseDescription(current.description);
            if (!note) return null;
            // A long or multi-line text folds out; a short one is shown as it is.
            return note.truncated
              ? <details className="mb-2 text-xs"><summary className="cursor-pointer text-[var(--grid-muted)]" title={note.full}>Case description · {note.short}</summary>
                <p className="mt-1 whitespace-pre-line break-words">{note.full}</p></details>
              : <p className="mb-2 text-xs text-[var(--grid-muted)]"><span className="font-semibold">Case description</span> · {note.full}</p>;
          })()}
          {current.outages.length > 0 && <div className="ab-scroll">
            <table className="ab-table" aria-label="Outages of the chosen scenario">
              <thead><tr><th scope="col">Outage</th><th scope="col">Equipment</th><th scope="col">Start (UTC)</th><th scope="col">End (UTC)</th><th scope="col">Duration</th></tr></thead>
              <tbody>{current.outages.map((o) => (
                <tr key={o.id}><td>{o.name}</td><td>{o.equipment_name ?? '–'}</td><td>{stamp(o.start)}</td><td>{stamp(o.end)}</td><td>{duration(o.start, o.end)}</td></tr>
              ))}</tbody>
            </table>
          </div>}
        </div>
      )}
    </SectionCard>
  );
});
