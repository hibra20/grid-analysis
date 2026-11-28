import { useEffect, useMemo, useRef, useState } from 'react';
import { analysisParams, useAnalysis } from './useAnalysis';
import api from '../api/client';
import { cellsQuery, committedPrefix, mergeCells, scenarioGroups, type AcrossIndex, type CellsPayload } from '../util/acrossLoad';
import { loadError } from '../util/loadError';
import type { AcrossData } from '../util/acrossScenarios';
import { applyScope, restrictToGrid, type EvaluationScope, type GridSelection } from '../util/grids';
import { useGridFilter } from './useGridFilter';
import { useTimeRange } from './useTimeRange';
import type { TimeRange } from '../util/timeRange';

/** How many groups of scenarios are asked for at the same time. Small on purpose: the database may be large. */
const CONCURRENCY = 2;
// Saved scenarios never change, so their reduced values are shared by every user of this hook (the
// summary and any number of added charts) and fetched at most once per page visit. Switching the
// database reloads the page, which empties this cache.
// The time range of the evaluation is part of the key: every figure of a scenario covers only that range.
const cells = new Map<string, Promise<CellsPayload>>();
const rangeKey = (range: TimeRange) => `${range.from ?? ''}-${range.to ?? ''}`;
/** One request for the scenarios of a group that are not cached yet; a promise per scenario either way. */
const fetchCells = (ids: readonly string[], range: TimeRange): Promise<CellsPayload>[] => {
  const key = (id: string) => `${rangeKey(range)}|${id}`;
  const missing = ids.filter((id) => !cells.has(key(id)));
  if (missing.length > 0) {
    // ids=a&ids=b, the list form the server reads (axios would write ids[]=a), with the limits in force.
    const query = cellsQuery(missing);
    if (range.from !== null) query.set('start', String(range.from));
    if (range.to !== null) query.set('end', String(range.to));
    const answer = api.get<{ cells: Record<string, CellsPayload | null> }>(`/across-scenarios/cells?${query}`)
      .then((response) => response.data.cells);
    for (const id of missing) {
      const pending = answer.then((all) => {
        const part = all[id];
        if (!part) throw new Error(`Scenario ${id} could not be loaded.`);
        return part;
      });
      pending.catch(() => cells.delete(key(id))); // a failed scenario may be tried again later
      cells.set(key(id), pending);
    }
  }
  return ids.map((id) => cells.get(key(id))!);
};

// When one user of the hook sees a new scenario in the index, the OTHERS look again (not itself).
let knownIds = '';
const listeners = new Map<object, () => void>();
const announce = (ids: string, self: object) => {
  if (ids === knownIds) return;
  knownIds = ids;
  listeners.forEach((listener, owner) => { if (owner !== self) listener(); });
};

/** Groups arriving close together (two are asked for at once) are shown in one step: each step merges and evaluates
 *  everything. Short: a group arrives in one piece. */
const BATCH_MS = 40;

export interface AcrossLoad {
  data: AcrossData | null;
  /** Scenarios in the index, shown so far, and failed. */
  total: number;
  shown: number;
  failed: number;
  loading: boolean;
  /** Every scenario of this calculation has been fetched (or failed) at least once since it was opened or refreshed. */
  settled: boolean;
  error: string;
  failures: string[];
}

/**
 * Index first (instant), then the values of each scenario in the background. Scenarios appear in
 * their fixed order as they arrive, so the first verdicts are visible long before the last scenario
 * is reduced. A refresh only fetches scenarios that are not cached yet.
 * The data is restricted to the grid chosen in the dashboard header (all grids when none is chosen) and leaves out
 * whatever the evaluation scope excludes (grids, voltage levels, cases), so excluded results count nowhere.
 */
export function useAcrossData(refreshKey: number, filter?: { grid?: GridSelection; kv?: number | null; scope?: EvaluationScope }): AcrossLoad {
  const { analysis } = useAnalysis();
  const [index, setIndex] = useState<AcrossIndex | null>(null);
  const [parts, setParts] = useState<Record<string, CellsPayload | null>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [failures, setFailures] = useState<Record<string, string>>({});
  const [peerTick, setPeerTick] = useState(0);
  const self = useRef({});
  const range = useTimeRange();
  const opened = `${analysis}|${refreshKey}`;
  const openedNow = useRef(opened);
  const [settledFor, setSettledFor] = useState('');

  useEffect(() => {
    const owner = self.current;
    listeners.set(owner, () => setPeerTick((tick) => tick + 1));
    return () => { listeners.delete(owner); };
  }, []);

  // The index (cheap) whenever the analysis or the data change.
  useEffect(() => {
    let active = true;
    openedNow.current = `${analysis}|${refreshKey}`;
    setLoading(true);
    setIndex(null);
    setParts({});
    setFailures({});
    shown.current = 0;
    (async () => {
      try {
        const { data: listed } = await api.get<AcrossIndex>('/across-scenarios/index', { params: analysisParams(analysis) });
        if (!active) return;
        // The index lists n-1-only scenarios too; they have no time-series values, so the across views leave them out.
        const idx: AcrossIndex = { ...listed, scenarios: listed.scenarios.filter((scenario) => scenario.qds !== false) };
        setIndex(idx);
        setError('');
        announce(idx.scenarios.map((scenario) => scenario.id).join(','), self.current);
      } catch (failure) {
        if (active) { setError(loadError(failure).message); setLoading(false); setSettledFor(openedNow.current); }
      }
    })();
    return () => { active = false; };
  }, [refreshKey, peerTick, analysis]);

  // The values of every scenario for the time range. The first load shows the scenarios as they arrive; a new time range
  // keeps the figures of the previous one on screen until every scenario of the new one is there and then swaps them in
  // one step: the page neither empties nor jumps, and old and new figures are never mixed.
  const shown = useRef(0);
  useEffect(() => {
    if (!index) return;
    let active = true;
    setLoading(true);
    const progressive = shown.current === 0;
    const ids = index.scenarios.map((scenario) => scenario.id);
    const groups = scenarioGroups(ids);
    let next = 0;
    let buffer: Record<string, CellsPayload | null> = {};
    const collected: Record<string, CellsPayload | null> = {};
    const failed: Record<string, string> = {};
    let timer: ReturnType<typeof setTimeout> | undefined;
    const flush = () => {
      timer = undefined;
      const batch = buffer;
      buffer = {};
      if (active && Object.keys(batch).length > 0) {
        shown.current += Object.keys(batch).length;
        setParts((previous) => ({ ...previous, ...batch }));
      }
    };
    const arrived = (id: string, value: CellsPayload | null) => {
      collected[id] = value;
      if (!progressive) return;
      buffer[id] = value;
      if (timer === undefined) timer = setTimeout(flush, BATCH_MS);
    };
    const worker = async () => {
      while (active) {
        const g = next++;
        if (g >= groups.length) return;
        const group = groups[g];
        const results = await Promise.allSettled(fetchCells(group, range));
        if (!active) return;
        results.forEach((result, k) => {
          arrived(group[k], result.status === 'fulfilled' ? result.value : null);
          if (result.status === 'rejected') {
            const name = index.scenarios.find(s => s.id === group[k])?.name ?? group[k];
            failed[group[k]] = `${name}: ${loadError(result.reason).message}`;
          }
        });
      }
    };
    (async () => {
      try {
        await Promise.all(Array.from({ length: Math.min(CONCURRENCY, groups.length) }, worker));
        if (!active) return;
        if (timer !== undefined) clearTimeout(timer);
        if (progressive) flush();
        else {
          shown.current = Object.keys(collected).length;
          setParts(collected);
        }
        setFailures(failed);
      } catch (failure) {
        if (active) setError(loadError(failure).message);
      } finally {
        if (active) { setLoading(false); setSettledFor(openedNow.current); }
      }
    })();
    return () => { active = false; if (timer !== undefined) clearTimeout(timer); };
  }, [index, range]);

  const header = useGridFilter();
  const grid = filter?.grid === undefined ? header.grid : filter.grid;
  const kv = filter?.kv === undefined ? header.kv : filter.kv;
  const merged = useMemo(() => (index ? mergeCells(index, committedPrefix(index, parts)) : null), [index, parts]);
  const scope = filter?.scope ?? header.scope;
  const data = useMemo(() => (merged ? applyScope(restrictToGrid(merged, grid, kv), scope) : null), [merged, grid, kv, scope]);
  const total = index ? index.scenarios.filter((scenario) => !scope.cases.includes(scenario.id)).length : 0;
  const failed = index ? index.scenarios.filter((scenario) => parts[scenario.id] === null).length : 0;
  return { data, total, shown: data?.scenarios.length ?? 0, failed, loading, settled: settledFor === opened, error, failures: Object.values(failures) };
}
