import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { useSectionExpansion } from './useSectionExpansion';
import { loadPageView, saveSection } from '../util/pageView';

/** Stable parent identity keeps cards with the same title independent (workspaces and added charts). */
export const CollapseScopeContext = createContext('');

/** One state model for individual toggles, persisted choices and repeated expand/collapse-all actions. */
export function useCollapsible(defaultOpen: boolean, key: string) {
  const bulk = useSectionExpansion();
  const scope = useContext(CollapseScopeContext);
  const storageKey = scope ? `${scope}/${key}` : key;
  const [selection, setSelection] = useState(() => {
    const savedSections = loadPageView(window.location.pathname).sections;
    const saved = savedSections[storageKey] ?? savedSections[key];
    return saved === undefined ? { revision: -1, open: defaultOpen } : { revision: 0, open: saved };
  });
  const open = selection.revision === bulk.revision ? selection.open : (bulk.open ?? defaultOpen);
  const setOpen = useCallback((value: boolean) => setSelection({ revision: bulk.revision, open: value }), [bulk.revision]);
  useEffect(() => { saveSection(window.location.pathname, storageKey, open); }, [storageKey, open]);
  return [open, setOpen] as const;
}
