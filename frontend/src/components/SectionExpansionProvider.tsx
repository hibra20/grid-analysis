import { useCallback, useMemo, useState, type ReactNode } from 'react';
import { SectionExpansionContext, type SectionExpansion } from '../hooks/useSectionExpansion';
import { loadPageView, saveBulkSections } from '../util/pageView';

/** The main dashboard, charts and map use the same controls, with choices kept separately per page. */
export default function SectionExpansionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SectionExpansion>(() => ({ revision: 0, open: loadPageView(window.location.pathname).bulk }));
  const setAll = useCallback((open: boolean) => {
    saveBulkSections(window.location.pathname, open);
    setState(previous => ({ revision: previous.revision + 1, open }));
  }, []);
  const value = useMemo(() => ({ ...state, setAll }), [state, setAll]);
  return <SectionExpansionContext.Provider value={value}>{children}</SectionExpansionContext.Provider>;
}
