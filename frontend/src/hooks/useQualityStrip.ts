import { useEffect, useState } from 'react';
import api from '../api/client';
import { analysisParams, useAnalysis } from './useAnalysis';
import type { Overview } from './useOutageManagement';
import type { QualityStrip } from '../util/qualityStrip';

/**
 * The quality strip of the shown analysis, loaded again whenever the results overview changes (its object keeps its
 * identity while the server reports the same results). `strip` is null until it is known.
 */
export function useQualityStrip(overview: Overview | null): { strip: QualityStrip | null; error: string } {
  const { analysis } = useAnalysis();
  const [answer, setAnswer] = useState<{ analysis: string | null; strip: QualityStrip | null; error: string } | null>(null);
  useEffect(() => {
    if (!overview) return;
    const controller = new AbortController();
    api.get<QualityStrip>('/across-scenarios/quality-strip', { params: analysisParams(analysis), signal: controller.signal })
      .then(({ data }) => setAnswer({ analysis, strip: data, error: '' }))
      .catch(() => {
        if (!controller.signal.aborted) setAnswer({ analysis, strip: null, error: 'Der Konvergenz-Status konnte nicht geladen werden.' });
      });
    return () => controller.abort();
  }, [overview, analysis]);
  // The strip of another analysis, or of a database that has become unreadable, says nothing about what is shown.
  const current = overview && answer?.analysis === analysis ? answer : null;
  return { strip: current?.strip ?? null, error: current?.error ?? '' };
}
