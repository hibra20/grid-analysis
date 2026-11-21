import { createContext, useContext } from 'react';
import { FULL_SCOPE, type EvaluationScope, type GridSelection } from '../util/grids';

export interface GridFilter {
  grid: GridSelection;
  setGrid: (grid: GridSelection) => void;
  /** Nominal voltage in kV; null = all voltage levels. */
  kv: number | null;
  setKv: (kv: number | null) => void;
  /** What the evaluation leaves out (grids, voltage levels, cases); see util/grids. */
  scope: EvaluationScope;
  setScope: (scope: EvaluationScope) => void;
}

/**
 * The grid and voltage level chosen in the dashboard header (see components/GridFilterProvider). Every part of the
 * dashboard reads it: the equipment dropdown, the summary (key figures, verdicts, tables, plots)
 * and the added scenario charts. Without a provider: all grids.
 */
export const GridFilterContext = createContext<GridFilter>({ grid: null, setGrid: () => {}, kv: null, setKv: () => {}, scope: FULL_SCOPE, setScope: () => {} });

export const useGridFilter = (): GridFilter => useContext(GridFilterContext);
