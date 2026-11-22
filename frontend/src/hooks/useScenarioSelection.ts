import { createContext, useContext } from 'react';
export interface ScenarioSelection {
  scenario: string | null; setScenario: (id: string | null) => void;
  reference: string | null; setReference: (id: string | null) => void;
  comparisons: string[] | null; setComparisons: (ids: string[] | null) => void;
  resolution: number; setResolution: (minutes: number) => void;
}
export const ScenarioSelectionContext = createContext<ScenarioSelection>({ scenario: null, setScenario: () => {}, reference: null, setReference: () => {}, comparisons: null, setComparisons: () => {}, resolution: 0, setResolution: () => {} });
export const useScenarioSelection = () => useContext(ScenarioSelectionContext);
