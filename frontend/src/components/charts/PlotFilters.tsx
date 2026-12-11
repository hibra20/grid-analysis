import { useEffect, useMemo, useState } from 'react';
import api from '../../api/client';
import { analysisParams, useAnalysis } from '../../hooks/useAnalysis';
import { useGridFilter } from '../../hooks/useGridFilter';
import { equipmentChoices, isPlantChart, isVoltageKind } from '../../util/across/acrossSelection';
import type { DashboardSeries, DynamicChartConfig } from '../../util/dynamicCharts';
import { gridLabel, type GridInfo } from '../../util/grids';
import type { ChartTemplate } from './chartTemplates';

interface VoltageLevel { kv: number; elements: number }

let gridCache: GridInfo[] | null = null;
let gridRequest: Promise<GridInfo[]> | null = null;
const voltageCache = new Map<string, VoltageLevel[]>();
const voltageRequests = new Map<string, Promise<VoltageLevel[]>>();

function grids(): Promise<GridInfo[]> {
  if (gridCache) return Promise.resolve(gridCache);
  gridRequest ??= api.get<GridInfo[]>('/grids')
    .then((response) => Array.isArray(response.data) ? response.data : [])
    .catch(() => [])
    .then((items) => { gridCache = items; return items; });
  return gridRequest;
}

function voltages(analysis: string | null): Promise<VoltageLevel[]> {
  const key = analysis ?? '';
  const cached = voltageCache.get(key);
  if (cached) return Promise.resolve(cached);
  const pending = voltageRequests.get(key) ?? api.get<VoltageLevel[]>('/voltage-levels', { params: analysisParams(analysis) })
    .then((response) => Array.isArray(response.data) ? response.data : [])
    .catch(() => [])
    .then((items) => { voltageCache.set(key, items); return items; });
  voltageRequests.set(key, pending);
  return pending;
}

/** Optional scope of one added plot, folded away until a filter is set: a chart shows its signals as selected. */
export default function PlotFilters({ template, config, availableSeries, onChange }: {
  template: ChartTemplate;
  config: DynamicChartConfig;
  availableSeries: DashboardSeries[];
  onChange: (config: DynamicChartConfig) => void;
}) {
  const { analysis } = useAnalysis();
  const header = useGridFilter();
  // A page-wide choice exists only where the page offers one; otherwise the plot's own choice is the only filter.
  const inherits = header.grid !== null || header.kv !== null;
  const active = [config.grid, config.kv, config.componentId || undefined, config.equipment === 'all' ? undefined : config.equipment]
    .filter((value) => value !== undefined && value !== null).length;
  const [gridOptions, setGridOptions] = useState<GridInfo[]>([]);
  const [voltageOptions, setVoltageOptions] = useState<VoltageLevel[]>([]);
  useEffect(() => {
    let active = true;
    void grids().then((items) => { if (active) setGridOptions(items); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    void voltages(analysis).then((items) => { if (active) setVoltageOptions(items); });
    return () => { active = false; };
  }, [analysis]);

  const equipmentOptions = useMemo(() => {
    const seen = new Map<string, DashboardSeries>();
    const configured = new Set(config.sourceKeys);
    for (const series of availableSeries) {
      if (configured.has(series.key) && !seen.has(series.componentId)) seen.set(series.componentId, series);
    }
    return [...seen.values()].sort((a, b) => a.componentName.localeCompare(b.componentName, 'en'));
  }, [availableSeries, config.sourceKeys]);

  const patch = (next: Partial<DynamicChartConfig>) => onChange({ ...config, ...next });
  const selectClass = 'grid-form-input grid-form-input--compact h-7 min-w-32';

  return (
    <details className="plot-filter">
    <summary>Filter dieses Diagramms (optional){active ? ` · ${active} aktiv` : ''}</summary>
    <fieldset className="plot-filter-bar">
      <legend className="sr-only">Filters for this chart</legend>
      <label className="plot-filter-bar__field">
        <span>Grid</span>
        <select
          className={selectClass}
          value={config.grid === undefined ? (inherits ? 'inherit' : '') : config.grid === null ? '' : 'grid:' + config.grid}
          onChange={(event) => patch({ grid: event.target.value === 'inherit' ? undefined : event.target.value === '' ? null : event.target.value.slice(5), componentId: null, elementMode: 'auto', elementIds: [] })}
        >
          {inherits && <option value="inherit">Analysis filter · {header.grid === null ? 'All grids' : gridLabel(header.grid)}</option>}
          <option value="">All grids</option>
          {gridOptions.map((item) => <option key={item.name} value={'grid:' + item.name}>{gridLabel(item.name)}</option>)}
        </select>
      </label>
      <label className="plot-filter-bar__field">
        <span>Voltage</span>
        <select
          className={selectClass}
          value={config.kv === undefined ? (inherits ? 'inherit' : '') : config.kv ?? ''}
          onChange={(event) => patch({ kv: event.target.value === 'inherit' ? undefined : event.target.value ? Number(event.target.value) : null, componentId: null, elementMode: 'auto', elementIds: [] })}
        >
          {inherits && <option value="inherit">Analysis filter · {header.kv === null ? 'All levels' : header.kv + ' kV'}</option>}
          <option value="">All levels</option>
          {voltageOptions.map((item) => <option key={item.kv} value={item.kv}>{item.kv} kV</option>)}
        </select>
      </label>
      {template.scenarioLevel ? (
        <label className="plot-filter-bar__field">
          <span>Equipment</span>
          {isVoltageKind(template.kind) || config.metric === 'voltage' ? (
            <select className={selectClass} value="busbar" disabled><option value="busbar">Busbars</option></select>
          ) : (
            <select
              className={selectClass}
              value={isPlantChart(template.kind, config.metric) ? 'generator' : config.equipment ?? 'all'}
              disabled={isPlantChart(template.kind, config.metric)}
              onChange={(event) => patch({ equipment: event.target.value as NonNullable<DynamicChartConfig['equipment']>, elementMode: 'auto', elementIds: [] })}
            >
              {equipmentChoices(template.kind, config.metric).map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
            </select>
          )}
        </label>
      ) : (
        <label className="plot-filter-bar__field">
          <span>Equipment</span>
          <select
            className={selectClass}
            value={config.componentId ?? ''}
            onChange={(event) => patch({ componentId: event.target.value || null })}
          >
            <option value="">All configured</option>
            {equipmentOptions.map((series) => (
              <option key={series.componentId} value={series.componentId}>
                {series.componentName}{series.nominalKv ? ` · ${series.nominalKv} kV` : ''}
              </option>
            ))}
          </select>
        </label>
      )}
    </fieldset>
    </details>
  );
}
