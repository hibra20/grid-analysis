import { loadLocalView, saveLocalView } from '../savedView.ts';
import type { DashboardChartConfig, DynamicChartConfig } from '../dynamicCharts.ts';
import type { TimeRange } from '../timeRange.ts';

export interface MapChartSelection {
  analysis: string | null;
  element: string;
  scenario: string;
  metric: NonNullable<DynamicChartConfig['metric']>;
  range: TimeRange;
}
export function mapChartKey(selection: MapChartSelection): string {
  return JSON.stringify([selection.analysis, selection.element, selection.scenario, selection.metric, selection.range.from, selection.range.to]);
}
export function hasSavedMapChart(key: string): boolean {
  return !!loadLocalView()?.charts.some(chart => savedSelectionKey(chart) === key);
}
function savedSelectionKey(chart: DashboardChartConfig): string | null {
  const config=chart.config;
  if (chart.templateId!=='scenario-timeseries' || config.elementMode!=='selected' || config.analysisId===undefined || !config.timeRange || !config.metric ||
    config.aggregation!==undefined || (config.rollingMinutes??0)!==0 || config.grid!=null || config.kv!=null ||
    config.elementIds?.length!==1 || config.scenarioIds?.length!==1) return null;
  return mapChartKey({analysis:config.analysisId,element:config.elementIds[0],scenario:config.scenarioIds[0],metric:config.metric,range:config.timeRange});
}
export function saveMapChart(selection: MapChartSelection): 'saved' | 'existing' | 'error' {
  const view = loadLocalView() ?? { v: 1 as const, fac: null, cmp: null, mt: '', series: [], charts: [] };
  const key = mapChartKey(selection);
  if (view.charts.some(chart => savedSelectionKey(chart) === key)) return 'existing';
  return saveLocalView({ ...view, charts: [...view.charts, {
    id: `map-series-${crypto.randomUUID()}`, templateId: 'scenario-timeseries', config: {
      sourceKeys: [], elementMode: 'selected', elementIds: [selection.element], scenarioIds: [selection.scenario],
      metric: selection.metric, analysisId: selection.analysis, timeRange: { ...selection.range },
      grid: null, kv: null, highlightViolations: true,
    },
  }] }) ? 'saved' : 'error';
}
