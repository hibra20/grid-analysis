import { memo, useMemo, useState } from 'react';
import { compareScenarioCriticality, fmtPct, SUMMARY_IDS, type ScenarioStats } from '../../util/across/acrossScenarios';
import { compareVerdict, type Assessment } from '../../util/outageAssessment';
import { filterRows } from '../../util/textFilter';
import TableFilter from '../TableFilter';
import { ScenarioTag, SectionCard } from './shared';
import VerdictBadge from './VerdictBadge';

/**
 * The verdict of every scenario with every statement that justifies it, most critical first: what the loading charts
 * below have to be read against. Which elements lie behind a statement is opened from the distribution charts.
 */
export default memo(function ScenarioVerdicts({ scenarios, assessments }: {
  scenarios: ScenarioStats[]; assessments: Map<string, Assessment>;
}) {
  const [query, setQuery] = useState('');
  const sorted = useMemo(() => [...scenarios].sort((a, b) => {
    const x = assessments.get(a.scenario.id);
    const y = assessments.get(b.scenario.id);
    return (x && y ? compareVerdict(x, y) : 0) || compareScenarioCriticality(a, b);
  }), [scenarios, assessments]);
  const rows = useMemo(() => filterRows(sorted, query, (s) => [s.code, s.scenario.name, ...(assessments.get(s.scenario.id)?.reasons ?? [])]),
    [sorted, query, assessments]);
  return (
    <SectionCard
      id={SUMMARY_IDS.verdicts}
      title="Verdict per scenario"
      summary={`${scenarios.length} scenarios`}
      hint="The verdict of every scenario with every statement it rests on, most critical first. The charts below show the loading behind it; a click on a bar or curve point lists the elements."
      actions={<TableFilter value={query} onChange={setQuery} label="Filter scenarios" placeholder="Filter scenarios" shown={rows.length} total={scenarios.length} />}
    >
      <div className="ab-scroll">
        <table className="ab-table" aria-label="Verdict per scenario">
          <thead><tr><th>Scenario</th><th>Verdict</th><th>Statements</th><th className="ab-num">Max loading</th></tr></thead>
          <tbody>{rows.map((s) => {
            const assess = assessments.get(s.scenario.id);
            return (
              <tr key={s.scenario.id}>
                <td><span className="ab-ov__title"><ScenarioTag code={s.code} scenario={s.scenario} /><span>{s.scenario.name}</span></span></td>
                <td>{assess ? <VerdictBadge verdict={assess.verdict} /> : '–'}</td>
                <td>{assess && assess.reasons.length > 0
                  ? <ul className="ab-list" style={{ columns: 'auto' }}>{assess.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul> : '–'}</td>
                <td className="ab-num">{fmtPct(s.maxValue)}{s.maxLine ? <div className="ab-sub">{s.maxLine.name}</div> : null}</td>
              </tr>
            );
          })}</tbody>
        </table>
        {rows.length === 0 && <div className="ab-empty">No scenario matches the filter.</div>}
      </div>
    </SectionCard>
  );
});
