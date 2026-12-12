import { createContext, useContext } from 'react';

/** A new revision applies a bulk action even after a section was individually toggled. */
export interface SectionExpansion {
  revision: number;
  open?: boolean;
}

export const SectionExpansionContext = createContext<SectionExpansion & { setAll: (open: boolean) => void }>({ revision: 0, setAll: () => {} });
export const useSectionExpansion = () => useContext(SectionExpansionContext);
