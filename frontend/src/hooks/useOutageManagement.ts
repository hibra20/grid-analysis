import { useEffect, useMemo, useRef, useState } from 'react';
import api from '../api/client';
import type { PfProgress } from '../util/progress';
import { analysisParams, useAnalysis } from './useAnalysis';
import type { ResultProvenance, ResultScenario } from '../util/resultProvenance';

export interface Job { id: string; status: string; name?: string | null; message?: string }
export interface Overview { catalog: ResultProvenance | null; scenarios: ResultScenario[]; database_path: string; jobs?: Job[]; progress?: PfProgress | null; }
export type OutageOverview = { overview: Overview | null; error: string };

/**
 * The calculation context of the results (model, study case, PowerFactory version, period) and the script's
 * progress, polled every 3 s. One poll feeds both views below: the progress notes (top of the assessment) and the
 * context card (scenario information).
 */
export function useOutageManagement(onResultsChanged: () => void): OutageOverview {
  const { analysis } = useAnalysis();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState('');
  const callback = useRef(onResultsChanged);
  // null until the first answer: that one is the starting point, not a change worth refreshing everything for.
  const scenarioIds = useRef<string | null>(null);
  // Tag of the overview shown. The server answers an unchanged overview with 304, which the browser hands on as the
  // cached answer with the same tag: then nothing is set and nothing re-renders.
  const shownTag = useRef<string | null>(null);
  useEffect(() => { callback.current = onResultsChanged; }, [onResultsChanged]);
  useEffect(() => {
    let active = true;
    // Another analysis is a new starting point, not a change of results.
    scenarioIds.current = null;
    shownTag.current = null;
    async function refresh() {
      try {
        const { data, headers } = await api.get<Overview>('/outage-management', { params: analysisParams(analysis) });
        if (!active) return;
        const tag = typeof headers.etag === 'string' ? headers.etag : null;
        if (tag !== null && tag === shownTag.current) { setError(''); return; }
        shownTag.current = tag;
        setOverview(data); setError('');
        const ids = data.scenarios.map(s => s.id).join(',');
        const changed = scenarioIds.current !== null && ids !== scenarioIds.current;
        scenarioIds.current = ids;
        if (changed) callback.current();
      } catch { if (active) setError('The results database could not be loaded.'); }
    }
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, [analysis]);
  return useMemo(() => ({ overview, error }), [overview, error]);
}

