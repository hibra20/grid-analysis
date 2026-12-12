import { memo, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, LineChart } from 'echarts/charts';
import { GridComponent, LegendComponent, TitleComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import api from '../../api/client';
import ReactECharts from '../charts/ReactECharts';
import { useChartTheme } from '../../hooks/useChartTheme';
import { useGridFilter } from '../../hooks/useGridFilter';
import { useTimeRange } from '../../hooks/useTimeRange';
import { scopeParams } from '../../util/grids';
import { readParam } from '../../util/shareLink';
import { escapeHtml } from '../../util/across/acrossColors';
import { SectionCard } from './shared';
import ElementBreakdown, { type BreakdownQuery } from './ElementBreakdown';
import CoffeeLoader from '../ui/CoffeeLoader';
import {
  DEFAULT_DISTRIBUTION_SETTINGS,
  distributionParams,
  distributionViews,
  validDistributionSettings,
  type Distribution,
  type DistributionSettings,
} from '../../util/distribution';

echarts.use([BarChart, LineChart, GridComponent, LegendComponent, TitleComponent, TooltipComponent, CanvasRenderer]);

const STORAGE_KEY = 'grid-assessment.distribution';

function savedSettings(): DistributionSettings {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') as Partial<DistributionSettings> | null;
    const merged = { ...DEFAULT_DISTRIBUTION_SETTINGS, ...(saved ?? {}) };
    return validDistributionSettings(merged) ? merged : DEFAULT_DISTRIBUTION_SETTINGS;
  } catch {
    return DEFAULT_DISTRIBUTION_SETTINGS;
  }
}

const fmtHours = (value: number) => `${value.toLocaleString('en-GB', { maximumFractionDigits: 1 })} h`;

/**
 * Time-weighted histogram and exact cumulative duration curve of REF and every scenario in the evaluation scope,
 * computed on the server from every stored value (GET /across-scenarios/distribution). The grid, voltage-level,
 * scenario and time-range filters apply; an answer for an older filter state is dropped.
 */
export default memo(function DistributionCharts({ scenarioIds }: { scenarioIds: string[] }) {
  const theme = useChartTheme();
  const { scope } = useGridFilter();
  const range = useTimeRange();
  const [settings, setSettings] = useState<DistributionSettings>(savedSettings);
  const [draft, setDraft] = useState<DistributionSettings>(settings);
  const [result, setResult] = useState<{ key: string; data: Distribution } | null>(null);
  const [failed, setFailed] = useState<{ key: string; message: string } | null>(null);
  const [drill, setDrill] = useState<BreakdownQuery | null>(null);

  const params = useMemo(() => ({
    ...distributionParams(settings),
    ...(readParam('analysis') ? { analysis: readParam('analysis') as string } : {}),
    ...(range.from === null ? {} : { start: range.from }),
    ...(range.to === null ? {} : { end: range.to }),
    ...scopeParams(scope),
    scenarios: scenarioIds,
  }), [settings, range, scope, scenarioIds]);
  const key = JSON.stringify(params);
  // The drill-down asks for the elements in the same scope, time range, scenarios and limit as the charts.
  const drillBase = useMemo(() => {
    const chartOnly = new Set(['metric', 'lo', 'hi', 'width', 'cum_from', 'cum_to', 'cum_step', 'excess_to', 'excess_width']);
    return Object.fromEntries(Object.entries(params).filter(([name]) => !chartOnly.has(name)));
  }, [params]);
  const openDrill = (view: (typeof views)[number], index: number) => {
    const [lower, upper] = view.drill.bounds[index] ?? [null, null];
    const unit = settings.metric === 'loading' ? (view.drill.view === 'excess' ? 'pp over the limit' : '%') : 'p.u.';
    const what = view.drill.view === 'low' ? 'below the band by' : view.drill.view === 'high' ? 'above the band by' : '';
    const range = upper === null ? `more than ${lower}` : lower === null ? `up to ${upper}` : `(${lower}, ${upper}]`;
    setDrill({ metric: settings.metric, view: view.drill.view, lower, upper,
      title: `${settings.metric === 'loading' ? 'Loading' : 'Voltage'} ${what} ${range} ${unit}`.replace(/\s+/g, ' ') });
  };

  useEffect(() => {
    // The settings take effect a moment after the last change: typing a width does not send a request per key.
    const timer = window.setTimeout(() => {
      if (validDistributionSettings(draft) && JSON.stringify(draft) !== JSON.stringify(settings)) {
        setSettings(draft);
        localStorage.setItem(STORAGE_KEY, JSON.stringify(draft));
      }
    }, 350);
    return () => window.clearTimeout(timer);
  }, [draft, settings]);

  useEffect(() => {
    const controller = new AbortController();
    api.get<Distribution>('/across-scenarios/distribution', { params, signal: controller.signal, paramsSerializer: { indexes: null } })
      .then((response) => { setResult({ key, data: response.data }); setFailed(null); })
      .catch((error: { name?: string; response?: { data?: { detail?: string } } }) => {
        if (error.name === 'CanceledError') return;
        setFailed({ key, message: error.response?.data?.detail ?? 'The distribution could not be loaded.' });
      });
    return () => controller.abort();
  }, [key, params]);

  const data = result?.key === key ? result.data : null;
  const views = useMemo(() => (data ? distributionViews(data, settings) : []), [data, settings]);
  const stale = result !== null && result.key !== key;

  const option = (view: (typeof views)[number]) => ({
    backgroundColor: 'transparent',
    color: theme.palette,
    textStyle: { color: theme.mutedText, fontSize: 11 },
    title: { text: view.title, left: 0, top: 0, textStyle: { color: theme.text, fontSize: 12, fontWeight: 600 } },
    legend: { top: 30, type: 'scroll', itemWidth: 14, itemHeight: 8, textStyle: { color: theme.text, fontSize: 11 } },
    tooltip: {
      trigger: 'axis', backgroundColor: theme.tooltipBg, borderColor: theme.tooltipBorder,
      textStyle: { color: theme.text, fontSize: 12 },
      formatter: (items: { axisValueLabel: string; seriesName: string; value: number | null; color: string }[]) =>
        `<strong>${escapeHtml(view.axis)}: ${escapeHtml(items[0]?.axisValueLabel ?? '')}</strong><br/>` + items.map((item) =>
          `<span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:${item.color}"></span> ${escapeHtml(item.seriesName)}: <strong>${item.value === null ? 'no value' : fmtHours(item.value)}</strong>`).join('<br/>'),
    },
    grid: { left: 8, right: 16, top: 80, bottom: 36, outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const },
    xAxis: {
      type: 'category', data: view.labels, name: view.axis, nameLocation: 'middle', nameGap: 26,
      axisLabel: { color: theme.mutedText, fontSize: 10 }, axisLine: { lineStyle: { color: theme.axis } },
    },
    yAxis: {
      type: 'value', name: 'element-hours (h)', nameTextStyle: { color: theme.mutedText, align: 'left' },
      axisLabel: { color: theme.mutedText, fontSize: 10 }, splitLine: { lineStyle: { color: theme.grid } },
    },
    series: view.series.map((entry) => ({
      name: entry.name, type: view.kind === 'histogram' ? 'bar' as const : 'line' as const, data: entry.values,
      ...(view.kind === 'cumulative' ? { step: false, showSymbol: false, lineStyle: { width: entry.reference ? 2.4 : 1.6, type: entry.reference ? 'dashed' as const : 'solid' as const } } : { barMaxWidth: 14 }),
    })),
  });

  const field = (name: keyof DistributionSettings, label: string, step: number) => (
    <label className="ab-field ab-sub flex flex-col gap-1">
      <span>{label}</span>
      <input className="ab-control" style={{ width: '6.5rem' }} type="number" step={step} value={draft[name] as number}
             onChange={(event) => setDraft({ ...draft, [name]: Number(event.target.value) })} />
    </label>
  );
  const choice = <K extends 'metric' | 'range' | 'charts' | 'arrangement'>(name: K, label: string, options: [DistributionSettings[K], string][]) => (
    <label className="ab-field ab-sub flex flex-col gap-1">
      <span>{label}</span>
      <select className="ab-control" value={draft[name] as string}
              onChange={(event) => setDraft({ ...draft, [name]: event.target.value as DistributionSettings[K] })}>
        {options.map(([value, text]) => <option key={value as string} value={value as string}>{text}</option>)}
      </select>
    </label>
  );

  const pairs = views.reduce<(typeof views)[]>((rows, view) => {
    const last = rows[rows.length - 1];
    if (settings.arrangement === 'side' && last && last.length === 1 && last[0].pair === view.pair) last.push(view);
    else rows.push([view]);
    return rows;
  }, []);

  return (
    <SectionCard
      id="across-distribution"
      title="Distribution over the period: REF and the scenarios"
      hint="Time-weighted from every stored time step with a value, on the server: a class (a, b] holds the element-hours with a value above a up to and including b; the first class holds everything up to the lower end, the last everything above the upper end. A cumulative curve gives the exact duration beyond each threshold, from the values, not from the classes; the area under the overload curve is the overload intensity. Grid, voltage level, scenarios and time range of the evaluation apply. Steps without a value add nothing and are listed below."
    >
      <div className="flex flex-wrap gap-3 items-end">
        {choice('metric', 'Measurement', [['loading', 'Loading (lines, transformers)'], ['voltage', 'Voltage (busbars)']])}
        {choice('range', 'Range', [['both', 'Full and violation range'], ['full', 'Full range'], ['violation', 'Violation range']])}
        {choice('charts', 'Charts', [['both', 'Histogram and cumulative curve'], ['histogram', 'Histogram'], ['cumulative', 'Cumulative curve']])}
        {choice('arrangement', 'Arrangement', [['side', 'Side by side'], ['stacked', 'One below the other']])}
        {draft.metric === 'loading' ? <>
          {field('lo', 'Classes from (%)', 5)}{field('hi', 'to (%)', 5)}{field('width', 'width (pp)', 1)}
          {field('cumFrom', 'Curve from (%)', 5)}{field('cumTo', 'to (%)', 5)}{field('cumStep', 'step (pp)', 1)}
          {field('excessTo', 'Overload up to (pp)', 5)}{field('excessWidth', 'width (pp)', 1)}
        </> : <>
          {field('vLo', 'Classes from (p.u.)', 0.01)}{field('vHi', 'to (p.u.)', 0.01)}{field('vWidth', 'width (p.u.)', 0.005)}
          {field('vExcessTo', 'Beyond the band up to (p.u.)', 0.01)}{field('vExcessWidth', 'width (p.u.)', 0.005)}
        </>}
        <button type="button" className="ab-chip" onClick={() => setDraft(DEFAULT_DISTRIBUTION_SETTINGS)}>Defaults</button>
      </div>
      <div className="flex flex-wrap gap-2 mt-2 items-center">
        <span className="ab-sub">Which elements? Click a bar or a curve point, or:</span>
        {settings.metric === 'loading' ? (
          <button type="button" className="ab-chip" onClick={() => setDrill({ metric: 'loading', view: 'full', lower: 100, upper: null, title: 'Loading above 100 %' })}>Elements above 100 %</button>
        ) : <>
          <button type="button" className="ab-chip" onClick={() => setDrill({ metric: 'voltage', view: 'low', lower: 0, upper: null, title: 'Voltage below the band' })}>Below the band</button>
          <button type="button" className="ab-chip" onClick={() => setDrill({ metric: 'voltage', view: 'high', lower: 0, upper: null, title: 'Voltage above the band' })}>Above the band</button>
        </>}
      </div>
      {drill && drill.metric === settings.metric && <ElementBreakdown query={drill} base={drillBase} onClose={() => setDrill(null)} />}
      {!validDistributionSettings(draft) && <p className="ab-sub" role="alert">The ranges must end above their start, with a positive width and at most 200 classes.</p>}
      {failed?.key === key && <div className="ab-empty" role="alert">{failed.message}</div>}
      {!data && failed?.key !== key && <CoffeeLoader label={stale ? 'Updating the distribution …' : 'Loading the distribution …'} />}
      {data && pairs.map((row) => (
        <div key={row.map((view) => view.id).join('|')} className={row.length === 2 ? 'grid gap-3 md:grid-cols-2' : ''}>
          {row.map((view) => <SectionCard key={view.id} persistKey={`distribution:${view.id}`} title={view.title}><ReactECharts echarts={echarts} option={option(view)} notMerge style={{ height: 320 }}
            onEvents={{ click: (event) => openDrill(view, (event as { dataIndex: number }).dataIndex) }} /></SectionCard>)}
        </div>
      ))}
      {data && (
        <table className="ab-table mt-2">
          <thead><tr><th>Result</th><th>Elements</th><th>With a value</th><th>Without a value</th><th>Classes sum to the time with a value</th></tr></thead>
          <tbody>
            {data.series.map((entry) => {
              const sum = entry.classes.reduce((total, value) => total + value, 0);
              return (
                <tr key={entry.id}>
                  <td>{entry.name}</td>
                  <td>{entry.elements.toLocaleString('en-GB')}</td>
                  <td>{fmtHours(entry.valued_hours)} of {fmtHours(entry.expected_hours)}</td>
                  <td>{entry.missing_hours > 1e-9 ? fmtHours(entry.missing_hours) : 'none'}</td>
                  <td>{Math.abs(sum - entry.valued_hours) <= 1e-6 * Math.max(1, entry.valued_hours) ? 'yes' : 'no'}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </SectionCard>
  );
});
