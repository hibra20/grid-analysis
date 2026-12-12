import { memo, useMemo } from 'react';
import type { AcrossBus, AcrossLine, AcrossScenario } from '../../util/across/acrossScenarios';
import { gridMatrix } from '../../util/gridMatrix';
import { gridLabel } from '../../util/grids';
import { SectionCard } from './shared';
import VerdictBadge from './VerdictBadge';

/** Rows: grids, columns: scenarios; each cell the verdict of the scenario for the equipment of that grid. */
export default memo(function GridScenarioMatrix({ scenarios, lines, buses, codeOf }: {
  scenarios: AcrossScenario[]; lines: AcrossLine[]; buses: AcrossBus[]; codeOf: (id: string) => string;
}) {
  const rows = useMemo(() => gridMatrix(scenarios, lines, buses), [scenarios, lines, buses]);
  if (rows.length < 2) return null;
  return (
    <SectionCard
      id="across-grid-matrix"
      title="Verdict per grid and scenario"
      summary={`${rows.length} grids · ${scenarios.length} scenarios`}
      hint="Each cell: the verdict of the scenario for the branches and busbars of that grid, with the overloads and voltage violations it causes or aggravates there. Convergence and missing results concern the whole run and stay in every grid. The evaluation scope (grids, voltage levels, scenarios) stays as set in the header; this view changes nothing."
    >
      <div className="ab-scroll">
        <table className="ab-table">
          <thead>
            <tr>
              <th>Grid</th><th>Equipment</th>
              {scenarios.map((scenario) => <th key={scenario.id} title={scenario.name}>{codeOf(scenario.id)}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.grid}>
                <th scope="row">{gridLabel(row.grid)}</th>
                <td className="ab-num">{row.branches} branches · {row.busbars} busbars</td>
                {scenarios.map((scenario) => {
                  const assessment = row.assessments.get(scenario.id);
                  if (!assessment) return <td key={scenario.id}>–</td>;
                  const found = assessment.caused + assessment.aggravated;
                  return (
                    <td key={scenario.id} data-verdict={assessment.verdict}>
                      <VerdictBadge verdict={assessment.verdict} title={assessment.reasons.join(' · ')} />
                      <div className="ab-sub">{found ? `${assessment.caused} caused · ${assessment.aggravated} aggravated` : 'nothing caused'}{assessment.preexisting ? ` · ${assessment.preexisting} pre-existing` : ''}</div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </SectionCard>
  );
});
