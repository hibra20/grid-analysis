import { lazy, memo, Suspense, useDeferredValue, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, LineChart } from 'echarts/charts';
import { DataZoomComponent, GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { useScenarioSelection } from '../../hooks/useScenarioSelection';
import { courseResolution } from '../../util/courseResolution';
import { views, utc, type ScenarioTimes, type Snapshot, type ViewMetric } from '../../api/views';
import ReactECharts from '../charts/ReactECharts';
import { useChartTheme } from '../../hooks/useChartTheme';
import { useGridFilter } from '../../hooks/useGridFilter';
import { readAcrossColors, withAlpha } from '../../util/acrossColors';
import { SUMMARY_IDS } from '../../util/acrossScenarios';
import { downloadText, fileSafe, toCsv } from '../../util/csv';
import { SectionCard } from '../across/shared';
import { setTimeRange, useTimeRange } from '../../hooks/useTimeRange';
import { inRange, zoomedRange, type TimeRange } from '../../util/timeRange';
import RestoreDialog from './RestoreDialog';
import TableFilter from '../TableFilter';
import FilterTh, { FilterStatus } from '../table/FilterTh';
import { useColumnFilters } from '../../hooks/useColumnFilters';
import type { ColumnDef } from '../../util/columnFilter';
import { filterRows } from '../../util/textFilter';
import CoffeeLoader from '../ui/CoffeeLoader';
// The map is optional: its code, its SVG and its values load only while it is shown.
const NetworkMap = lazy(() => import('./NetworkMap'));
const MAP_KEY = 'oa.networkMap.visible';

/** Whether this browser shows the network map (off by default, so the dashboard stays as fast as without it). */
function readMapVisible(): boolean {
  try {
    return window.localStorage.getItem(MAP_KEY) === '1';
  } catch {
    return false;
  }
}

echarts.use([LineChart, BarChart, GridComponent, LegendComponent, TooltipComponent, MarkAreaComponent, MarkLineComponent, DataZoomComponent, CanvasRenderer]);

const PAGE = 50;
type SnapshotRow = Snapshot['rows'][number];
const STATE_TEXT: Record<string, string> = { value: '', outaged: 'switched off' };
const stateText = (state: string) => STATE_TEXT[state] ?? 'no valid value';
const COLUMNS: ColumnDef<SnapshotRow>[] = [
  { key: 'name', label: 'Element', type: 'text', value: (r) => r.name },
  { key: 'class', label: 'Class', type: 'text', value: (r) => r.class_name },
  { key: 'grid', label: 'Grid', type: 'text', value: (r) => r.grid },
  { key: 'kv', label: 'kV', type: 'number', value: (r) => r.nominal_kv },
  { key: 'ref', label: 'REF', type: 'number', value: (r) => r.ref },
  { key: 'value', label: 'Scenario', type: 'number', value: (r) => r.value },
  { key: 'delta', label: 'Δ', type: 'number', value: (r) => r.delta },
  { key: 'upper', label: 'Limit', type: 'number', value: (r) => r.upper },
  { key: 'state', label: 'State', type: 'text', value: (r) => stateText(r.state) },
];
/**
 * With a text or column filter (or a column sort) every element of the time is loaded once and filtered here;
 * the server pages unfiltered rows, worst first.
 */
const EVERY_ELEMENT = 100_000;
const fmt = (metric: ViewMetric, v: number | null | undefined) =>
  v === null || v === undefined ? '–' : metric === 'loading' ? `${v.toFixed(1)} %` : `${v.toFixed(3)} p.u.`;

/**
 * The network of one scenario at one time: over the whole period the worst value and the number of violations per
 * time (scenario against REF), the most critical times, and for one chosen time every element with its REF value,
 * scenario value and change, worst first. Everything follows the grid and voltage level of the header.
 */
export default memo(function TimePointView({ scenarioId, label, refreshKey, onPickAsset }: {
  scenarioId: string; label: string; refreshKey: number;
  /** A click on an element of the network map: show it in the asset view. */
  onPickAsset?: (elementId: string) => void;
}) {
  const theme = useChartTheme();
  const colors = useMemo(() => readAcrossColors(theme.isLight), [theme.isLight]);
  const { grid, kv, scope } = useGridFilter();
  const scopeKey = JSON.stringify(scope);
  const [metric, setMetric] = useState<ViewMetric>('loading');
  const [times, setTimes] = useState<{ id: string; data: ScenarioTimes } | null>(null);
  const [chosen, setChosen] = useState<{ id: string; t: number } | null>(null);
  const [snapshot, setSnapshot] = useState<{ key: string; data: Snapshot } | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const [query, setQuery] = useState('');
  const filterText = useDeferredValue(query.trim());
  const [everything, setEverything] = useState<{ key: string; data: Snapshot } | null>(null);
  const [error, setError] = useState('');
  const [mapVisible, setMapVisible] = useState(readMapVisible);
  const toggleMap = () => setMapVisible((visible) => {
    try {
      window.localStorage.setItem(MAP_KEY, visible ? '0' : '1');
    } catch {
      // Without storage the choice holds for this page only.
    }
    return !visible;
  });
  const range = useTimeRange();
  const { resolution } = useScenarioSelection();
  const courseKey = `${scenarioId}|${range.from}|${range.to}|${resolution}|${grid}|${kv}|${scopeKey}`;
  // The span the course chart is zoomed to, offered as the time range (then loaded at full resolution).
  const [zoom, setZoom] = useState<{ key: string; range: TimeRange } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    views.times(scenarioId, range, controller.signal, { grid, kv, scope })
      .then((data) => { setTimes({ id: courseKey, data: courseResolution(data, resolution) }); setError(''); })
      .catch(() => { if (!controller.signal.aborted) setError('The time course could not be loaded.'); });
    return () => controller.abort();
  }, [courseKey, scenarioId, range, refreshKey, grid, kv, scope, resolution]);

  const data = times?.id === courseKey ? times.data : null;
  const zoomed = zoom?.key === courseKey ? zoom.range : null;
  // The chosen time of this scenario (while inside the time range), else its most critical one.
  const t = chosen?.id === scenarioId && inRange(range, chosen.t) ? chosen.t : data?.critical[0] ?? data?.times[0] ?? null;
  const key = `${scenarioId}|${t}|${metric}|${grid}|${kv}|${scopeKey}|${limit}`;

  useEffect(() => {
    if (t === null) return;
    const controller = new AbortController();
    views.snapshot(scenarioId, t, metric, { limit, offset: 0 }, { grid, kv, scope }, controller.signal)
      .then((result) => setSnapshot({ key, data: result }))
      .catch(() => { if (!controller.signal.aborted) setError('The network at this time could not be loaded.'); });
    return () => controller.abort();
  }, [key, scenarioId, t, metric, grid, kv, scope, limit]);

  const allKey = `${scenarioId}|${t}|${metric}|${grid}|${kv}|${scopeKey}|all`;
  const [engaged, setEngaged] = useState(false);
  const wantAll = Boolean(filterText) || engaged;
  useEffect(() => {
    if (t === null || !wantAll || everything?.key === allKey) return;
    const controller = new AbortController();
    views.snapshot(scenarioId, t, metric, { limit: EVERY_ELEMENT, offset: 0 }, { grid, kv, scope }, controller.signal)
      .then((result) => setEverything({ key: allKey, data: result }))
      .catch(() => { if (!controller.signal.aborted) setError('The network at this time could not be loaded.'); });
    return () => controller.abort();
  }, [allKey, wantAll, everything?.key, scenarioId, t, metric, grid, kv, scope]);

  const paged = snapshot?.key === key ? snapshot.data : null;
  const all = everything?.key === allKey ? everything.data : null;
  // Text filter first, then the Excel-like column filters, on every element of the time once it is loaded.
  const searched = useMemo(
    () => (all ? filterRows(all.rows, filterText, (r) => [r.name, r.grid, r.class_name, r.nominal_kv == null ? null : `${r.nominal_kv} kV`]) : paged?.rows ?? []),
    [all, paged, filterText],
  );
  const table = useColumnFilters(searched, COLUMNS);
  useEffect(() => { if (table.engaged) setEngaged(true); }, [table.engaged]);
  const matches = all && wantAll ? table.rows : null;
  // Until every element has arrived the current page stays on screen, so an open column filter is not unmounted.
  const shown = wantAll && all && matches ? { ...all, rows: matches.slice(0, limit), total: matches.length } : paged;
  const unfiltered = wantAll ? all?.total : paged?.total;
  // Totals and the distribution always describe the whole network at this time, not only the filtered rows.
  const whole = wantAll ? all : paged;

  const courseOption = useMemo(() => {
    if (!data || data.times.length === 0) return null;
    const stamps = data.times.map((x) => x * 1000);
    const pairs = (values: (number | null)[]) => values.map((v, i) => [stamps[i], v]);
    const line = (name: string, values: (number | null)[], color: string, dashed = false) => ({
      type: 'line' as const, name, showSymbol: false, connectNulls: false,
      lineStyle: { color, width: dashed ? 1 : 1.6, type: dashed ? 'dashed' as const : 'solid' as const }, itemStyle: { color },
      data: pairs(values),
    });
    const loading = metric === 'loading';
    const series: object[] = loading
      ? [line('Scenario: highest loading', data.outage.loading_max, colors.bands.severe),
         line('REF: highest loading', data.ref.loading_max, theme.mutedText, true)]
      : [line('Scenario: lowest voltage', data.outage.voltage_min, colors.neg),
         line('Scenario: highest voltage', data.outage.voltage_max, colors.pos),
         line('REF: lowest voltage', data.ref.voltage_min, theme.mutedText, true)];
    (series[0] as { markArea?: object }).markArea = {
      silent: true, itemStyle: { color: withAlpha(colors.lodf, theme.isLight ? 0.08 : 0.14) },
      data: data.windows.map(([a, b]) => [{ xAxis: a * 1000 }, { xAxis: b * 1000 }]),
    };
    if (t !== null) {
      (series[0] as { markLine?: object }).markLine = {
        silent: true, symbol: 'none', lineStyle: { color: theme.text, type: 'solid', width: 1 }, label: { show: false },
        data: [{ xAxis: t * 1000 }],
      };
    }
    return {
      animation: false, backgroundColor: 'transparent', textStyle: { color: theme.mutedText, fontSize: 11 },
      legend: { top: 0, type: 'scroll', textStyle: { color: theme.text, fontSize: 11 } },
      tooltip: { trigger: 'axis', backgroundColor: theme.tooltipBg, borderColor: theme.tooltipBorder, textStyle: { color: theme.text, fontSize: 12 } },
      grid: { left: 8, right: 16, top: 34, bottom: 44, outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const },
      dataZoom: [{ type: 'inside' }, { type: 'slider', height: 14, bottom: 6 }],
      xAxis: { type: 'time', axisLabel: { color: theme.mutedText, fontSize: 10 }, axisLine: { lineStyle: { color: theme.axis } } },
      yAxis: { type: 'value', scale: true, axisLabel: { color: theme.mutedText, fontSize: 10, formatter: loading ? '{value} %' : '{value}' }, splitLine: { lineStyle: { color: theme.grid } } },
      series,
    };
  }, [data, metric, colors, theme, t]);

  const pick = useMemo(() => ({
    datazoom: (params: unknown) => {
      if (!data || data.times.length < 2) return;
      setZoom({ key: courseKey, range: zoomedRange(params, data.times[0], data.times[data.times.length - 1]) ?? { from: null, to: null } });
    },
    click: (params: unknown) => {
      const value = (params as { value?: unknown }).value;
      if (!data || !Array.isArray(value) || typeof value[0] !== 'number') return;
      const target = Math.round(value[0] / 1000);
      const nearest = data.times.reduce((best, x) => (Math.abs(x - target) < Math.abs(best - target) ? x : best), data.times[0]);
      setChosen({ id: scenarioId, t: nearest });
      setLimit(PAGE);
    },
  }), [data, scenarioId, courseKey]);

  const distributionOption = useMemo(() => {
    if (!whole) return null;
    const { edges, outage, ref } = whole.distribution;
    const unit = metric === 'loading' ? ' %' : '';
    const labels = outage.map((_c, i) => (i === 0 ? `< ${edges[0]}${unit}` : i === edges.length ? `≥ ${edges[i - 1]}${unit}` : `${edges[i - 1]}–${edges[i]}${unit}`));
    return {
      backgroundColor: 'transparent', textStyle: { color: theme.mutedText, fontSize: 11 },
      legend: { top: 0, textStyle: { color: theme.text, fontSize: 11 } },
      tooltip: { trigger: 'axis', backgroundColor: theme.tooltipBg, borderColor: theme.tooltipBorder, textStyle: { color: theme.text, fontSize: 12 } },
      grid: { left: 8, right: 8, top: 28, bottom: 8, outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const },
      xAxis: { type: 'category', data: labels, axisLabel: { color: theme.mutedText, fontSize: 10, rotate: 30 } },
      yAxis: { type: 'value', minInterval: 1, axisLabel: { color: theme.mutedText, fontSize: 10 }, splitLine: { lineStyle: { color: theme.grid } } },
      series: [
        { type: 'bar', name: 'REF', data: ref, itemStyle: { color: withAlpha(theme.mutedText, 0.6) } },
        { type: 'bar', name: 'Scenario', data: outage, itemStyle: { color: colors.bands.light } },
      ],
    };
  }, [whole, metric, theme, colors]);

  const exportCsv = async () => {
    if (t === null || !shown) return;
    const rows = [];
    if (matches) rows.push(...matches);
    else for (let offset = 0; offset < shown.total; offset += 1000) {
      rows.push(...(await views.snapshot(scenarioId, t, metric, { limit: 1000, offset }, { grid, kv, scope })).rows);
    }
    downloadText(`network-${fileSafe(label)}-${t}-${metric}.csv`, toCsv(
      ['Element', 'Class', 'Grid', 'Nominal kV', 'REF', 'Scenario', 'Delta', 'Lower limit', 'Upper limit', 'State'],
      rows.map((r) => [r.name, r.class_name, r.grid, r.nominal_kv, r.ref, r.value, r.delta, r.lower, r.upper, r.state])));
  };

  return (
    <SectionCard
      id={SUMMARY_IDS.timepoint}
      title={`Network at a time · ${label}`}
      hint="The lines show whole-network extremes over time. Shading marks the outage window. Select a time to see equipment values and violation counts for the grid and voltage level selected above."
      actions={
        <div className="ab-chips">
          {(['loading', 'voltage'] as const).map((m) => (
            <button key={m} type="button" className="ab-chip" aria-pressed={metric === m} onClick={() => { setMetric(m); setLimit(PAGE); }}>
              {m === 'loading' ? 'Loading' : 'Voltage'}
            </button>
          ))}
          <button type="button" className="ab-chip" aria-pressed={mapVisible} onClick={toggleMap}
            title="Show or hide the network map (hidden: nothing of it is loaded)">
            Network map
          </button>
          <a className="ab-chip" href={`/network${window.location.search}`}>Große Netzkarte ↗</a>
          <RestoreDialog scenarioId={scenarioId} label={label} t={t} />
        </div>
      }
    >
      {error && <div className="ab-empty" role="alert">{error}</div>}
      {!data && !error && <CoffeeLoader size="md" label="Loading time course …" />}
      {data && data.source === 'computed' && <p className="across-card__hint">Aggregated from the stored values (imported before the time summary existed).</p>}
      {data && data.times.length === 0 && <div className="ab-empty">No calculated time in the chosen time range.</div>}
      {data && (data.interval_steps > 1 || (zoomed && zoomed.from !== null)) && (
        <div className="ab-chips">
          {data.interval_steps > 1 && <span className="ab-sub">Reduced: the worst of every {data.interval_steps} times is shown. Zoom in and load the span for every time.</span>}
          {zoomed && zoomed.from !== null && (
            <button type="button" className="ab-chip" onClick={() => setTimeRange(zoomed)}>Use zoomed span as time range</button>
          )}
        </div>
      )}
      {courseOption && <ReactECharts echarts={echarts} option={courseOption} notMerge style={{ height: 260 }} onEvents={pick} exportName={`course-${fileSafe(label)}`} />}
      {data && data.critical.length > 0 && (
        <div className="ab-chips" aria-label="Most critical times">
          <span className="ab-sub">Most critical:</span>
          {data.critical.map((x) => (
            <button key={x} type="button" className="ab-chip" aria-pressed={x === t} onClick={() => { setChosen({ id: scenarioId, t: x }); setLimit(PAGE); }}>{utc(x)}</button>
          ))}
        </div>
      )}
      {t !== null && (
        <div className="mt-3 grid gap-3">
          <p className="across-card__hint">
            {utc(t)} UTC · {whole ? `${whole.total} elements · ${whole.violations} beyond their limit` : 'loading …'}
            {whole && (whole.in_window ? ' · inside the outage window' : ' · outside the outage window')}
          </p>
          {mapVisible && (
            <Suspense fallback={<CoffeeLoader size="md" label="Loading network map …" />}>
              <NetworkMap scenarioId={scenarioId} t={t} onPickAsset={onPickAsset} />
            </Suspense>
          )}
          {distributionOption && <ReactECharts echarts={echarts} option={distributionOption} notMerge style={{ height: 200 }} exportName={`distribution-${fileSafe(label)}-${t}`} />}
          <div className="ab-chips">
            <TableFilter value={query} onChange={(value) => { setQuery(value); setLimit(PAGE); }} label="Filter elements"
              placeholder="Filter elements" shown={shown?.total} total={unfiltered} />
            {wantAll && !all && <CoffeeLoader size="sm" label="Loading every element of this time …" />}
            <FilterStatus table={table} noun="elements" />
          </div>
          {shown && (
            <div className="ab-scroll">
              <table className="ab-table">
                <thead>
                  <tr>
                    <FilterTh table={table} column="name" /><FilterTh table={table} column="grid" /><FilterTh table={table} column="kv" className="ab-num" />
                    <FilterTh table={table} column="ref" className="ab-num" /><FilterTh table={table} column="value" className="ab-num" />
                    <FilterTh table={table} column="delta" className="ab-num" /><FilterTh table={table} column="upper" className="ab-num" />
                    <FilterTh table={table} column="state" />
                  </tr>
                </thead>
                <tbody>
                  {shown.rows.map((r) => (
                    <tr key={r.element_id}>
                      <td><div className="ab-linename" title={r.class_name ?? undefined}>{r.name}</div></td>
                      <td>{r.grid || '–'}</td>
                      <td className="ab-num">{r.nominal_kv ?? '–'}</td>
                      <td className="ab-num">{fmt(metric, r.ref)}</td>
                      <td className="ab-num">{fmt(metric, r.value)}</td>
                      <td className="ab-num">{r.delta === null ? '–' : metric === 'loading' ? `${r.delta >= 0 ? '+' : ''}${r.delta.toFixed(1)} pp` : `${r.delta >= 0 ? '+' : ''}${r.delta.toFixed(3)}`}</td>
                      <td className="ab-num">{metric === 'loading' ? fmt(metric, r.upper) : `${fmt(metric, r.lower)} … ${fmt(metric, r.upper)}`}</td>
                      <td>{r.state === 'value' ? '' : r.state === 'outaged' ? 'switched off' : 'no valid value'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {shown && (
            <div className="ab-chips">
              {shown.rows.length < shown.total && (
                <button type="button" className="ab-chip" onClick={() => setLimit((n) => n + PAGE)}>Show {Math.min(PAGE, shown.total - shown.rows.length)} more of {shown.total - shown.rows.length}</button>
              )}
              <button type="button" className="ab-chip" onClick={() => { void exportCsv(); }} title={matches ? 'Every matching element at this time as CSV' : 'Every element at this time as CSV'}>CSV</button>
            </div>
          )}
        </div>
      )}
    </SectionCard>
  );
});
