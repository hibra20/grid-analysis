import { memo, type ReactNode } from 'react';
import { bandOf } from '../../config/loadingBands';
import { SUMMARY_IDS, fmtLodf, fmtPct, fmtPp, type ScenarioStats } from '../../util/acrossScenarios';
import { ScenarioTag, SectionCard } from './shared';

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <tr><th scope="row">{label}</th><td>{children}</td></tr>;
}

interface Props {
  scenarios: ScenarioStats[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export default memo(function ScenarioDetails({ scenarios, selectedId, onSelect }: Props) {
  const current = scenarios.find((s) => s.scenario.id === selectedId) ?? scenarios[0];
  if (!current) return null;
  const { scenario } = current;
  const equipment = scenario.outages.map((o) => o.equipment_name).filter((n): n is string => !!n);
  const maxBand = current.maxValue === null ? null : bandOf(current.maxValue).id;
  return (
    <SectionCard
      collapsible
      id={SUMMARY_IDS.details}
      title={`Key figures · ${current.code} ${scenario.name}`}
      summary="Loading figures of the chosen scenario over all lines in service."
      hint="Key figures of the chosen scenario over all lines in service. What it switches off and when is listed under Scenarios."
      actions={
        <div className="ab-chips" role="group" aria-label="Choose scenario">
          {scenarios.map((s) => (
            <button key={s.scenario.id} type="button" className="ab-chip" aria-pressed={s.scenario.id === current.scenario.id} title={s.scenario.name} onClick={() => onSelect(s.scenario.id)}>
              {s.code}
            </button>
          ))}
        </div>
      }
    >
      <div className="grid gap-5">
        <table className="ab-kv" aria-label="Scenario key figures">
          <tbody>
            <Row label="Scenario"><ScenarioTag code={current.code} scenario={scenario} /> <span className="ab-kv__sub">{scenario.name}</span></Row>
            <Row label="Switched-off element">{equipment.length > 0 ? equipment.join(', ') : '–'}</Row>
            <Row label="Max Loading">
              {current.maxValue === null ? '–' : <strong className={`ab-text--${maxBand}`}>{fmtPct(current.maxValue)}</strong>}
            </Row>
            <Row label="Most critical line">{current.maxLine?.name ?? '–'}</Row>
            <Row label="Lines > 100 %">{current.n100}</Row>
            <Row label="Lines > 110 %">{current.n110}</Row>
            <Row label="Lines > 120 %">{current.n120}</Row>
            <Row label="Max Δ Loading">
              {current.maxDelta === null ? '–' : <>{fmtPp(current.maxDelta)}<span className="ab-kv__sub">{current.maxDeltaLine?.name}</span></>}
            </Row>
            <Row label="Max |LODF|">
              {current.maxAbsLodf === null
                ? <span className="ab-kv__sub" style={{ marginLeft: 0 }} title={scenario.lodf_note ?? undefined}>{scenario.lodf_note ? 'no LODF' : 'not calculated'}</span>
                : <>{fmtLodf(current.maxAbsLodf)}<span className="ab-kv__sub">{current.maxLodfLine?.name}</span></>}
            </Row>
            {scenario.lodf_note && <Row label="LODF"><span className="ab-kv__sub" style={{ marginLeft: 0 }}>{scenario.lodf_note}</span></Row>}
            <Row label="Lines in service">{current.total}</Row>
          </tbody>
        </table>
      </div>
    </SectionCard>
  );
});
