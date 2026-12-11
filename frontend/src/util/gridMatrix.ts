/**
 * The verdict of every scenario per grid: the same assessment as for the whole network (assessScenario), restricted to
 * the branches and busbars of one grid. What concerns the whole run (convergence, missing results) is part of every
 * grid's verdict; the grids come from the equipment in the evaluation scope.
 */
import type { AcrossBus, AcrossLine, AcrossScenario } from './across/acrossScenarios.ts';
import { assessScenario, type Assessment } from './outageAssessment.ts';

export interface GridRow {
  /** '' for equipment without a grid. */
  grid: string;
  branches: number;
  busbars: number;
  /** Per scenario id. */
  assessments: Map<string, Assessment>;
}

export function gridMatrix(scenarios: readonly AcrossScenario[], lines: readonly AcrossLine[], buses: readonly AcrossBus[] = []): GridRow[] {
  const grids = new Map<string, { lines: AcrossLine[]; buses: AcrossBus[] }>();
  const of = (grid: string | null | undefined) => {
    const key = grid ?? '';
    let entry = grids.get(key);
    if (!entry) grids.set(key, entry = { lines: [], buses: [] });
    return entry;
  };
  for (const line of lines) of(line.grid).lines.push(line);
  for (const bus of buses) of(bus.grid).buses.push(bus);
  return [...grids.entries()]
    .sort(([a], [b]) => (a === '' ? 1 : 0) - (b === '' ? 1 : 0) || a.localeCompare(b))
    .map(([grid, entry]) => ({
      grid,
      branches: entry.lines.length,
      busbars: entry.buses.length,
      assessments: new Map(scenarios.map((scenario) => [scenario.id, assessScenario(scenario, entry.lines, entry.buses)])),
    }));
}
