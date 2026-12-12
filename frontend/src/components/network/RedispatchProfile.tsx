import { SectionCard } from '../across/shared';
import { useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, LineChart } from 'echarts/charts';
import { GridComponent, LegendComponent, TitleComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import api from '../../api/client';
import ReactECharts from '../charts/ReactECharts';
import { useAnalysis } from '../../hooks/useAnalysis';
import { useChartTheme } from '../../hooks/useChartTheme';
import { useGridFilter } from '../../hooks/useGridFilter';
import { useTimeRange } from '../../hooks/useTimeRange';
import { scopeParams } from '../../util/grids';

echarts.use([BarChart, LineChart, GridComponent, LegendComponent, TitleComponent, TooltipComponent, CanvasRenderer]);

type Amount = `${number}` | null;
interface ProfileSeries { id: string; name: string; cost_eur: Amount[]; cumulative_eur: Amount[]; hours: number[] }
interface Profile { delivery: { source: string } | null; resolution: 'month' | 'day'; buckets: string[]; series: ProfileSeries[] }

const euro = new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 });

/**
 * Known redispatch cost per UTC month or day and its running total, REF and every scenario, in the grid/voltage scope
 * and the time range of the evaluation (GET /redispatch/profile). A month without a delivered hour is a gap, not 0;
 * a running total may fall where net costs are negative.
 */
export default function RedispatchProfile({ revision }: { revision: number }) {
  const theme = useChartTheme();
  const { analysis } = useAnalysis();
  const { grid, kv, scope } = useGridFilter();
  const range = useTimeRange();
  const [resolution, setResolution] = useState<'month' | 'day'>('month');
  const params = useMemo(() => ({
    analysis, grid, kv, resolution, ...scopeParams(scope),
    ...(range.from === null ? {} : { start: range.from }), ...(range.to === null ? {} : { end: range.to }),
  }), [analysis, grid, kv, resolution, scope, range]);
  const key = JSON.stringify([revision, params]);
  const [result, setResult] = useState<{ key: string; data?: Profile } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    api.get<Profile>('/redispatch/profile', { params, signal: controller.signal })
      .then(({ data }) => { if (!controller.signal.aborted) setResult({ key, data }); })
      .catch(() => { if (!controller.signal.aborted) setResult({ key }); });
    return () => controller.abort();
  }, [key, params]);

  if (result?.key !== key) return null;
  if (!result.data) return <p role="alert">Could not load the redispatch profile.</p>;
  const { delivery, buckets, series } = result.data;
  if (!delivery || buckets.length === 0) return null;
  const toNumber = (value: Amount) => (value === null ? null : Number(value));
  const chart = (kind: 'bar' | 'line', pick: (s: ProfileSeries) => Amount[], title: string) => ({
    backgroundColor: 'transparent',
    color: theme.palette,
    title: { text: title, left: 0, textStyle: { color: theme.text, fontSize: 12, fontWeight: 600 } },
    legend: { top: 30, type: 'scroll', textStyle: { color: theme.text, fontSize: 11 } },
    tooltip: { trigger: 'axis', valueFormatter: (value: number | null) => (value === null || value === undefined ? 'no delivery' : euro.format(value)) },
    grid: { left: 8, right: 16, top: 80, bottom: 28, outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const },
    xAxis: { type: 'category', data: buckets, axisLabel: { color: theme.mutedText, fontSize: 10 } },
    yAxis: { type: 'value', name: 'EUR', axisLabel: { color: theme.mutedText, fontSize: 10 }, splitLine: { lineStyle: { color: theme.grid } } },
    series: series.map((s) => ({
      name: s.name, type: kind, data: pick(s).map(toNumber), connectNulls: false, showSymbol: false,
      ...(s.id === 'REF' || s.id.startsWith('REF') ? { lineStyle: { type: 'dashed' as const } } : {}),
    })),
  });
  return <SectionCard className="rd-comparison" title="Redispatch cost over time">
    <p>{delivery.source} · known net cost per {resolution === 'month' ? 'UTC month' : 'UTC day'} and the running total in the
      chosen scope and time range; a period without a delivered hour is a gap, not zero. Alternative scenarios are never added up.</p>
    <label className="ab-field"><span>Resolution</span>
      <select className="ab-control" value={resolution} onChange={(event) => setResolution(event.target.value as 'month' | 'day')}>
        <option value="month">Month</option><option value="day">Day</option>
      </select>
    </label>
    <div className="grid gap-3 md:grid-cols-2">
      <SectionCard title="Known net cost per period"><ReactECharts echarts={echarts} option={chart('bar', (s) => s.cost_eur, 'Known net cost per period')} notMerge style={{ height: 300 }} /></SectionCard>
      <SectionCard title="Running total"><ReactECharts echarts={echarts} option={chart('line', (s) => s.cumulative_eur, 'Running total')} notMerge style={{ height: 300 }} /></SectionCard>
    </div>
  </SectionCard>;
}
