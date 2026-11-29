import { createContext, useContext } from "react";
export interface SimulationSelection {
  time: number | null;
  setTime: (time: number) => void;
  syncCharts: boolean;
  setSyncCharts: (sync: boolean) => void;
}
export const SimulationTimeContext = createContext<SimulationSelection>({
  time: null,
  setTime: () => {},
  syncCharts: false,
  setSyncCharts: () => {},
});
export const useSimulationTime = () => useContext(SimulationTimeContext);
