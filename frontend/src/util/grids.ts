/**
 * Grid filter: restricts equipment and busbars to one PowerFactory grid (ElmNet), e.g. "D7 Grid".
 * The server derives the grid from each element's stored PowerFactory path; '' means "no grid".
 * Pure functions on the across-scenarios payload; the scenarios themselves are never filtered.
 */
import type { AcrossData } from './across/acrossScenarios.ts';

export interface GridInfo {
  /** Grid name, '' for elements outside any grid. */
  name: string;
  /** Number of distinct elements stored for this grid. */
  elements: number;
}

/** null = all grids. */
export type GridSelection = string | null;

export const NO_GRID_LABEL = '(no grid)';

export const gridLabel = (name: string): string => name || NO_GRID_LABEL;

export function inGrid(item: { grid?: string | null }, grid: GridSelection): boolean {
  return grid === null || (item.grid ?? '') === grid;
}

export function atVoltage(item: { nominal_kv?: number | null }, kv: number | null): boolean {
  return kv === null || item.nominal_kv === kv;
}

/**
 * What the evaluation leaves out: grids, nominal voltages and cases (scenario ids). Empty lists = evaluate
 * everything. Excluded equipment and cases do not count anywhere in the evaluation (key figures, verdicts,
 * violations, tables, charts).
 */
export interface EvaluationScope { grids: string[]; kvs: number[]; cases: string[] }
export const FULL_SCOPE: EvaluationScope = { grids: [], kvs: [], cases: [] };

export function isNarrowed(scope: EvaluationScope): boolean {
  return scope.grids.length > 0 || scope.kvs.length > 0 || scope.cases.length > 0;
}

export function inScope(item: { grid?: string | null; nominal_kv?: number | null }, scope: EvaluationScope): boolean {
  return !scope.grids.includes(item.grid ?? '') && !(item.nominal_kv != null && scope.kvs.includes(item.nominal_kv));
}

/** The data without the excluded grids, voltage levels and cases; the same object when nothing is excluded. */
export function applyScope(data: AcrossData, scope: EvaluationScope): AcrossData {
  if (!isNarrowed(scope)) return data;
  const keep = (item: { grid?: string | null; nominal_kv?: number | null }) => inScope(item, scope);
  return {
    ...data,
    scenarios: scope.cases.length ? data.scenarios.filter((s) => !scope.cases.includes(s.id)) : data.scenarios,
    lines: data.lines.filter(keep),
    buses: data.buses?.filter(keep),
  };
}

/** Query parameters that carry the excluded grids and voltage levels to the server (JSON lists; absent when empty). */
export function scopeParams(scope: EvaluationScope): Record<string, string> {
  return {
    ...(scope.grids.length ? { xgrid: JSON.stringify(scope.grids) } : {}),
    ...(scope.kvs.length ? { xkv: JSON.stringify(scope.kvs) } : {}),
  };
}

/** The data with only the branches and busbars of one grid and voltage level; unchanged for "all". */
export function restrictToGrid(data: AcrossData, grid: GridSelection, kv: number | null = null): AcrossData {
  if (grid === null && kv === null) return data;
  const keep = (item: { grid?: string | null; nominal_kv?: number | null }) => inGrid(item, grid) && atVoltage(item, kv);
  return {
    ...data,
    lines: data.lines.filter(keep),
    buses: data.buses?.filter(keep),
  };
}
