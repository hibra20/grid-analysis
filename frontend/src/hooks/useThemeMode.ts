import { useEffect, useState } from "react";
import {
  applyGridThemeMode,
  storedThemeMode,
  type ThemeMode,
} from "../util/theme";

/** All theme controls follow the same persisted mode, including changes from another tab. */
export function useThemeMode() {
  const [mode, setMode] = useState(storedThemeMode);
  useEffect(() => applyGridThemeMode(mode), [mode]);
  useEffect(() => {
    const update = () => setMode(storedThemeMode());
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-grid-theme-mode"],
    });
    window.addEventListener("storage", update);
    return () => {
      observer.disconnect();
      window.removeEventListener("storage", update);
    };
  }, []);
  const change = (next: ThemeMode) => {
    applyGridThemeMode(next)();
    setMode(next);
  };
  return [mode, change] as const;
}
