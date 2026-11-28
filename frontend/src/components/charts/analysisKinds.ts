import type { ChartKind } from './chartTemplates';

export const ANALYSIS_KIND: Partial<Record<ChartKind, string>> = {
  overlay: 'timeSeries', histogram: 'histogram', durationCurve: 'duration', boxplot: 'distribution',
  correlationScatter: 'correlation', correlationMatrix: 'matrix', exceedance: 'exceedance',
  acrossLoading: 'loading', acrossVoltage: 'voltage', acrossLodf: 'lodf',
  fan: 'fan', calendar: 'calendar', timeline: 'timeline', episodes: 'episodes', ridgeline: 'ridgeline',
  ramp: 'ramp', quadrant: 'quadrant', contingencyHeatmap: 'contingency', pareto: 'pareto',
  waterfall: 'waterfall', costDuration: 'costDuration', frontier: 'frontier',
};
