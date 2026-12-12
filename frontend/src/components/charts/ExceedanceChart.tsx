import { escapeHtml } from '../../util/across/acrossColors';
import { useState } from 'react';
import ReactECharts from './ReactECharts';
import TableFilter from '../TableFilter';
import FilterTh, { FilterStatus } from '../table/FilterTh';
import { useColumnFilters } from '../../hooks/useColumnFilters';
import type { ColumnDef } from '../../util/columnFilter';

type RankedDay = { day: string; minutes_above: number; max_value: number; mean_value: number; rank: number };
const DAY_COLUMNS: ColumnDef<RankedDay>[] = [
  { key: 'rank', label: '#', type: 'number', value: (d) => d.rank + 1 },
  { key: 'day', label: 'Day', type: 'text', value: (d) => d.day },
  { key: 'minutes', label: 'Duration (min)', type: 'number', value: (d) => d.minutes_above },
  { key: 'max', label: 'Max', type: 'number', value: (d) => d.max_value },
  { key: 'mean', label: 'Mean', type: 'number', value: (d) => d.mean_value },
];
import { filterRows } from '../../util/textFilter';
import * as echarts from 'echarts/core';
import { BarChart, LineChart } from 'echarts/charts';
import { DataZoomComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import type { ExceedanceData } from '../../api/client';
import {
  DATA_ZOOM_BOTTOM,
  DATA_ZOOM_RIGHT,
  DATA_ZOOM_SLIDER_HEIGHT,
  DATA_ZOOM_SLIDER_WIDTH,
  DATA_ZOOM_Y_GRID_RIGHT,
  formatChartNumber,
  formatChartPercent,
  scaledValueAxis,
  type YAxisScaleProps,
} from './format';
import { useChartTheme, readChartSurface } from '../../hooks/useChartTheme';

echarts.use([BarChart, LineChart, DataZoomComponent, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

interface Props {
  data: ExceedanceData;
}

export default function ExceedanceChart({ data, ...yScale }: Props & YAxisScaleProps) {
  const theme = useChartTheme();
  const hours = Math.floor(data.total_minutes_above / 60);
  const mins = Math.round(data.total_minutes_above % 60);
  const topDays = data.top_days.slice(0, 10);
  const [dayQuery, setDayQuery] = useState('');
  const dayTable = useColumnFilters(filterRows(topDays.map((d, rank) => ({ ...d, rank })), dayQuery, (d) => [d.day]), DAY_COLUMNS);
  const dayRows = dayTable.rows;
  const chartDays = [...topDays].sort((a, b) => a.day.localeCompare(b.day));
  const hasExceedances = chartDays.length > 0;
  const chartOption = {
    backgroundColor: 'transparent',
    color: [theme.warning, theme.danger],
    textStyle: { color: theme.mutedText },
    tooltip: {
      trigger: 'axis',
      backgroundColor: theme.tooltipBg,
      borderColor: theme.tooltipBorder,
      textStyle: { color: theme.text },
      formatter: (params: { marker?: string; seriesName?: string; dataIndex: number; value: number }[]) => {
        const index = params[0]?.dataIndex ?? 0;
        const day = chartDays[index];
        if (!day) return '';
        const h = Math.floor(day.minutes_above / 60);
        const m = Math.round(day.minutes_above % 60);
        const duration = h > 0 ? `${h}h ${m}m` : `${m}m`;
        return [
          `<strong>${escapeHtml(day.day)}</strong>`,
          `${params[0]?.marker ?? ''} Duration: ${duration}`,
          `${params[1]?.marker ?? ''} Max: ${formatChartNumber(day.max_value)} ${escapeHtml(data.unit)}`,
          `Mean: ${formatChartNumber(day.mean_value)} ${escapeHtml(data.unit)}`,
          `Threshold: ${formatChartNumber(data.threshold)} ${escapeHtml(data.unit)}`,
        ].join('<br/>');
      },
    },
    legend: {
      top: 0,
      textStyle: { color: theme.mutedText },
      data: ['Duration above threshold', 'Maximum value'],
    },
    grid: { left: 56, right: DATA_ZOOM_Y_GRID_RIGHT, top: 48, bottom: chartDays.length > 6 ? 66 : 44, outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const },
    xAxis: {
      type: 'category',
      data: chartDays.map((d) => d.day),
      axisLabel: { color: theme.mutedText, rotate: chartDays.length > 6 ? 35 : 0, fontSize: 10 },
      axisLine: { lineStyle: { color: theme.axis } },
    },
    yAxis: [
      {
        ...scaledValueAxis(yScale),
        name: 'Duration (min)',
        nameTextStyle: { color: theme.mutedText },
        axisLabel: { color: theme.mutedText, formatter: formatChartNumber },
        axisLine: { lineStyle: { color: theme.axis } },
        splitLine: { lineStyle: { color: theme.grid } },
      },
      {
        type: 'value',
        name: `${data.measurement_type} (${data.unit})`,
        nameTextStyle: { color: theme.mutedText },
        axisLabel: { color: theme.mutedText, formatter: formatChartNumber },
        axisLine: { lineStyle: { color: theme.axis } },
        splitLine: { show: false },
      },
    ],
    dataZoom: chartDays.length > 6
      ? [
          { type: 'inside', xAxisIndex: 0, filterMode: 'none' },
          { type: 'inside', yAxisIndex: [0, 1], filterMode: 'none' },
          {
            type: 'slider',
            xAxisIndex: 0,
            height: DATA_ZOOM_SLIDER_HEIGHT,
            bottom: DATA_ZOOM_BOTTOM,
            filterMode: 'none',
          },
          {
            type: 'slider',
            yAxisIndex: [0, 1],
            width: DATA_ZOOM_SLIDER_WIDTH,
            right: DATA_ZOOM_RIGHT,
            filterMode: 'none',
            borderColor: theme.axis,
            backgroundColor: readChartSurface(theme.isLight),
            textStyle: { color: theme.mutedText },
          },
        ]
      : [
          { type: 'inside', xAxisIndex: 0, filterMode: 'none' },
          { type: 'inside', yAxisIndex: [0, 1], filterMode: 'none' },
          {
            type: 'slider',
            yAxisIndex: [0, 1],
            width: DATA_ZOOM_SLIDER_WIDTH,
            right: DATA_ZOOM_RIGHT,
            filterMode: 'none',
            borderColor: theme.axis,
            backgroundColor: readChartSurface(theme.isLight),
            textStyle: { color: theme.mutedText },
          },
        ],
    series: [
      {
        name: 'Duration above threshold',
        type: 'bar',
        barMaxWidth: 34,
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: theme.warning,
        },
        data: chartDays.map((d) => d.minutes_above),
      },
      {
        name: 'Maximum value',
        type: 'line',
        yAxisIndex: 1,
        symbolSize: 7,
        lineStyle: { width: 2, color: theme.danger },
        itemStyle: { color: theme.danger },
        markLine: {
          symbol: 'none',
          lineStyle: { type: 'dashed', color: theme.danger, opacity: 0.55 },
          label: { show: false },
          data: [{ yAxis: data.threshold }],
        },
        data: chartDays.map((d) => d.max_value),
      },
    ],
  };

  return (
    <div className="space-y-3">
      {/* Summary cards */}
      <div className="grid grid-cols-3 gap-3">
        <div className="bg-gray-700/50 rounded-lg p-3 text-center">
          <div className="text-2xl font-bold text-yellow-400">
            {hours > 0 ? `${hours}h ${mins}m` : `${mins}m`}
          </div>
          <div className="text-xs text-gray-400">Total duration &gt; {formatChartNumber(data.threshold)} {data.unit}</div>
        </div>
        <div className="bg-gray-700/50 rounded-lg p-3 text-center">
          <div className="text-2xl font-bold text-red-400">{formatChartPercent(data.total_pct)}</div>
          <div className="text-xs text-gray-400">Share of the total time</div>
        </div>
        <div className="bg-gray-700/50 rounded-lg p-3 text-center">
          <div className="text-2xl font-bold text-blue-400">{data.top_days.length}</div>
          <div className="text-xs text-gray-400">Affected days</div>
        </div>
      </div>

      {hasExceedances ? (
        <div className="rounded-lg border border-[var(--grid-border)] bg-[var(--grid-surface-soft)] p-3">
          <ReactECharts
            echarts={echarts}
            option={chartOption}
            style={{ height: 340 }}
            notMerge
            lazyUpdate
          />
        </div>
      ) : (
        <div className="rounded-lg border border-[var(--grid-border)] bg-[var(--grid-surface-soft)] px-3 py-6 text-center text-sm text-[var(--grid-muted)]">
          No exceedances above {formatChartNumber(data.threshold)} {data.unit} in the selected period.
        </div>
      )}

      {/* Top days table */}
      {topDays.length > 0 && <TableFilter value={dayQuery} onChange={setDayQuery} label="Filter days" placeholder="Filter days, e.g. 2025-03*"
        shown={dayRows.length} total={topDays.length} />}
      {topDays.length > 0 && <FilterStatus table={dayTable} noun="days" />}
      {topDays.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-[var(--grid-border)] bg-[var(--grid-surface-soft)]">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-[var(--grid-border)] text-[var(--grid-muted)]">
                <FilterTh table={dayTable} column="rank" className="text-left py-1.5 px-2" />
                <FilterTh table={dayTable} column="day" className="text-left py-1.5 px-2" />
                <FilterTh table={dayTable} column="minutes" className="text-right py-1.5 px-2">Duration</FilterTh>
                <FilterTh table={dayTable} column="max" className="text-right py-1.5 px-2" />
                <FilterTh table={dayTable} column="mean" className="text-right py-1.5 px-2" />
              </tr>
            </thead>
            <tbody>
              {dayRows.map((d) => {
                const h = Math.floor(d.minutes_above / 60);
                const m = Math.round(d.minutes_above % 60);
                return (
                  <tr key={d.day} className="border-b border-[var(--grid-border-soft)] hover:bg-[var(--grid-control-hover)]">
                    <td className="py-1.5 px-2 text-[var(--grid-muted)]">{d.rank + 1}</td>
                    <td className="py-1.5 px-2 font-mono text-[var(--grid-text)]">{d.day}</td>
                    <td className="py-1.5 px-2 text-right text-yellow-400">
                      {h > 0 ? `${h}h ${m}m` : `${m}m`}
                    </td>
                    <td className="py-1.5 px-2 text-right text-red-400">{formatChartNumber(d.max_value)} {data.unit}</td>
                    <td className="py-1.5 px-2 text-right text-[var(--grid-text-soft)]">{formatChartNumber(d.mean_value)} {data.unit}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
