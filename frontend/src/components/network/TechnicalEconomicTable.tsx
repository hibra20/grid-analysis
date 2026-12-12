import { SectionCard } from '../across/shared';
import { useEffect, useMemo, useState } from 'react';
import api from '../../api/client';
import { useAnalysis } from '../../hooks/useAnalysis';
import { useGridFilter } from '../../hooks/useGridFilter';
import { useTimeRange } from '../../hooks/useTimeRange';
import type { AcrossLine, AcrossScenario } from '../../util/across/acrossScenarios';
import { scopeParams } from '../../util/grids';
import type { Assessment } from '../../util/outageAssessment';
import VerdictBadge from '../across/VerdictBadge';

type Amount = `${number}` | null;
interface CostRow { id: string; scenario_eur: Amount; delta_eur: Amount; matched_rows: number; scenario_rows: number; ref_rows: number }
interface Comparison { delivery: { source: string } | null; scenarios: CostRow[] }

const euro = new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0, signDisplay: 'auto' });
const signed = new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0, signDisplay: 'exceptZero' });

/**
 * Technical verdict and redispatch cost of every scenario side by side, never merged into one score: low cost never
 * justifies a technical violation. The technical figures come from the network calculation before redispatch; a
 * delivery of redispatch quantities proves no physical relief.
 */
export default function TechnicalEconomicTable({ scenarios, assessments, lines, codeOf, revision }: {
  scenarios: AcrossScenario[]; assessments: Map<string, Assessment>; lines: AcrossLine[]; codeOf: (id: string) => string; revision: number;
}) {
  const { analysis } = useAnalysis();
  const { grid, kv, scope } = useGridFilter();
  const range = useTimeRange();
  const params = useMemo(() => ({
    analysis, grid, kv, ...scopeParams(scope),
    ...(range.from === null ? {} : { start: range.from }), ...(range.to === null ? {} : { end: range.to }),
  }), [analysis, grid, kv, scope, range]);
  const key = JSON.stringify([revision, params]);
  const [result, setResult] = useState<{ key: string; data?: Comparison } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    api.get<Comparison>('/redispatch/comparison', { params, signal: controller.signal })
      .then(({ data }) => setResult({ key, data }))
      .catch(() => { if (!controller.signal.aborted) setResult({ key }); });
    return () => controller.abort();
  }, [key, params]);
  const intensity = useMemo(() => new Map(scenarios.map((s) => [s.id, lines.reduce((sum, line) => sum + (line.cells[s.id]?.window_intensity ?? 0), 0)])), [scenarios, lines]);
  if (result?.key !== key || !result.data?.delivery) return null;
  const costs = new Map(result.data.scenarios.map((row) => [row.id, row]));
  return <SectionCard className="rd-comparison" title="Technical verdict and redispatch cost">
    <p>Side by side, never offset against each other: a lower cost does not make a violation admissible. The technical
      figures are from the network calculation before redispatch; a redispatch delivery is no proof of physical relief.</p>
    <div className="ab-scroll"><table className="ab-table"><thead><tr>
      <th>Scenario</th><th>Technical verdict</th><th>Caused / aggravated</th><th>Overload intensity (PP·h)</th>
      <th>Known cost</th><th>Δ vs REF¹</th><th>Pairs / scenario / REF hours</th>
    </tr></thead><tbody>{scenarios.map((scenario) => {
      const assessment = assessments.get(scenario.id);
      const cost = costs.get(scenario.id);
      return <tr key={scenario.id}>
        <th scope="row">{codeOf(scenario.id)} · {scenario.name}</th>
        <td>{assessment ? <VerdictBadge verdict={assessment.verdict} title={assessment.reasons.join(' · ')} /> : '–'}</td>
        <td className="ab-num">{assessment ? `${assessment.caused} / ${assessment.aggravated}` : '–'}</td>
        <td className="ab-num">{(intensity.get(scenario.id) ?? 0).toLocaleString('en-GB', { maximumFractionDigits: 1 })}</td>
        <td className="ab-num">{cost?.scenario_eur ? euro.format(Number(cost.scenario_eur)) : 'unknown'}</td>
        <td className="ab-num">{cost?.delta_eur ? signed.format(Number(cost.delta_eur)) : '–'}</td>
        <td className="ab-num">{cost ? `${cost.matched_rows} / ${cost.scenario_rows} / ${cost.ref_rows}` : '–'}</td>
      </tr>;
    })}</tbody></table></div>
    <p className="ab-sub">¹ Only the same generator in the same UTC hour; positive: additional cost. Intensity: sum over the branches inside the outage windows.</p>
  </SectionCard>;
}
