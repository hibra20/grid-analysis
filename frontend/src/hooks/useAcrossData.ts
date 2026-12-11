import { useEffect, useMemo, useRef, useState } from "react";
import { useAnalysis } from "./useAnalysis";
import { scenarioIndex } from "../api/scenarioIndex";
import api from "../api/client";
import {
  cellsQuery,
  committedPrefix,
  mergeCells,
  scenarioGroups,
  type AcrossIndex,
  type CellsPayload,
} from "../util/across/acrossLoad";
import { loadError } from "../util/loadError";
import type { AcrossData, AcrossScenario } from "../util/across/acrossScenarios";
import {
  applyScope,
  restrictToGrid,
  type EvaluationScope,
  type GridSelection,
} from "../util/grids";
import { useGridFilter } from "./useGridFilter";
import { useTimeRange } from "./useTimeRange";
import type { TimeRange } from "../util/timeRange";

/** How many groups of scenarios are asked for at the same time. Small on purpose: the database may be large. */
const CONCURRENCY = 2;
// Saved scenarios never change, so their reduced values are shared by every user of this hook (the
// summary and any number of added charts) and fetched at most once per page visit. Switching the
// database reloads the page, which empties this cache.
// The time range of the evaluation is part of the key: every figure of a scenario covers only that range.
const cells = new Map<string, Promise<CellsPayload>>();
const rangeKey = (range: TimeRange) => `${range.from ?? ""}-${range.to ?? ""}`;
async function fetchComplete(
  id: string,
  range: TimeRange,
  signal: AbortSignal,
): Promise<CellsPayload> {
  let offset = 0,
    result: CellsPayload | null = null;
  for (let page = 0; page < 200; page++) {
    const query = cellsQuery([id]);
    query.set("full", "true");
    query.set("offset", String(offset));
    query.set("limit", "500");
    if (range.from !== null) query.set("start", String(range.from));
    if (range.to !== null) query.set("end", String(range.to));
    const response = await api.get<{
      cells: Record<string, CellsPayload | null>;
    }>(`/across-scenarios/cells?${query}`, { signal });
    const part = response.data.cells[id];
    if (!part || !part.page)
      throw new Error(
        "Der Server unterstützt keine vollständigen Matrixseiten.",
      );
    if (!result) result = { ...part, lines: [], buses: [] };
    result.lines.push(...part.lines);
    result.buses.push(...part.buses);
    if (part.page.next === null) return result;
    if (!Number.isSafeInteger(part.page.next) || part.page.next <= offset)
      throw new Error("Die Matrixseiten sind nicht konsistent.");
    offset = part.page.next;
  }
  throw new Error(
    "Vollbestand über 100.000 Zeilen je Dimension. Auswahl bitte eingrenzen.",
  );
}
/** One request for the scenarios of a group that are not cached yet; a promise per scenario either way. */
const fetchCells = (
  ids: readonly string[],
  range: TimeRange,
): Promise<CellsPayload>[] => {
  const key = (id: string) => `${rangeKey(range)}|${id}`;
  const missing = ids.filter((id) => !cells.has(key(id)));
  if (missing.length > 0) {
    // ids=a&ids=b, the list form the server reads (axios would write ids[]=a), with the limits in force.
    const query = cellsQuery(missing);
    if (range.from !== null) query.set("start", String(range.from));
    if (range.to !== null) query.set("end", String(range.to));
    const answer = api
      .get<{
        cells: Record<string, CellsPayload | null>;
      }>(`/across-scenarios/cells?${query}`)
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
let knownIds = "";
const listeners = new Map<object, () => void>();
const announce = (ids: string, self: object) => {
  if (ids === knownIds) return;
  knownIds = ids;
  listeners.forEach((listener, owner) => {
    if (owner !== self) listener();
  });
};

/** Groups arriving close together (two are asked for at once) are shown in one step: each step merges and evaluates
 *  everything. Short: a group arrives in one piece. */
const BATCH_MS = 40;

export interface AcrossLoad {
  /** The original index also includes n-1-only cases; no QDS values are fabricated for them. */
  scenarios: import("../util/across/acrossScenarios").AcrossScenario[];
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

type LoadedIndex = AcrossIndex & { allScenarios: AcrossScenario[] };

/**
 * Index first (instant), then the values of each scenario in the background. Scenarios appear in
 * their fixed order as they arrive, so the first verdicts are visible long before the last scenario
 * is reduced. A refresh only fetches scenarios that are not cached yet.
 * The data is restricted to the grid chosen in the dashboard header (all grids when none is chosen) and leaves out
 * whatever the evaluation scope excludes (grids, voltage levels, cases), so excluded results count nowhere.
 */
export function useAcrossData(
  refreshKey: number,
  filter?: {
    grid?: GridSelection;
    kv?: number | null;
    scope?: EvaluationScope;
    full?: boolean;
    scenarioIds?: string[] | null;
  },
): AcrossLoad {
  const full = filter?.full === true;
  const requestedScenarios = filter?.scenarioIds ?? null;
  const { analysis } = useAnalysis();
  const [index, setIndex] = useState<LoadedIndex | null>(null);
  const [parts, setParts] = useState<Record<string, CellsPayload | null>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [failures, setFailures] = useState<Record<string, string>>({});
  const [peerTick, setPeerTick] = useState(0);
  const self = useRef({});
  const range = useTimeRange();
  const opened = `${analysis}|${refreshKey}`;
  const openedNow = useRef(opened);
  const [settledFor, setSettledFor] = useState("");

  useEffect(() => {
    const owner = self.current;
    listeners.set(owner, () => setPeerTick((tick) => tick + 1));
    return () => {
      listeners.delete(owner);
    };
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
        const listed = await scenarioIndex(analysis, refreshKey);
        if (!active) return;
        // The index lists n-1-only scenarios too; they have no time-series values, so the across views leave them out.
        const idx: LoadedIndex = {
          ...listed,
          allScenarios: listed.scenarios,
          scenarios: listed.scenarios.filter(
            (scenario) => scenario.qds !== false,
          ),
        };
        setIndex(idx);
        setError("");
        announce(
          idx.scenarios.map((scenario) => scenario.id).join(","),
          self.current,
        );
      } catch (failure) {
        if (active) {
          setError(loadError(failure).message);
          setLoading(false);
          setSettledFor(openedNow.current);
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [refreshKey, peerTick, analysis]);

  // The values of every scenario for the time range. The first load shows the scenarios as they arrive; a new time range
  // keeps the figures of the previous one on screen until every scenario of the new one is there and then swaps them in
  // one step: the page neither empties nor jumps, and old and new figures are never mixed.
  const shown = useRef(0);
  const valueIndex = useMemo(
    () =>
      index && full && requestedScenarios !== null
        ? {
            ...index,
            scenarios: index.scenarios.filter((s) =>
              requestedScenarios.includes(s.id),
            ),
          }
        : index,
    [index, full, requestedScenarios],
  );
  useEffect(() => {
    if (!valueIndex) return;
    let active = true;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    const progressive = shown.current === 0;
    const ids = valueIndex.scenarios.map((scenario) => scenario.id);
    const groups = full ? ids.map((id) => [id]) : scenarioGroups(ids);
    let fullCells = 0;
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
        const results = await Promise.allSettled(
          full
            ? group.map((id) => fetchComplete(id, range, controller.signal))
            : fetchCells(group, range),
        );
        if (!active) return;
        results.forEach((result, k) => {
          if (full && result.status === "fulfilled") {
            fullCells += result.value.lines.length + result.value.buses.length;
            if (fullCells > 500000) {
              const message =
                "Vollbestand über 500.000 Betriebsmittel-Szenario-Zellen. Szenarioauswahl eingrenzen.";
              failed[group[k]] = message;
              setError(message);
              next = groups.length;
              arrived(group[k], null);
              return;
            }
          }
          arrived(
            group[k],
            result.status === "fulfilled" ? result.value : null,
          );
          if (result.status === "rejected") {
            const name =
              valueIndex.scenarios.find((s) => s.id === group[k])?.name ??
              group[k];
            failed[group[k]] = `${name}: ${loadError(result.reason).message}`;
          }
        });
      }
    };
    (async () => {
      try {
        await Promise.all(
          Array.from(
            { length: Math.min(full ? 1 : CONCURRENCY, groups.length) },
            worker,
          ),
        );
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
        if (active) {
          setLoading(false);
          setSettledFor(openedNow.current);
        }
      }
    })();
    return () => {
      active = false;
      controller.abort();
      if (timer !== undefined) clearTimeout(timer);
    };
  }, [valueIndex, range, full]);

  const header = useGridFilter();
  const grid = filter?.grid === undefined ? header.grid : filter.grid;
  const kv = filter?.kv === undefined ? header.kv : filter.kv;
  const merged = useMemo(
    () =>
      valueIndex
        ? mergeCells(valueIndex, committedPrefix(valueIndex, parts))
        : null,
    [valueIndex, parts],
  );
  const scope = filter?.scope ?? header.scope;
  const data = useMemo(
    () => (merged ? applyScope(restrictToGrid(merged, grid, kv), scope) : null),
    [merged, grid, kv, scope],
  );
  const total = valueIndex
    ? valueIndex.scenarios.filter(
        (scenario) => !scope.cases.includes(scenario.id),
      ).length
    : 0;
  const failed = valueIndex
    ? valueIndex.scenarios.filter((scenario) => parts[scenario.id] === null)
        .length
    : 0;
  const scenarios = useMemo(
    () =>
      index
        ? index.allScenarios.filter(
            (scenario) => !scope.cases.includes(scenario.id),
          )
        : [],
    [index, scope],
  );
  return {
    scenarios,
    data,
    total,
    shown: data?.scenarios.length ?? 0,
    failed,
    loading,
    settled: settledFor === opened,
    error,
    failures: Object.values(failures),
  };
}
