import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { analysisParams, useAnalysis } from '../hooks/useAnalysis';
import { DataValidationContext } from '../hooks/useDataValidation';
import { isValidationReport, loadError, type ValidationReport } from '../util/loadError';
import { DatabaseLoadFeedback } from './DataValidationStatus';

export default function DataValidationProvider({ children }: { children: ReactNode }) {
  const { analysis } = useAnalysis();
  const [revision, setRevision] = useState(0);
  const [failedAttempt, rememberFailure] = useState<ValidationReport | null>(null);
  const [state, setState] = useState<{ analysis: string | null; revision: number; report: ValidationReport | null; error: string } | null>(null);
  const refresh = useCallback(() => setRevision(n => n + 1), []);
  useEffect(() => {
    const controller = new AbortController();
    import('../api/client').then(({ default: api }) => api.get<unknown>('/validation', { params: analysisParams(analysis), signal: controller.signal }))
      .then(({ data }) => {
        if (!isValidationReport(data)) throw new Error('API-Fehler: Das Backend hat keinen gültigen Validierungsbericht geliefert.');
        if (!controller.signal.aborted) setState({ analysis, revision, report: data, error: '' });
      })
      .catch(failure => {
        if (controller.signal.aborted) return;
        const error = loadError(failure);
        setState({ analysis, revision, report: error.report ?? null, error: error.message });
      });
    return () => controller.abort();
  }, [analysis, revision]);
  // A selection change hides previous results synchronously, before the next effect/request starts.
  const current = state?.analysis === analysis && state.revision === revision ? state : null;
  const value = useMemo(() => ({
    report: current?.report ?? null, failedAttempt, pending: current === null, error: current?.error ?? '',
    canDisplay: !!current?.report && current.report.status !== 'invalid' && !current.error,
    refresh, rememberFailure,
  }), [current, failedAttempt, refresh]);
  return <DataValidationContext.Provider value={value}>{children}<DatabaseLoadFeedback/></DataValidationContext.Provider>;
}
