import { useCallback, useMemo, useState, type ReactNode } from 'react';
import { ScenarioSelectionContext } from '../hooks/useScenarioSelection';
import { readParam, writeParam } from '../util/shareLink';
import { useAnalysis } from '../hooks/useAnalysis';
const readComparisons = () => { try { const raw = readParam('comparisons'); if (raw === null) return null; const ids: unknown = JSON.parse(raw); return Array.isArray(ids) ? ids.filter((x): x is string => typeof x === 'string') : null; } catch { return null; } };
export default function ScenarioSelectionProvider({ children }: { children: ReactNode }) {
  const { analysis } = useAnalysis();
  const [selection, setSelection] = useState(() => ({ analysis, scenario: readParam('scenario'), reference: readParam('reference'), comparisons: readComparisons() }));
  const [resolution, setResolutionState] = useState(() => [60,240,1440].includes(Number(readParam('resolution'))) ? Number(readParam('resolution')) : 0);
  // A selection belongs to one calculation: after switching it, the old scenario ids no longer exist.
  const current = useMemo(() => selection.analysis === analysis ? selection : { analysis, scenario: null, reference: null, comparisons: null }, [selection, analysis]);
  const setScenario = useCallback((scenario: string | null) => { setSelection(s => ({ ...(s.analysis === analysis ? s : { analysis, reference: null, comparisons: null }), scenario })); writeParam('scenario', scenario); }, [analysis]);
  const setReference = useCallback((reference: string | null) => { setSelection(s => ({ ...(s.analysis === analysis ? s : { analysis, scenario: null, comparisons: null }), reference })); writeParam('reference', reference); }, [analysis]);
  const setComparisons = useCallback((comparisons: string[] | null) => { setSelection(s => ({ ...(s.analysis === analysis ? s : { analysis, scenario: null, reference: null }), comparisons })); writeParam('comparisons', comparisons === null ? null : JSON.stringify(comparisons)); }, [analysis]);
  const setResolution = useCallback((minutes: number) => { setResolutionState(minutes); writeParam('resolution', minutes || null); }, []);
  const value = useMemo(() => ({ ...current, resolution, setScenario, setReference, setComparisons, setResolution }), [current, resolution, setScenario, setReference, setComparisons, setResolution]);
  return <ScenarioSelectionContext.Provider value={value}>{children}</ScenarioSelectionContext.Provider>;
}
