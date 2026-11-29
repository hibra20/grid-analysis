import { useCallback, useMemo, useState, type ReactNode } from "react";
import { SimulationTimeContext } from "../hooks/useSimulationTime";
import { readParam, writeParam } from "../util/shareLink";

export default function SimulationTimeProvider({
  children,
}: {
  children: ReactNode;
}) {
  const [time, setValue] = useState<number | null>(() => {
    const value = readParam("t");
    return value !== null && Number.isSafeInteger(Number(value))
      ? Number(value)
      : null;
  });
  const [syncCharts, setSync] = useState(() => {
    try {
      return localStorage.getItem("gridlens-sync-charts") === "1";
    } catch {
      return false;
    }
  });
  const setTime = useCallback((value: number) => {
    if (Number.isSafeInteger(value)) {
      setValue(value);
      writeParam("t", value);
    }
  }, []);
  const setSyncCharts = useCallback((value: boolean) => {
    setSync(value);
    try {
      localStorage.setItem("gridlens-sync-charts", value ? "1" : "0");
    } catch {
      /* local session only */
    }
  }, []);
  const value = useMemo(
    () => ({ time, setTime, syncCharts, setSyncCharts }),
    [time, setTime, syncCharts, setSyncCharts],
  );
  return (
    <SimulationTimeContext.Provider value={value}>
      {children}
    </SimulationTimeContext.Provider>
  );
}
