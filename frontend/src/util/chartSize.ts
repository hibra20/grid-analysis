/** Height of an added chart's plot. The card grows with its content, so nothing scrolls inside it. */
export const DEFAULT_PLOT_HEIGHT = 560;
export const MIN_PLOT_HEIGHT = 280;
export const MAX_PLOT_HEIGHT = 2000;
const ROW = 24;
const AXES = 150;

export const clampPlotHeight = (height: number) => Math.round(Math.max(MIN_PLOT_HEIGHT, Math.min(MAX_PLOT_HEIGHT, height)));

/** The chosen height; charts with one line per category (matrix, ridgeline, timeline) grow until every line fits. */
export function plotHeight(chosen: number | undefined, categoryRows = 0): number {
  const height = chosen === undefined ? DEFAULT_PLOT_HEIGHT : clampPlotHeight(chosen);
  return categoryRows ? Math.max(height, categoryRows * ROW + AXES) : height;
}
