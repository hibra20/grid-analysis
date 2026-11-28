import { TEMPLATE_ALIASES } from '../components/charts/chartTemplates.ts';
import type { DashboardChartConfig } from './dynamicCharts.ts';

/** Preserve source choices and original settings when retiring or consolidating a template. */
export function migrateChart(chart: DashboardChartConfig): DashboardChartConfig {
  const target = TEMPLATE_ALIASES[chart.templateId];
  if (!target) {
    if(chart.config.boxplotGroupBy&&!chart.config.groupBy)return {...chart,config:{...chart.config,groupBy:chart.config.boxplotGroupBy==='weekday_weekend'?'daytype':chart.config.boxplotGroupBy}};
    return chart;
  }
  const config = { ...chart.config, legacy: chart.config.legacy ?? { templateId: chart.templateId, config: { ...chart.config } } };
  switch (chart.templateId) {
    case 'across-overload-time': config.metric='loading'; config.analysisMode='default'; config.migrationNotes=['Die frühere Überlastungsdauer wird als zeitgewichtete Calendar Heatmap fortgeführt.']; break;
    case 'aggregated-trend': config.aggregation ??= 'AVG'; break;
    case 'rolling-envelope': config.rollingMinutes = config.resolutionMinutes ?? 60; break;
    case 'multi-threshold-lines': config.highlightViolations = true; break;
    case 'voltage-compliance': config.showBand = true; config.metric = 'voltage'; break;
    case 'across-delta': config.analysisMode = 'delta'; config.elementMode = 'selected'; break;
    case 'across-voltage-delta': config.analysisMode = 'delta'; break;
    case 'across-lodf-bars': config.analysisMode = 'bars'; break;
    case 'correlation-scatter-3d': config.analysisMode = 'colour'; break;
    case 'correlation-scatter-3d-view':
      config.analysisMode = 'colour';
      config.migrationNotes = ['Die 3D-Ansicht wurde in einen 2D-Scatterplot mit dritter Farbmessgröße überführt. Die ursprüngliche Konfiguration bleibt gespeichert.'];
      break;
    case 'anomaly-score':
      config.migrationNotes = ['Die z-Wert-Vorlage ist entfallen. Angezeigt werden die unveränderten Zeitreihen. Die ursprünglichen Einstellungen bleiben gespeichert.'];
      break;
  }
  return { ...chart, templateId: target, config };
}
