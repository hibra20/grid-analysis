import { useEffect, useMemo, useState } from 'react';
import { gridlens, type SweepIndex } from '../api/gridlens';
import type { N1Pairs } from '../api/views';
import { useAnalysis } from './useAnalysis';

export type Sweep = N1Pairs['kind'];
const readableSweep = ({ status }: { status: string }) => status === 'completed' || status === 'incomplete';

/** Which n-1 sweep a chart shows: the scenarios of the calculation with their sweeps, and the chosen one of each. */
export function useN1Sweep({ scenarioIds, preferred = null, excludedScenarioIds, refreshKey = 0 }: {
  scenarioIds?: readonly string[];
  /** The globally chosen scenario: shown first until the chart's own picker chooses another one. */
  preferred?: string | null;
  excludedScenarioIds?: readonly string[];
  refreshKey?: number;
}) {
  const { analysis } = useAnalysis();
  const [indexState, setIndexState] = useState<{ analysis: string | null; data: SweepIndex | null; error: string } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const data = await gridlens.sweeps(analysis, controller.signal);
        if (controller.signal.aborted) return;
        setIndexState({ analysis, data, error: '' });
        if (data.status === 'importing' || data.status === 'evaluating') timer = setTimeout(load, 3000);
      } catch {
        if (!controller.signal.aborted) setIndexState({ analysis, data: null, error: 'The n-1 case list could not be loaded.' });
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [analysis, refreshKey]);
  const index = indexState?.analysis === analysis ? indexState : null;
  const scenarios = useMemo(() => {
    const chosen = new Set(scenarioIds ?? []);
    const excluded = new Set(excludedScenarioIds);
    return (index?.data?.scenarios ?? [])
      .filter(s => !excluded.has(s.id) && (!chosen.size || chosen.has(s.id)))
      .map(s => ({ ...s, label: `${s.case_id} · ${s.name}` }));
  }, [index, scenarioIds, excludedScenarioIds]);
  const [picked, setPicked] = useState<string | null>(null);
  const [pickedSweep, setSweep] = useState<Sweep | null>(null);
  const pickedCase = scenarios.find(s => s.id === picked);
  const preferredCase = scenarios.find(s => s.id === preferred);
  const scenarioItem = pickedCase ?? preferredCase ?? scenarios.find(s => s.sweeps.some(readableSweep)) ?? scenarios[0];
  const available = scenarioItem?.sweeps ?? [];
  const sweep: Sweep = pickedSweep && available.some((s) => s.kind === pickedSweep) ? pickedSweep
    : available.some((s) => s.kind === "(n-1)'") ? "(n-1)'" : 'n-1';
  const native = available.find((s) => s.kind === sweep);
  return {
    index, scenarios, scenarioItem, scenario: scenarioItem?.id ?? null, setPicked, available, sweep, setSweep, native,
    readable: native !== undefined && readableSweep(native),
    /** The globally chosen scenario has no n-1 result here, so another one is shown. */
    replaced: Boolean(preferred && !preferredCase && !pickedCase),
  };
}

export type N1SweepChoice = ReturnType<typeof useN1Sweep>;
