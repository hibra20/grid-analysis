export interface PlotBounds { width: number; height: number }
export interface PlotRect extends PlotBounds { x: number; y: number }

export function mapPlotColor(slot: number, palette: string[], isLight: boolean): string {
  return palette[slot] ?? `hsl(${Math.round(slot * 137.508) % 360} 48% ${isLight ? 38 : 68}%)`;
}

/** Keep the complete window reachable after a viewport resize or a fullscreen transition. */
export function fitMapPlot(rect: PlotRect, bounds: PlotBounds): PlotRect {
  const width = Math.min(Math.max(320, rect.width), Math.max(0, bounds.width));
  const height = Math.min(Math.max(280, rect.height), Math.max(0, bounds.height));
  return {
    width, height,
    x: Math.max(0, Math.min(rect.x, bounds.width - width)),
    y: Math.max(0, Math.min(rect.y, bounds.height - height)),
  };
}
