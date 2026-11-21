import { createContext } from 'react';

/** Texts of the column filter dropdown; the network page is German, the dashboard English. */
export const FILTER_TEXTS = {
  en: {
    sortUpNumber: 'Sort smallest to largest', sortDownNumber: 'Sort largest to smallest', sortUpText: 'Sort A to Z', sortDownText: 'Sort Z to A',
    clear: (label: string) => `Clear filter from “${label}”`, from: 'from (≥)', to: 'to (≤)', any: 'any', search: 'Search',
    all: '(Select all)', allResults: '(Select all search results)', empty: '(Empty)', blanks: 'Include empty cells',
    cancel: 'Cancel', ok: 'OK', filter: 'Filter', active: 'active', clearAll: 'Clear all filters',
    status: (shown: string, total: string, noun: string, n: number) => `${shown} of ${total} ${noun} · ${n} column filter${n > 1 ? 's' : ''}`,
  },
  de: {
    sortUpNumber: 'Nach Größe sortieren (aufsteigend)', sortDownNumber: 'Nach Größe sortieren (absteigend)', sortUpText: 'Von A bis Z sortieren', sortDownText: 'Von Z bis A sortieren',
    clear: (label: string) => `Filter löschen aus „${label}“`, from: 'von (≥)', to: 'bis (≤)', any: 'beliebig', search: 'Suchen',
    all: '(Alle auswählen)', allResults: '(Alle Suchergebnisse auswählen)', empty: '(Leer)', blanks: 'Leere Zellen einschließen',
    cancel: 'Abbrechen', ok: 'OK', filter: 'Filtern', active: 'aktiv', clearAll: 'Alle Filter löschen',
    status: (shown: string, total: string, noun: string, n: number) => `${shown} von ${total} ${noun} · ${n} Spaltenfilter`,
  },
};
export type FilterTexts = typeof FILTER_TEXTS.en;
export const FilterLanguage = createContext<FilterTexts>(FILTER_TEXTS.en);
