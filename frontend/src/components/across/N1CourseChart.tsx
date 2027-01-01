import { useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, LineChart } from 'echarts/charts';
import { DataZoomComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { utc, views, type N1Course, type N1CoursePoint, type ViewMetric } from '../../api/views';
import { LOADING_LIMITS } from '../../config/loadingBands';
import { useChartTheme } from '../../hooks/useChartTheme';
import { useGridFilter } from '../../hooks/useGridFilter';
import { useN1Sweep } from '../../hooks/useN1Sweep';
import { useTimeRange } from '../../hooks/useTimeRange';
import { escapeHtml, readAcrossColors } from '../../util/across/acrossColors';
import { downloadText, fileSafe, toCsv } from '../../util/csv';
import { courseBuckets, courseLine, isJudged, worstTimes, type CourseBucket, type CourseView } from '../../util/n1Course';
import ReactECharts from '../charts/ReactECharts';
import CoffeeLoader from '../ui/CoffeeLoader';
import { N1SweepNotice, N1SweepPicker, N1SweepPlaceholder, N1SweepStatus } from './N1SweepChoice';
import { SectionCard } from './shared';

echarts.use([LineChart, BarChart, DataZoomComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer]);

const VIEWS: [CourseView, string][] = [['course', 'Course'], ['hour', 'Hour of day'], ['weekday', 'Weekday'], ['month', 'Month']];
type Count = 'elements' | 'contingencies' | 'violations' | 'not_converged';
const COUNTS: [Count, string][] = [['elements', 'Elements beyond a limit'], ['contingencies', 'Contingencies causing it'],
  ['violations', 'Combinations'], ['not_converged', 'Not converged']];
/** Rows a table opens with; a button shows the rest. */
const FIRST_ROWS = 15;
const count = new Intl.NumberFormat('en-GB');
const HINT = 'Per study time the worst value over every contingency and element of the current grid and voltage filter; the contingency itself may lie anywhere. '
  + 'PowerFactory records only values beyond its recording limits: a gap in the line means that every value lies inside them, or that nothing converged. '
  + 'A contingency without a load-flow solution (PowerFactory\'s own flag) has no values; it counts neither as OK nor as a violation. '
  + 'Hour, weekday and month (UTC) show the worst value and the share of study times with at least one violation, out of those with a solution.';

/** The n-1 sweep of a scenario over its study times: when it is tight, how much is affected, and what did not converge. */
export default function N1CourseChart({ preferred = null, excludedScenarioIds, refreshKey = 0 }: {
  preferred?: string | null; excludedScenarioIds?: readonly string[]; refreshKey?: number;
}) {
  const theme = useChartTheme();
  const colors = useMemo(() => readAcrossColors(theme.isLight), [theme.isLight]);
  const range = useTimeRange();
  const { grid, kv } = useGridFilter();
  const choice = useN1Sweep({ preferred, excludedScenarioIds, refreshKey });
  const { sweep, native, scenario, readable } = choice;
  const [metric, setMetric] = useState<ViewMetric>('loading');
  const [view, setView] = useState<CourseView>('course');
  const [counted, setCounted] = useState<Count>('elements');
  const [allTimes, setAllTimes] = useState(false);
  const [allFailed, setAllFailed] = useState(false);
  const key = `${native?.id}|${native?.status}|${scenario}|${sweep}|${metric}|${range.from}|${range.to}|${grid}|${kv}|${refreshKey}`;
  const [result, setResult] = useState<{ key: string; data: N1Course | null } | null>(null);
  useEffect(() => {
    if (!scenario || !readable) return;
    const controller = new AbortController();
    views.n1Course(scenario, sweep, metric, range, { grid, kv }, controller.signal)
      .then((data) => setResult({ key, data }))
      .catch(() => { if (!controller.signal.aborted) setResult({ key, data: null }); });
    return () => controller.abort();
  }, [key, scenario, sweep, metric, range, grid, kv, readable]);

  const shown = result?.key === key ? result : null;
  const data = shown?.data ?? null;
  const points = useMemo(() => data?.points ?? [], [data]);
  const buckets = useMemo(() => (view === 'course' ? [] : courseBuckets(points, view)), [points, view]);
  const worst = useMemo(() => worstTimes(points, metric), [points, metric]);
  const loading = metric === 'loading';
  const value = (v: number | null) => (v === null ? '–' : loading ? `${v.toFixed(1)} %` : `${v.toFixed(3)} p.u.`);

  const [extremes, counts] = useMemo(() => {
    if (points.length === 0) return [null, null];
    const tooltip = { trigger: 'axis' as const, backgroundColor: theme.tooltipBg, borderColor: theme.tooltipBorder, textStyle: { color: theme.text, fontSize: 12 } };
    const byTime = new Map(points.map((p) => [p.t * 1000, p]));
    const text = (p: N1CoursePoint) => [`<b>${utc(p.t)} UTC</b>`,
      ...(loading ? [['Highest', p.high, p.high_element, p.high_contingency] as const]
        : [['Highest', p.high, p.high_element, p.high_contingency] as const, ['Lowest', p.low, p.low_element, p.low_contingency] as const])
        .map(([label, v, element, contingency]) => (v === null ? `${label}: no recorded value`
          : `${label}: <b>${value(v)}</b> ${escapeHtml(element ?? '')}, when ${escapeHtml(contingency ?? '')} fails`)),
      `${count.format(p.elements)} elements beyond a limit, caused by ${count.format(p.contingencies)} contingencies`,
      `${count.format(p.not_converged)} of ${count.format(p.calculated)} contingencies not converged`].join('<br/>');
    const bucketText = (b: CourseBucket) => [`<b>${b.label}</b> · ${count.format(b.times)} study times`,
      loading ? `Highest: <b>${value(b.high)}</b>` : `Highest: <b>${value(b.high)}</b> · lowest: <b>${value(b.low)}</b>`,
      b.share === null ? 'No study time with a load-flow solution' : `Violations at ${count.format(b.beyond)} of ${count.format(b.judged)} study times`].join('<br/>');
    const course = view === 'course';
    const formatter = (params: { value: [number, number | null]; dataIndex: number }[]) => {
      if (!params.length) return '';
      if (!course) return bucketText(buckets[params[0].dataIndex]);
      const point = byTime.get(params[0].value[0]);
      return point ? text(point) : '';
    };
    const label = { color: theme.mutedText, fontSize: 10, hideOverlap: true };
    const xAxis = course ? { type: 'time' as const, axisLabel: label, axisLine: { lineStyle: { color: theme.axis } } }
      : { type: 'category' as const, data: buckets.map((b) => b.label), axisLabel: label, axisLine: { lineStyle: { color: theme.axis } }, axisTick: { show: false } };
    const step = data?.coverage.step_seconds ?? null;
    const base = { backgroundColor: 'transparent', tooltip: { ...tooltip, formatter }, xAxis,
      grid: { left: 64, right: 24, top: 34, bottom: 28 }, // the same in both charts: their study times stand below each other
      ...(course ? { dataZoom: [{ type: 'inside' as const, zoomOnMouseWheel: 'ctrl' as const, moveOnMouseWheel: false }] } : {}) };
    const line = (name: string, color: string, read: (p: N1CoursePoint) => number | null, condensed: (b: CourseBucket) => number | null) => ({
      type: 'line' as const, name, color, lineStyle: { width: 2 }, showSymbol: !course || points.length < 60, symbol: 'circle', symbolSize: 8, connectNulls: false,
      data: course ? courseLine(points, read, step) : buckets.map(condensed),
    });
    const ink = colors.lodf;
    return [{
      ...base, ...(loading ? {} : { legend: { left: 0, top: 0, itemHeight: 8, textStyle: { color: theme.text, fontSize: 11 } } }),
      yAxis: { type: 'value' as const, scale: true, axisLabel: { ...label, formatter: loading ? '{value} %' : '{value} p.u.' }, splitLine: { lineStyle: { color: theme.grid } },
        // The limit stays in view when every recorded value lies on one side of it; a few voltages do not fill the axis alone.
        ...(loading ? { min: (e: { min: number }) => Math.floor(Math.min(e.min, LOADING_LIMITS.overload) / 10) * 10, max: (e: { max: number }) => Math.ceil(Math.max(e.max, LOADING_LIMITS.overload) / 10) * 10 }
          : { min: (e: { min: number }) => Math.min(Math.floor(e.min * 20) / 20, 0.9), max: (e: { max: number }) => Math.max(Math.ceil(e.max * 20) / 20, 1.1) }) },
      series: loading ? [{ ...line('Highest loading', ink, (p) => p.high, (b) => b.high),
        markLine: { silent: true, symbol: 'none', label: { formatter: `${LOADING_LIMITS.overload} %`, position: 'insideEndTop' as const, color: colors.bands.severe, fontSize: 10 },
          lineStyle: { color: colors.bands.severe, type: 'dashed' as const }, data: [{ yAxis: LOADING_LIMITS.overload }] } }]
        : [line('Highest voltage', theme.isLight ? '#eb6834' : '#d95926', (p) => p.high, (b) => b.high),
          line('Lowest voltage', theme.isLight ? '#2a78d6' : '#3987e5', (p) => p.low, (b) => b.low)],
    }, {
      ...base,
      yAxis: { type: 'value' as const, minInterval: course ? 1 : 0, ...(course ? {} : { max: 100 }), axisLabel: { ...label, formatter: course ? '{value}' : '{value} %' }, splitLine: { lineStyle: { color: theme.grid } } },
      series: [course
        ? { type: 'line' as const, step: 'end' as const, color: ink, lineStyle: { width: 1 }, areaStyle: { opacity: 0.25 }, showSymbol: false, data: courseLine(points, (p) => (counted !== 'not_converged' && !isJudged(p) ? null : p[counted]), step) }
        : { type: 'bar' as const, color: ink, barMaxWidth: 24, itemStyle: { borderRadius: [4, 4, 0, 0] }, data: buckets.map((b) => (b.share === null ? null : b.share * 100)) }],
    }];
    // value() depends on loading only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [points, buckets, view, loading, counted, theme, colors, data]);

  if (!choice.scenarioItem) return <N1SweepPlaceholder choice={choice} />;
  const judged = points.filter(isJudged).length;
  const unrecorded = points.filter((p) => isJudged(p) && p.high === null).length;
  const recorded = points.some((p) => p.high !== null);
  const failed = data?.not_converged;
  const exportCsv = () => downloadText(`n1-course-${fileSafe(choice.scenarioItem.label)}-${fileSafe(sweep)}-${metric}.csv`, toCsv(
    ['Study time (UTC)', 'Highest', 'Element', 'Contingency', 'Lowest', 'Element (lowest)', 'Contingency (lowest)', 'Elements beyond a limit',
      'Contingencies causing it', 'Combinations', 'Contingencies calculated', 'Not converged'],
    points.map((p) => [new Date(p.t * 1000).toISOString(), p.high, p.high_element, p.high_contingency, p.low, p.low_element, p.low_contingency,
      p.elements, p.contingencies, p.violations, p.calculated, p.not_converged])));
  const coverage = data ? [
    data.coverage.method ? `method ${data.coverage.method}${data.coverage.only_critical ? ', critical contingencies only' : ''}` : null,
    data.coverage.left_out_times?.length ? `${count.format(data.coverage.left_out_times.length)} study times left out by the method` : null,
    data.coverage.missing_times?.length ? `${count.format(data.coverage.missing_times.length)} study times missing` : null,
    data.coverage.uncalculated_times?.length ? `${count.format(data.coverage.uncalculated_times.length)} study times without any result` : null,
    data.coverage.cut_off?.length ? `${count.format(data.coverage.cut_off.length)} contingencies already cut off by the planned outages` : null,
  ].filter(Boolean).join(' · ') : '';
  return (
    <SectionCard title="N-1 · Verlauf über die Studienzeit" className="across-scope" hint={HINT}
      actions={points.length > 0 && <button type="button" className="ab-chip" onClick={exportCsv}>CSV</button>}>
      <N1SweepNotice choice={choice} />
      <div className="ab-chips">
        <N1SweepPicker choice={choice} />
        <span className="ab-sub">Metric</span>
        {(['loading', 'voltage'] as const).map((m) => <button key={m} type="button" className="ab-chip" aria-pressed={metric === m} onClick={() => setMetric(m)}>{m === 'loading' ? 'Loading' : 'Voltage'}</button>)}
        <span className="ab-sub">View</span>
        {VIEWS.map(([id, name]) => <button key={id} type="button" className="ab-chip" aria-pressed={view === id} onClick={() => setView(id)}>{name}</button>)}
      </div>
      <N1SweepStatus choice={choice} />
      {readable && !shown && <CoffeeLoader size="md" label="Loading the course …" />}
      {shown && !data && <div className="ab-empty" role="alert">The n-1 course could not be loaded.</div>}
      {data && data.points === null && <div className="ab-empty" role="status">This result was imported before the course over the study time was kept. Import the calculation again to see it.</div>}
      {data?.points && points.length === 0 && <div className="ab-empty" role="status">No study time of this sweep lies in the time range.</div>}
      {points.length > 0 && <>
        <p className="ab-sub">
          {count.format(worst.length)} of {count.format(judged)} study times with a violation
          {unrecorded > 0 ? ` · ${count.format(unrecorded)} without a recorded value` : ''}
          {judged < points.length ? ` · ${count.format(points.length - judged)} without any load-flow solution` : ''}
          {coverage ? ` · ${coverage}` : ''}
        </p>
        <h4 className="ab-sub">{loading ? 'Highest loading after a contingency' : 'Highest and lowest voltage after a contingency'}{view === 'course' ? '' : ', worst study time'}</h4>
        {!recorded && <div className="ab-empty" role="status">No value was recorded: every converged contingency stays inside the recording limits.</div>}
        {recorded && extremes && <ReactECharts echarts={echarts} option={extremes} notMerge wheelZoomModifier="ctrl" style={{ height: 240 }} exportName={`n1-course-${fileSafe(sweep)}-${metric}`} />}
        {view === 'course' ? <div className="ab-chips">
          {COUNTS.map(([id, name]) => <button key={id} type="button" className="ab-chip" aria-pressed={counted === id} onClick={() => setCounted(id)}>{name}</button>)}
        </div> : <h4 className="ab-sub">Share of study times with a violation</h4>}
        {counts && <ReactECharts echarts={echarts} option={counts} notMerge wheelZoomModifier="ctrl" style={{ height: 170 }} exportName={`n1-course-${fileSafe(sweep)}-${view === 'course' ? counted : 'share'}`} />}
        {worst.length > 0 && <div className="ab-scroll"><table className="ab-table">
          <caption>Study times with a violation, worst first</caption>
          <thead><tr><th>Study time (UTC)</th>{loading ? <><th className="ab-num">Loading</th><th>Element</th><th>Contingency</th></>
            : <><th className="ab-num">Highest</th><th>Element</th><th className="ab-num">Lowest</th><th>Element</th></>}
            <th className="ab-num">Elements</th><th className="ab-num">Contingencies</th></tr></thead>
          <tbody>{(allTimes ? worst : worst.slice(0, FIRST_ROWS)).map((p) => <tr key={p.t}><td>{utc(p.t)}</td>
            {loading ? <><td className="ab-num">{value(p.high)}</td><td>{p.high_element}</td><td>{p.high_contingency}</td></>
              : <><td className="ab-num">{value(p.high)}</td><td>{p.high_element}</td><td className="ab-num">{value(p.low)}</td><td>{p.low_element}</td></>}
            <td className="ab-num">{count.format(p.elements)}</td><td className="ab-num">{count.format(p.contingencies)}</td></tr>)}</tbody>
        </table></div>}
        {worst.length > FIRST_ROWS && <button type="button" className="ab-chip" onClick={() => setAllTimes(!allTimes)}>{allTimes ? `First ${FIRST_ROWS} only` : `Show all ${count.format(worst.length)} study times`}</button>}
        {failed && failed.total > 0 && <>
          <div className="ab-scroll"><table className="ab-table">
            <caption>Contingencies without a load-flow solution, most frequent first (every grid)</caption>
            <thead><tr><th>Contingency</th><th className="ab-num">Study times</th><th>First (UTC)</th><th>Last (UTC)</th></tr></thead>
            <tbody>{(allFailed ? failed.contingencies : failed.contingencies.slice(0, FIRST_ROWS)).map((c) => <tr key={c.id}><td>{c.contingency}</td>
              <td className="ab-num">{count.format(c.times)}</td><td>{utc(c.first)}</td><td>{utc(c.last)}</td></tr>)}</tbody>
          </table></div>
          {failed.total > FIRST_ROWS && <button type="button" className="ab-chip" onClick={() => setAllFailed(!allFailed)}>{allFailed ? `First ${FIRST_ROWS} only` : `Show all ${count.format(failed.total)} contingencies`}</button>}
        </>}
      </>}
    </SectionCard>
  );
}
