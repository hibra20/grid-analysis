import { useEffect, useMemo, useRef, useState } from 'react';
import api from '../api/client';
import type { PfProgress } from '../util/progress';
import { analysisParams, useAnalysis } from './useAnalysis';
import { databaseProblem, type DatabaseProblem } from '../util/databaseProblem';
import type { ResultProvenance, ResultScenario } from '../util/resultProvenance';

export interface Job { id: string; status: string; name?: string | null; message?: string }
export interface Overview { catalog: ResultProvenance | null; scenarios: ResultScenario[]; database_path: string; jobs?: Job[]; progress?: PfProgress | null; }
/** `problem` is set when the results database is of another schema version or not a results file (HTTP 409): the
 *  notice names its path, versions and the fix; `error` then holds the same as a single line. */
export type OutageOverview = { overview: Overview | null; error: string; problem: DatabaseProblem | null };

/**
 * The calculation context of the results (model, study case, PowerFactory version, period) and the script's
 * progress, polled every 3 s. One poll feeds both views below: the progress notes (top of the assessment) and the
 * context card (assessment overview).
 */
export function useOutageManagement(onResultsChanged: () => void): OutageOverview {
  const { analysis } = useAnalysis();
  const [snapshot, setSnapshot] = useState<{ analysis: string | null; overview: Overview } | null>(null);
  const [failure, setFailure] = useState<{ analysis: string | null; message: string; problem: DatabaseProblem | null } | null>(null);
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
        setFailure(null);
        if (tag !== null && tag === shownTag.current) return;
        shownTag.current = tag;
        setSnapshot({ analysis, overview: data });
        const ids = data.scenarios.map(s => s.id).join(',');
        const changed = scenarioIds.current !== null && ids !== scenarioIds.current;
        scenarioIds.current = ids;
        if (changed) callback.current();
      } catch (failed) {
        const problem = databaseProblem(failed);
        if (active) setFailure({ analysis, problem, message: problem ? problem.message : 'The results database could not be loaded.' });
      }
    }
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, [analysis]);
  const overview = snapshot?.analysis === analysis ? snapshot.overview : null;
  const error = failure?.analysis === analysis ? failure.message : '';
  const problem = failure?.analysis === analysis ? failure.problem : null;
  return useMemo(() => ({ overview, error, problem }), [overview, error, problem]);
}

