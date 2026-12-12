import { useCallback, useState } from 'react';
import type { MapElement } from '../util/map/mapFilter';

export interface MapPlot {
  elementId: string;
  name: string;
  className: string | null;
  slot: number;
  minimized: boolean;
}

export function useMapPlots(analysis: string | null) {
  const [state, setState] = useState<{ analysis: string | null; plots: MapPlot[] }>({ analysis, plots: [] });
  const plots = state.analysis === analysis ? state.plots : [];
  const open = useCallback((element: MapElement) => {
    setState(old => {
      const current = old.analysis === analysis ? old.plots : [];
      const existing = current.find(plot => plot.elementId === element[0]);
      let slot = 0;
      while (current.some(plot => plot.slot === slot)) slot++;
      const plot = existing ? { ...existing, minimized: false } : {
        elementId: element[0], name: element[1], className: element[4], slot, minimized: false,
      };
      return { analysis, plots: [...current.filter(item => item.elementId !== plot.elementId), plot] };
    });
  }, [analysis]);
  const activate = useCallback((id: string) => {
    setState(old => {
      if (old.analysis !== analysis) return old;
      const plot = old.plots.find(item => item.elementId === id);
      if (!plot || (old.plots.at(-1) === plot && !plot.minimized)) return old;
      return { analysis, plots: [...old.plots.filter(item => item !== plot), { ...plot, minimized: false }] };
    });
  }, [analysis]);
  const minimize = useCallback((id: string) => setState(old => old.analysis !== analysis ? old : ({
    analysis, plots: old.plots.map(plot => plot.elementId === id ? { ...plot, minimized: true } : plot),
  })), [analysis]);
  const close = useCallback((id: string) => setState(old => old.analysis !== analysis ? old : ({
    analysis, plots: old.plots.filter(plot => plot.elementId !== id),
  })), [analysis]);
  const setAllMinimized = useCallback((minimized: boolean) => setState(old => old.analysis !== analysis ? old : ({
    analysis, plots: old.plots.map(plot => ({ ...plot, minimized })),
  })), [analysis]);
  return { plots, open, activate, minimize, close, setAllMinimized };
}
