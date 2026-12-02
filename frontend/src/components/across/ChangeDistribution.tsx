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
import { SectionCard } from './shared';
import CoffeeLoader from '../ui/CoffeeLoader';

echarts.use([BarChart, LineChart, GridComponent, LegendComponent, TitleComponent, TooltipComponent, CanvasRenderer]);

interface ChangeSeries { id: string; name: string; pair_hours: number; case_hours: number; classes: number[]; worse: number[]; relief: number[] }
interface ChangeData { metric: 'loading' | 'voltage'; unit: string; classes: { label: string }[]; thresholds: number[]; series: ChangeSeries[] }

const SETTINGS = { loading: { width: 5, to: 50 }, voltage: { width: 0.005, to: 0.05 } } as const;
const hours = (value: number) => `${value.toLocaleString('en-GB', { maximumFractionDigits: 1 })} h`;

/**
 * How the planned outages change the network at the same time step: the distribution of OUTAGE(t) − REF(t) over every
 * element and time step of the outage windows with a value in both runs, and the durations of worsening and relief
 * beyond each amount. Computed on the server from the stored values (GET /across-scenarios/change-distribution).
 */
export default memo(function ChangeDistribution({ scenarioIds }: { scenarioIds: string[] }) {
  const theme = useChartTheme();
  const { scope } = useGridFilter();
  const range = useTimeRange();
  const [metric, setMetric] = useState<'loading' | 'voltage'>('loading');
  const params = useMemo(() => ({
    metric, ...SETTINGS[metric], scenarios: scenarioIds, ...scopeParams(scope),
    ...(readParam('analysis') ? { analysis: readParam('analysis') as string } : {}),
    ...(range.from === null ? {} : { start: range.from }), ...(range.to === null ? {} : { end: range.to }),
  }), [metric, scenarioIds, scope, range]);
  const key = JSON.stringify(params);
  const [result, setResult] = useState<{ key: string; data: ChangeData | null } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    api.get<ChangeData>('/across-scenarios/change-distribution', { params, signal: controller.signal, paramsSerializer: { indexes: null } })
      .then(({ data }) => setResult({ key, data }))
      .catch((error: { name?: string }) => { if (error.name !== 'CanceledError') setResult({ key, data: null }); });
    return () => controller.abort();
  }, [key, params]);
  const data = result?.key === key ? result.data : null;

  const base = (title: string, labels: string[], axis: string) => ({
    backgroundColor: 'transparent', color: theme.palette,
    title: { text: title, left: 0, textStyle: { color: theme.text, fontSize: 12, fontWeight: 600 } },
    legend: { top: 30, type: 'scroll', textStyle: { color: theme.text, fontSize: 11 } },
    tooltip: { trigger: 'axis', valueFormatter: (value: number) => hours(value) },
    grid: { left: 8, right: 16, top: 80, bottom: 36, outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const },
    xAxis: { type: 'category', data: labels, name: axis, nameLocation: 'middle', nameGap: 26, axisLabel: { color: theme.mutedText, fontSize: 10 } },
    yAxis: { type: 'value', name: 'element-hours (h)', nameTextStyle: { color: theme.mutedText, align: 'left' }, axisLabel: { color: theme.mutedText, fontSize: 10 }, splitLine: { lineStyle: { color: theme.grid } } },
  });
  const histogram = data && {
    ...base('Change at the same time step: element-hours per class', data.classes.map((c) => c.label), `Change (${data.unit}), − relief, + worsening`),
    series: data.series.map((s) => ({ name: s.name, type: 'bar' as const, data: s.classes, barMaxWidth: 12 })),
  };
  const curves = data && {
    ...base('Element-hours worse / relieved by more than each amount', data.thresholds.map((q) => `${q}`), `Amount (${data.unit})`),
    series: data.series.flatMap((s) => [
      { name: `${s.name} · worse`, type: 'line' as const, data: s.worse, showSymbol: false },
      { name: `${s.name} · relieved`, type: 'line' as const, data: s.relief, showSymbol: false, lineStyle: { type: 'dashed' as const } },
    ]),
  };
  return (
    <SectionCard
      id="across-change-distribution"
      title="Change against REF at the same time step"
      defaultOpen={false}
      hint="Every element and time step inside the outage windows where REF and the case both have a value is one pair: its change OUTAGE(t) − REF(t). The histogram gives the element-hours per class of the change (negative: relief, positive: worsening); the curves give the exact element-hours with a worsening above q and a relief below −q. Never the difference of two sorted duration curves. The coverage below says how many of the case values in the windows had a pair."
    >
      <label className="ab-field ab-sub flex flex-col gap-1" style={{ maxWidth: 260 }}>
        <span>Measurement</span>
        <select className="ab-control" value={metric} onChange={(event) => setMetric(event.target.value as 'loading' | 'voltage')}>
          <option value="loading">Loading (pp)</option><option value="voltage">Voltage (p.u.)</option>
        </select>
      </label>
      {!result || result.key !== key ? <CoffeeLoader size="md" label="Loading the changes …" />
        : !data ? <div className="ab-empty" role="alert">The changes could not be loaded.</div> : <>
          <div className="grid gap-3 md:grid-cols-2">
            <ReactECharts echarts={echarts} option={histogram!} notMerge style={{ height: 320 }} />
            <ReactECharts echarts={echarts} option={curves!} notMerge style={{ height: 320 }} />
          </div>
          <table className="ab-table mt-2">
            <thead><tr><th>Scenario</th><th>Pairs (element-hours)</th><th>Case values in the windows</th><th>Coverage</th></tr></thead>
            <tbody>{data.series.map((s) => <tr key={s.id}>
              <td>{s.name}</td><td>{hours(s.pair_hours)}</td><td>{hours(s.case_hours)}</td>
              <td>{s.case_hours > 0 ? `${((100 * s.pair_hours) / s.case_hours).toFixed(1)} %` : 'no window'}</td>
            </tr>)}</tbody>
          </table>
        </>}
    </SectionCard>
  );
});
