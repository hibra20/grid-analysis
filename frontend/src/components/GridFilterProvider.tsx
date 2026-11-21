import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { GridFilterContext } from '../hooks/useGridFilter';
import { type EvaluationScope, type GridSelection } from '../util/grids';
import { readParam, writeParam } from '../util/shareLink';

function readList(key: string): unknown[] {
  try {
    const value = JSON.parse(readParam(key) ?? '[]');
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

/** Keys under which earlier versions remembered the filters in the browser (they then applied unnoticed). */
const FORGOTTEN_KEYS = ['powerfactoryDashboardGrid', 'powerfactoryDashboardKv'];

/**
 * Holds the chosen grid and voltage level for the whole dashboard. They live only in the address (?grid=…&kv=…),
 * so a link or bookmark opens the same view, and a new visit starts with everything shown: a filter chosen
 * days ago never hides results without the user noticing.
 */
export default function GridFilterProvider({ children }: { children: ReactNode }) {
  const [grid, setGridState] = useState<GridSelection>(() => readParam('grid'));
  const [kv, setKvState] = useState<number | null>(() => {
    const shared = readParam('kv');
    return shared !== null && Number.isFinite(Number(shared)) ? Number(shared) : null;
  });
  // The evaluation scope: everything is evaluated unless the user leaves something out. In the address as JSON
  // lists (?xgrid=["North"]&xkv=[110]&xcase=["…"]), so a link or bookmark keeps it.
  const [scope, setScopeState] = useState<EvaluationScope>(() => ({
    grids: readList('xgrid').filter((x): x is string => typeof x === 'string'),
    kvs: readList('xkv').filter((x): x is number => typeof x === 'number' && Number.isFinite(x)),
    cases: readList('xcase').filter((x): x is string => typeof x === 'string'),
  }));
  const setScope = useCallback((next: EvaluationScope) => {
    setScopeState(next);
    writeParam('xgrid', next.grids.length ? JSON.stringify(next.grids) : null);
    writeParam('xkv', next.kvs.length ? JSON.stringify(next.kvs) : null);
    writeParam('xcase', next.cases.length ? JSON.stringify(next.cases) : null);
  }, []);
  useEffect(() => {
    try { for (const key of FORGOTTEN_KEYS) localStorage.removeItem(key); } catch { /* storage unavailable */ }
  }, []);
  const setKv = useCallback((value: number | null) => { setKvState(value); writeParam('kv', value); }, []);
  const setGrid = useCallback((value: GridSelection) => { setGridState(value); writeParam('grid', value); }, []);
  const value = useMemo(() => ({ grid, setGrid, kv, setKv, scope, setScope }), [grid, setGrid, kv, setKv, scope, setScope]);
  return <GridFilterContext.Provider value={value}>{children}</GridFilterContext.Provider>;
}
