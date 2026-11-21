import { memo, useDeferredValue, useMemo, useState } from 'react';
import { ANALYSIS, BAND_ORDER, LOADING_BANDS, bandOf } from '../../config/loadingBands';
import {
  compareScenarioCriticality,
  fmtHours,
  fmtPct,
  fmtLodf,
  fmtPp,
  fmtShare,
  type ScenarioStats,
  SUMMARY_IDS,
} from '../../util/acrossScenarios';
import { compareVerdict, type Assessment } from '../../util/outageAssessment';
import { BandLegend, ScenarioTag, SectionCard } from './shared';
import VerdictBadge from './VerdictBadge';
import TableFilter from '../TableFilter';
import FilterTh, { FilterHead, FilterStatus } from '../table/FilterTh';
import { useColumnFilters } from '../../hooks/useColumnFilters';
import type { ColumnDef } from '../../util/columnFilter';
import { VERDICTS } from '../../config/assessment';
import { filterRows } from '../../util/textFilter';

interface Props {
  scenarios: ScenarioStats[];
  assessments: Map<string, Assessment>;
  selectedId: string | null;
  onSelect: (id: string) => void;
  periodHours: number;
}

/**
 * One scenario row. Memoised: choosing a scenario re-renders only the rows whose selection changes,
 * not the timelines, stacks and key figures of all the others.
 */
const OverviewRow = memo(function OverviewRow({ s, assess, selected, onSelect, periodHours }: {
  s: ScenarioStats;
  assess: Assessment | undefined;
  selected: boolean;
  onSelect: (id: string) => void;
  periodHours: number;
}) {
  const band = s.maxValue === null ? 'ok' : bandOf(s.maxValue).id;
  return (
    <tr aria-selected={selected}>
      <td>
        <button type="button" className="ab-scenario-select" aria-pressed={selected} onClick={() => onSelect(s.scenario.id)}>
        <span className="ab-ov__title" title={s.scenario.name}><ScenarioTag code={s.code} scenario={s.scenario} /><span>{s.scenario.name}</span></span>
        </button>
      </td>
      <td><span
        className="ab-stack"
        role="img"
        aria-label={LOADING_BANDS.map((b) => `${b.label}: ${s.counts[b.id]}`).join(', ')}
      >
        {BAND_ORDER.map((id) => {
          const count = s.counts[id];
          if (count === 0) return null;
          const pct = (count / s.total) * 100;
          const meta = LOADING_BANDS.find((b) => b.id === id)!;
          return (
            <span key={id} className={`ab-stack__seg ab-fill--${id} ab-ink--${id}`} style={{ width: `${pct}%` }}
              title={`${meta.label} (${meta.range}): ${count} of ${s.total} equipment items`}>
              {pct >= 8 ? count : ''}
            </span>
          );
        })}
      </span></td>
      <td title={[
        s.longestOverloadHours > 0 ? `Longest overload ${fmtHours(s.longestOverloadHours)} (${fmtShare(periodHours > 0 ? s.longestOverloadHours / periodHours : 0)} of the period)` : 'no overload',
        `Max Δ ${fmtPp(s.maxDelta)} · |LODF| ${fmtLodf(s.maxAbsLodf)}`,
        `affects ${s.affected} equipment items (≥ ${ANALYSIS.affectedDeltaPp} pp)`,
      ].join('\n')}><span className="ab-ov__facts">
        {assess && <span><VerdictBadge verdict={assess.verdict} /></span>}
        {assess?.reasons.slice(0, 2).map((reason) => <span key={reason} className="ab-ov__reason">{reason}</span>)}
        <span>Max <strong className={`ab-text--${band}`}>{fmtPct(s.maxValue)}</strong>{s.maxLine ? ` · ${s.maxLine.name}` : ''}</span>
      </span></td>
    </tr>
  );
});

/**
 * One row per scenario: what is switched off, when (timeline over the simulation
 * period), how the lines distribute over the loading bands, and the key figures.
 */
export default memo(function ScenarioOverview({ scenarios, assessments, selectedId, onSelect, periodHours }: Props) {
  const [order, setOrder] = useState<'critical' | 'original'>('critical');
  const [query, setQuery] = useState('');
  const deferredQuery = useDeferredValue(query);
  const sorted = useMemo(
    () => (order === 'critical'
      ? [...scenarios].sort((a, b) => {
          const x = assessments.get(a.scenario.id);
          const y = assessments.get(b.scenario.id);
          return (x && y ? compareVerdict(x, y) : 0) || compareScenarioCriticality(a, b);
        })
      : scenarios),
    [scenarios, order, assessments],
  );
  const searched = useMemo(() => filterRows(sorted, deferredQuery, (s) => {
    const assess = assessments.get(s.scenario.id);
    return [s.code, s.scenario.name, ...s.scenario.outages.map((o) => o.equipment_name ?? o.name),
      assess?.verdict, ...(assess?.reasons ?? []), s.maxLine?.name];
  }), [sorted, deferredQuery, assessments]);
  const columns = useMemo<ColumnDef<ScenarioStats>[]>(() => [
    { key: 'scenario', label: 'Scenario', type: 'text', value: (s) => `${s.code} ${s.scenario.name}` },
    { key: 'n100', label: 'Equipment > 100 %', type: 'number', value: (s) => s.n100 },
    { key: 'verdict', label: 'Assessment', type: 'text', value: (s) => { const v = assessments.get(s.scenario.id)?.verdict; return v ? VERDICTS[v].label : null; } },
    { key: 'max', label: 'Max loading %', type: 'number', value: (s) => s.maxValue },
    { key: 'line', label: 'Most loaded equipment', type: 'text', value: (s) => s.maxLine?.name },
  ], [assessments]);
  const table = useColumnFilters(searched, columns);
  const rows = table.rows;

  return (
    <SectionCard
      id={SUMMARY_IDS.overview}
      title="Scenario assessment"
      hint="Verdict per scenario with its reasons, how the equipment is distributed over the loading bands, and the key figures. Select a row for its key figures and loading profile. What a scenario switches off and when is listed under Scenarios."
      actions={<>
        <TableFilter value={query} onChange={setQuery} label="Filter scenarios" placeholder="Filter scenarios"
          shown={rows.length} total={scenarios.length} />
        <FilterStatus table={table} noun="scenarios" />
        <label className="ab-toggle">
          Sort order
          <select className="ab-control" value={order} onChange={(e) => setOrder(e.target.value as 'critical' | 'original')}>
            <option value="critical">Most critical first</option>
            <option value="original">Original order</option>
          </select>
        </label>
      </>}
    >
      <div className="mb-2"><BandLegend /></div>
      <div className="ab-scroll ab-table-wide">
        <table className="ab-table ab-scenario-table" aria-label="Scenarios with outages and key figures">
        <colgroup><col style={{ width: '26%' }} /><col style={{ width: '34%' }} /><col style={{ width: '40%' }} /></colgroup>
        <thead><tr>
          <FilterTh table={table} column="scenario" />
          <th scope="col"><span className="inline-flex flex-wrap gap-1">Equipment per loading · <FilterHead table={table} column="n100">&gt; 100 %</FilterHead></span></th>
          <th scope="col"><span className="inline-flex flex-wrap gap-2"><FilterHead table={table} column="verdict" />
            <FilterHead table={table} column="max">Max %</FilterHead><FilterHead table={table} column="line">Equipment</FilterHead></span></th>
        </tr></thead><tbody>
        {rows.map((s) => (
          <OverviewRow key={s.scenario.id} s={s} assess={assessments.get(s.scenario.id)} selected={selectedId === s.scenario.id}
            onSelect={onSelect} periodHours={periodHours} />
        ))}
        </tbody></table>
        {rows.length === 0 && <div className="ab-empty">No scenario matches the filter.</div>}
      </div>
    </SectionCard>
  );
});
