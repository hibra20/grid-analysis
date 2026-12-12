import { useEffect, useState } from 'react';
import api from '../api/client';
import SearchableDropdown from './SearchableDropdown';
import { UNASSIGNED, useAnalysis, type AnalysisInfo } from '../hooks/useAnalysis';
import { loadError } from '../util/loadError';

const when = (iso: string | null) => {
  if (!iso) return '';
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('en-GB', { dateStyle: 'short', timeStyle: 'short' });
};

const analysisLabel = (a: AnalysisInfo) => {
  if (a.id === UNASSIGNED) return `Earlier results (${a.scenarios} scenarios)`;
  const status = a.status === 'complete' ? '' : ` · ${a.status}`;
  // The run id is the stamp of the kept result objects in PowerFactory (OA_<run id>): unique per run.
  const run = a.native_run_id ? ` · run ${a.native_run_id}` : '';
  return `${a.name ? `${a.name} · ` : ''}${when(a.created_at)}${run} · ${[a.project, a.study_case].filter(Boolean).join(' / ')} · ${a.scenarios} cases${status}`;
};

/** Analysis dropdown of the dashboard header; empty selection = the newest analysis. */
export default function AnalysisPicker({ refreshKey, label = 'Calculation', placeholder = '- Newest calculation -' }: {
  refreshKey: number; label?: string; placeholder?: string;
}) {
  const { analysis, setAnalysis } = useAnalysis();
  const [analyses, setAnalyses] = useState<AnalysisInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    api.get<{ analyses: AnalysisInfo[] }>('/analyses')
      .then((response) => {
        if (!Array.isArray(response.data?.analyses)) throw new Error('API-Fehler: Die Analyseliste hat eine unerwartete Struktur.');
        if (active) setAnalyses(response.data.analyses);
      })
      .catch(failure => {
        if (!active) return;
        const explained = loadError(failure);
        setAnalyses([]);
        // Under the dropdown only the cause; the steps to fix it are in the large notice of the page.
        setError(explained.problem?.message ?? explained.message);
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [refreshKey]);

  // Keep an explicit missing selection: validation explains it instead of silently showing another analysis.

  return (
    <div><SearchableDropdown
      label={label}
      items={analyses}
      idOf={(a) => a.id}
      labelOf={analysisLabel}
      value={analysis}
      onChange={setAnalysis}
      placeholder={placeholder}
      emptyHint="No analysis in this database"
      loading={loading}
      loadingLabel="Loading analyses"
      className="min-w-[260px]"
    />{error && <p role="alert" className="ab-sub">{error}</p>}</div>
  );
}
