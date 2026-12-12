import { memo, type CSSProperties } from 'react';
import { ANALYSIS, bandOf, type BandId } from '../../config/loadingBands';
import { VERDICTS, type Verdict } from '../../config/assessment';
import { verdictCounts, type Assessment } from '../../util/outageAssessment';
import { lodfStatus } from '../../util/lodfStatus';
import {
  fmtHours,
  fmtLodf,
  fmtNum,
  fmtPeriod,
  fmtPp,
  fmtShare,
  type AcrossKpis,
  type ScenarioStats,
} from '../../util/across/acrossScenarios';
import VerdictBadge from './VerdictBadge';

interface Props {
  kpis: AcrossKpis;
  scenarios: ScenarioStats[];
  assessments: Map<string, Assessment>;
}

/** The traffic light of a card: its border and background. */
type Status = 'good' | 'warn' | 'bad';
const found = (count: number): Status => (count > 0 ? 'bad' : 'good');
const BAND_STATUS: Record<BandId, Status> = { ok: 'good', high: 'warn', light: 'bad', clear: 'bad', severe: 'bad' };

function Kpi({ label, value, unit, sub, tone, title, status }: {
  status?: Status;
  label: string;
  value: string;
  unit?: string;
  sub?: string;
  tone?: BandId;
  title?: string;
}) {
  return (
    <div className={`ab-kpi${status ? ` ab-kpi--${status}` : ''}`} title={title}>
      <div className="ab-kpi__label">{label}</div>
      <div className={`ab-kpi__value${tone ? ` ab-text--${tone}` : ''}`}>
        {value}{unit && <span className="ab-kpi__unit">{unit}</span>}
      </div>
      {sub !== undefined && <div className={`ab-kpi__sub${sub === '–' ? ' ab-kpi__sub--muted' : ''}`}>{sub}</div>}
    </div>
  );
}

export default memo(function AcrossKpis({ kpis, scenarios, assessments }: Props) {
  const counts = verdictCounts(assessments.values());
  const byId = new Map<string, ScenarioStats>(scenarios.map((s) => [s.scenario.id, s]));
  const where = (id: string | null) => {
    const stats = id ? byId.get(id) : undefined;
    return stats ? stats.code : '';
  };
  const place = (line: { name: string }, scenarioId: string | null) =>
    [line.name, where(scenarioId)].filter(Boolean).join(' · ');
  const n = kpis.scenarioCount;
  const share = n > 0 ? Math.round((kpis.scenariosOverloaded / n) * 100) : 0;
  const max = kpis.maxLoading;
  const critical: ScenarioStats | null = kpis.criticalScenario;
  const scenario = scenarios.length === 1 ? scenarios[0] : null;
  const assessment = scenario ? assessments.get(scenario.scenario.id) : undefined;
  // The worst verdict colours the first card; an unknown one never reads as green.
  const worst: Status | undefined = assessment
    ? ({ permissible: 'good', conditional: 'warn', 'not-permissible': 'bad', unknown: undefined } as const)[assessment.verdict]
    : counts['not-permissible'] ? 'bad' : counts.conditional || counts.unknown ? 'warn' : counts.permissible ? 'good' : undefined;

  return (
    <div className="ab-kpis" role="group" aria-label={scenario ? `Summary for ${scenario.scenario.name}` : 'Summary across all scenarios'}>
      <div className={`ab-kpi${worst ? ` ab-kpi--${worst}` : ''}`}>
        <div className="ab-kpi__label">Assessment</div>
        {assessment ? <div className="ab-vcounts"><VerdictBadge verdict={assessment.verdict} title={assessment.reasons.join('\n') || undefined} /></div> : <div className="ab-vcounts">
          {(['permissible', 'conditional', 'not-permissible'] as Verdict[]).map((v) => (
            <span key={v} data-count={counts[v]} className={`ab-vcount ab-verdict--${v}`}title={`${VERDICTS[v].label}: ${VERDICTS[v].description}`} style={{ '--v': `var(--ab-v-${v})` } as CSSProperties}>
              <span aria-hidden>{VERDICTS[v].glyph}</span> {counts[v]}
            </span>
          ))}
        </div>}
        <div className="ab-kpi__sub">{scenario ? `${scenario.code} · ${scenario.scenario.name}` : `${n} scenarios`}{kpis.periodHours > 0 ? ` · Period ${fmtPeriod(kpis.periodHours)}` : ''}</div>
      </div>
      {!scenario && <Kpi
        label="Scenarios with overload"
        status={found(kpis.scenariosOverloaded)}
        value={`${kpis.scenariosOverloaded} / ${n}`}
        tone={kpis.scenariosOverloaded > 0 ? 'light' : undefined}
        sub={`${share} % of the scenarios > 100 %`}
      />}
      <Kpi
        label="Equipment > 100 %"
        status={scenario?.total === 0 ? undefined : found(kpis.linesOverloaded)}
        value={scenario?.total === 0 ? '–' : String(kpis.linesOverloaded)}
        tone={kpis.linesOverloaded > 0 ? 'light' : undefined}
        sub={scenario ? undefined : kpis.linesOverloaded > 0 ? `${kpis.linesRecurring} thereof in ≥ ${ANALYSIS.recurringMinScenarios} scenarios` : 'in no scenario'}
        title={scenario ? 'Equipment above 100 % in this scenario' : 'Equipment above 100 % in at least one scenario'}
      />
      <Kpi
        label="Longest overload"
        status={max ? found(kpis.longestOverload ? 1 : 0) : undefined}
        value={kpis.longestOverload ? fmtHours(kpis.longestOverload.value) : '–'}
        tone={kpis.longestOverload ? 'clear' : undefined}
        sub={kpis.longestOverload
          ? `${fmtShare(kpis.longestOverload.share)} of the period · ${place(kpis.longestOverload.line, kpis.longestOverload.scenarioId)}`
          : 'no overload'}
        title={kpis.longestOverload ? `Overload Rate ${fmtShare(kpis.longestOverload.share)} · ${place(kpis.longestOverload.line, kpis.longestOverload.scenarioId)}` : undefined}
      />
      <Kpi
        label="Max Loading"
        status={max ? BAND_STATUS[bandOf(max.value).id] : undefined}
        value={max ? fmtNum(max.value) : '–'}
        unit={max ? '%' : undefined}
        tone={max ? bandOf(max.value).id : undefined}
        sub={max ? place(max.line, max.scenarioId) : '–'}
        title={max ? place(max.line, max.scenarioId) : undefined}
      />
      <Kpi
        label="Largest change vs. base"
        status={kpis.maxChange ? (kpis.maxChange.value > 0 ? 'warn' : 'good') : undefined}
        value={kpis.maxChange ? fmtPp(kpis.maxChange.value) : '–'}
        sub={kpis.maxChange ? place(kpis.maxChange.line, kpis.maxChange.scenarioId) : '–'}
        title={kpis.maxChange ? place(kpis.maxChange.line, kpis.maxChange.scenarioId) : undefined}
      />
      <Kpi
        label="Highest |LODF|"
        value={kpis.maxLodf ? fmtLodf(kpis.maxLodf.value) : '–'}
        sub={kpis.maxLodf ? place(kpis.maxLodf.line, kpis.maxLodf.scenarioId) : lodfStatus(scenarios.map((s) => s.scenario))?.short ?? '–'}
        title={kpis.maxLodf ? place(kpis.maxLodf.line, kpis.maxLodf.scenarioId) : lodfStatus(scenarios.map((s) => s.scenario))?.text}
      />
      {!scenario && <Kpi
        label="Most critical scenario"
        status={critical ? BAND_STATUS[bandOf(critical.maxValue ?? 0).id] : undefined}
        value={critical ? critical.code : '–'}
        tone={critical ? bandOf(critical.maxValue ?? 0).id : undefined}
        sub={critical
          ? `${critical.scenario.name} · ${critical.n100} Equipment > 100 %`
          : 'no overload'}
        title={critical?.scenario.name}
      />}
    </div>
  );
});
