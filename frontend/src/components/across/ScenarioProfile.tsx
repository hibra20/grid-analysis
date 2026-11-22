import { memo, useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { DataZoomComponent, GridComponent, LegendComponent, MarkAreaComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import api from '../../api/client';
import ReactECharts, { type ReactEChartsHandle } from '../charts/ReactECharts';
import { useChartTheme } from '../../hooks/useChartTheme';
import { escapeHtml, readAcrossColors, withAlpha } from '../../util/acrossColors';
import { SUMMARY_IDS, fmtPct } from '../../util/acrossScenarios';
import { SectionCard } from './shared';
import { useTimeRange } from '../../hooks/useTimeRange';
import { useScenarioSelection } from '../../hooks/useScenarioSelection';
import { useGridFilter } from '../../hooks/useGridFilter';
import { gridLabel } from '../../util/grids';
import { scopeParams } from '../../util/grids';

echarts.use([LineChart, DataZoomComponent, GridComponent, LegendComponent, MarkAreaComponent, TooltipComponent, CanvasRenderer]);

interface Profile {
  scenario_id: string;
  times: string[];
  windows: [number, number][];
  series: { id: string; name: string; type: string; max: number; out: (number | null)[]; ref: (number | null)[] }[];
  /** How the course was reduced (absent on older servers). */
  reduction?: { aggregate: 'max'; samples: number; buckets: number; bucket_seconds: number | null; steps_per_bucket: number | null };
}

const span = (seconds: number) => seconds % 86400 === 0 ? `${seconds / 86400} d` : seconds % 3600 === 0 ? `${seconds / 3600} h` : `${Math.round(seconds / 60)} min`;

/** One sentence on what a point of the profile is: the maximum of its bucket, never a mean. */
function reductionNote(r: Profile['reduction']): string | null {
  if (!r || r.samples === 0) return null;
  const counts = `${r.samples.toLocaleString('en-GB')} time steps → ${r.buckets.toLocaleString('en-GB')} points`;
  if (r.bucket_seconds) return `Each point is the highest loading within a ${span(r.bucket_seconds)} UTC bucket (${counts}); short peaks are kept, nothing is averaged.`;
  if (!r.steps_per_bucket || r.steps_per_bucket <= 1) return `Every stored time step is shown (${counts}).`;
  return `Each point is the highest loading of ${r.steps_per_bucket} consecutive time steps (${counts}); short peaks are kept, nothing is averaged. Choose a resolution under “Referenz, Vergleich & Zeit” for fixed UTC buckets.`;
}

/**
 * Loading over the simulation period of the most critical in-service equipment of one
 * scenario: when is it critical, for how long, and how does it differ from the reference run.
 */
export default memo(function ScenarioProfile({ scenarioId, label, refreshKey }: { scenarioId: string; label: string; refreshKey: number }) {
  const theme = useChartTheme();
  const chart = useRef<ReactEChartsHandle>(null);
  const colors = useMemo(() => readAcrossColors(theme.isLight), [theme.isLight]);
  const { grid, kv, scope } = useGridFilter();
  const [loaded, setLoaded] = useState<{ id: string; filter: string; profile: Profile } | null>(null);
  const range = useTimeRange();
  const { resolution } = useScenarioSelection();
  const filter = `${grid}|${kv}|${JSON.stringify(scope)}|${range.from}|${range.to}|${resolution}`;
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const params = { top: 5, points: 300, ...(range.from === null ? {} : { start: range.from }), ...(range.to === null ? {} : { end: range.to }), ...(resolution ? { bucket_seconds: resolution * 60 } : {}), ...(grid === null ? {} : { grid }), ...(kv === null ? {} : { kv }), ...scopeParams(scope) };
    api.get<Profile>(`/across-scenarios/${encodeURIComponent(scenarioId)}/profile`, { params })
      .then((response) => { if (active) { setLoaded({ id: scenarioId, filter, profile: response.data }); setFailed(null); } })
      .catch(() => { if (active) setFailed(scenarioId); });
    return () => { active = false; };
  }, [scenarioId, refreshKey, grid, kv, scope, filter, range, resolution]);

  const profile = loaded?.id === scenarioId && loaded.filter === filter ? loaded.profile : null;
  const option = useMemo(() => {
    if (!profile || profile.series.length === 0) return null;
    const stamps = profile.times.map((t) => Date.parse(t));
    const palette = theme.palette;
    return {
      backgroundColor: 'transparent',
      textStyle: { color: theme.mutedText, fontSize: 11 },
      legend: { top: 0, type: 'scroll', itemWidth: 16, itemHeight: 8, textStyle: { color: theme.text, fontSize: 11 } },
      tooltip: {
        trigger: 'axis',
        backgroundColor: theme.tooltipBg,
        borderColor: theme.tooltipBorder,
        textStyle: { color: theme.text, fontSize: 12 },
        extraCssText: 'max-width: 360px;',
        formatter: (params: { dataIndex: number; seriesName: string; seriesIndex: number; color: string }[]) => {
          const index = params[0]?.dataIndex ?? 0;
          const when = new Date(stamps[index]).toLocaleString('en-GB', { timeZone: 'UTC', dateStyle: 'short', timeStyle: 'short' });
          const rows = profile.series.map((s, i) => {
            const out = s.out[index];
            const ref = s.ref[index];
            return `<span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:${palette[i % palette.length]}"></span> ${escapeHtml(s.name)}: <strong>${fmtPct(out)}</strong> <span style="opacity:.7">(REF ${fmtPct(ref)})</span>`;
          });
          const reduced = (profile.reduction?.bucket_seconds ?? 0) > 3600 || (profile.reduction?.steps_per_bucket ?? 1) > 1;
          return `<strong>${reduced ? 'Bucket from ' : ''}${when} UTC</strong>${reduced ? ' · maximum' : ''}<br/>${rows.join('<br/>')}`;
        },
      },
      grid: { left: 8, right: 48, top: 36, bottom: 64, containLabel: true },
      // A plain wheel scrolls the dashboard. Ctrl + wheel zooms; dragging inside pans.
      dataZoom: [
        { type: 'inside', xAxisIndex: 0, filterMode: 'none', zoomOnMouseWheel: 'ctrl', moveOnMouseWheel: false },
        { type: 'inside', yAxisIndex: 0, filterMode: 'none', zoomOnMouseWheel: 'ctrl', moveOnMouseWheel: false },
        { type: 'slider', xAxisIndex: 0, filterMode: 'none', bottom: 8, height: 20,
          borderColor: theme.axis, textStyle: { color: theme.mutedText }, brushSelect: false },
        { type: 'slider', yAxisIndex: 0, filterMode: 'none', right: 4, width: 16,
          borderColor: theme.axis, textStyle: { color: theme.mutedText }, brushSelect: false },
      ],
      xAxis: { type: 'time', axisLabel: { color: theme.mutedText, fontSize: 10 }, axisLine: { lineStyle: { color: theme.axis } }, splitLine: { show: false } },
      yAxis: {
        type: 'value', min: 0,
        max: (v: { max: number }) => Math.max(110, Math.ceil(v.max / 10) * 10),
        axisLabel: { color: theme.mutedText, fontSize: 10, formatter: '{value} %' },
        splitLine: { lineStyle: { color: theme.grid } },
      },
      series: profile.series.flatMap((s, i) => {
        const color = palette[i % palette.length];
        const base = {
          type: 'line' as const, showSymbol: false, smooth: false, connectNulls: false,
        };
        const out = {
          ...base, name: s.name, z: 3, lineStyle: { color, width: 2 }, itemStyle: { color },
          data: s.out.map((v, k) => [stamps[k], v]),
          ...(i === 0 ? {
            markArea: {
              silent: true,
              itemStyle: { color: withAlpha(colors.lodf, theme.isLight ? 0.08 : 0.14) },
              label: { show: true, position: 'insideTopLeft', color: theme.mutedText, fontSize: 10, formatter: 'Outage' },
              data: profile.windows.map(([a, b]) => [{ xAxis: a * 1000 }, { xAxis: b * 1000 }]),
            },
          } : {}),
        };
        const ref = {
          ...base, name: `${s.name} (REF)`, z: 2, silent: true, lineStyle: { color, width: 1, type: 'dashed', opacity: 0.55 }, itemStyle: { color },
          data: s.ref.map((v, k) => [stamps[k], v]),
        };
        return [out, ref];
      }),
    };
  }, [profile, theme, colors]);

  // The legend lists each equipment once; the dashed REF series follow their equipment.
  const legendOption = useMemo(() => {
    if (!option || !profile) return option;
    return { ...option, legend: { ...option.legend, data: profile.series.map((s) => s.name) } };
  }, [option, profile]);

  return (
    <SectionCard
      id={SUMMARY_IDS.profile}
      title={`Loading profile · ${label}${grid === null ? '' : ` · ${gridLabel(grid)}`}`}
      actions={legendOption ? <button type="button" className="ab-chip" onClick={() => chart.current?.getEchartsInstance()?.dispatchAction({ type: 'dataZoom', start: 0, end: 100 })}>Reset zoom</button> : undefined}
      hint="The five most heavily loaded equipment items in service over the simulation period. Zoom with the sliders or Ctrl + mouse wheel; drag the plot to pan. Solid: with outage, dashed: reference (REF). The shaded area marks the outage window; switched-off equipment is missing."
    >
      {failed === scenarioId && !profile && <div className="ab-empty">The profile could not be loaded.</div>}
      {!profile && failed !== scenarioId && <div className="ab-empty" aria-busy>Loading profile …</div>}
      {profile && profile.series.length === 0 && <div className="ab-empty">There are no equipment profiles for this scenario.</div>}
      {legendOption && <ReactECharts ref={chart} echarts={echarts} option={legendOption} notMerge wheelZoomModifier="ctrl" style={{ height: 370 }} />}
      {legendOption && reductionNote(profile?.reduction) && <p className="ab-sub">{reductionNote(profile?.reduction)}</p>}
    </SectionCard>
  );
});
