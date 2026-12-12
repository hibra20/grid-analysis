import { useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent } from 'react';
import { Check, Plus, Grip, GripHorizontal, Maximize2, Minimize2, Minus, RotateCcw, X } from 'lucide-react';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { DataZoomComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import api from '../../api/client';
import type { ChartAnalysis, ChartPanel } from '../../api/chartAnalysis';
import type { MapPlot } from '../../hooks/useMapPlots';
import { useChartTheme } from '../../hooks/useChartTheme';
import { fitMapPlot, mapPlotColor, type PlotBounds, type PlotRect } from '../../util/map/mapPlotWindows';
import type { TimeRange } from '../../util/timeRange';
import { recordedPeriod } from '../../util/recordedTimes';
import { expandClock } from '../../api/simulationClock';
import type { EquipmentAvailability, EquipmentClock, EquipmentTotals, PlotMetric } from '../../api/network';
import RecordedTimePicker from './RecordedTimePicker';
import { loadError } from '../../util/loadError';
import ReactECharts from '../charts/ReactECharts';
import { LiquidGlassSurface } from '../liquid/LiquidGlass';
import InfoBubble from '../InfoBubble';
import { hasSavedMapChart, mapChartKey, saveMapChart } from '../../util/map/mapChartSave';

echarts.use([LineChart, DataZoomComponent, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);
type Scenario = { id: string; name: string; has_qds: boolean };
type Metric = PlotMetric;
const METRICS: { id: Metric; name: string }[] = [
  { id: 'loading', name: 'Auslastung' }, { id: 'voltage', name: 'Spannung' },
  { id: 'active_power', name: 'Wirkleistung' }, { id: 'reactive_power', name: 'Blindleistung' },
  { id: 'cost', name: 'Redispatch-Kosten' }, { id: 'energy', name: 'Redispatch-Energie' },
];
const PLANTS = ['ElmSym', 'ElmGenstat', 'ElmPvsys'];
const amount = (value: number) => value.toLocaleString('de-DE', { maximumFractionDigits: 1 });

/** What a generator delivered in the period: produced energy, and Redispatch energy and cost when supplied. */
function PlantTotals({ totals }: { totals: EquipmentTotals }) {
  const { generation, redispatch } = totals;
  return <dl className="nw-plot-totals" aria-label="Summen im gewählten Zeitraum">
    <div><dt>Erzeugte Energie</dt><dd title={generation ? `Wirkleistung × Zeitschritt über ${amount(generation.hours)} Stunden` : undefined}>{generation ? `${amount(generation.mwh)} MWh` : 'nicht aufgezeichnet'}</dd></div>
    <div><dt>Redispatch-Energie</dt><dd>{redispatch ? `${amount(redispatch.energy_mwh)} MWh` : '–'}</dd></div>
    <div><dt>Redispatch-Kosten</dt><dd>{redispatch ? `${amount(redispatch.cost_eur)} €` : '–'}</dd></div>
    {!redispatch && <p>{totals.delivery ? 'Für dieses Kraftwerk ist im Zeitraum kein Redispatch geliefert.' : 'Diese Datenbank enthält keine Redispatch-Daten. Kosten sind unbekannt, nicht 0 €.'}</p>}
  </dl>;
}

interface Props {
  plots: MapPlot[];
  analysis: string | null;
  scenarioId: string | null;
  scenarios: Scenario[];
  range: TimeRange;
  revision: number;
  onActivate: (id: string) => void;
  onMinimize: (id: string) => void;
  onClose: (id: string) => void;
}

export default function MapTimeSeriesWindows(props: Props) {
  const host = useRef<HTMLDivElement>(null);
  const [bounds, setBounds] = useState<PlotBounds>({ width: 0, height: 0 });
  const theme = useChartTheme();
  useEffect(() => {
    if (!host.current) return;
    const observer = new ResizeObserver(([entry]) => setBounds({ width: entry.contentRect.width, height: entry.contentRect.height }));
    observer.observe(host.current);
    return () => observer.disconnect();
  }, []);
  return <div ref={host} className="nw-plot-layer" aria-label="Zeitreihenfenster">
    {bounds.width > 0 && props.plots.map((plot, index) => <MapPlotWindow key={plot.elementId} {...props} plot={plot}
      bounds={bounds} zIndex={index + 1} color={mapPlotColor(plot.slot, theme.palette, theme.isLight)} />)}
    <div className="nw-plot-dock" aria-label="Geöffnete Plots">
      {props.plots.map(plot => <button key={plot.elementId} type="button" className="nw-button" aria-label={`Plot P${plot.slot + 1}: ${plot.name}${plot.minimized ? ' wiederherstellen' : ' aktivieren'}`}
        aria-pressed={!plot.minimized} onClick={() => props.onActivate(plot.elementId)}
        style={{ '--plot-color': mapPlotColor(plot.slot, theme.palette, theme.isLight) } as CSSProperties}>
        <span className="nw-plot-badge">P{plot.slot + 1}</span><span>{plot.name}</span>{plot.minimized && <Maximize2 size={12} />}
      </button>)}
    </div>
  </div>;
}

function MapPlotWindow({ plot, bounds, zIndex, color, ...props }: Props & { plot: MapPlot; bounds: PlotBounds; zIndex: number; color: string }) {
  const [rect, setRect] = useState<PlotRect>(() => ({ x: 24 + plot.slot % 5 * 36, y: 58 + plot.slot % 5 * 28, width: 560, height: 400 }));
  const [maximized, setMaximized] = useState(false);
  const gesture = useRef<{ mode: 'move' | 'resize'; x: number; y: number; rect: PlotRect } | null>(null);
  const [scenarioChoice, setScenario] = useState(props.scenarioId ?? '');
  const [metricChoice, setMetric] = useState<Metric>(plot.className === 'ElmTerm' ? 'voltage' :
    ['ElmSym', 'ElmGenstat', 'ElmPvsys', 'ElmXnet', 'ElmLod'].includes(plot.className ?? '') ? 'active_power' : 'loading');
  const [reload, setReload] = useState(0);
  const availabilityKey = JSON.stringify([props.analysis, plot.elementId, props.revision, reload]);
  const [availabilityResult, setAvailability] = useState<{key: string; data: EquipmentAvailability} | null>(null);
  const [clockResult, setClock] = useState<{key: string; data: EquipmentClock} | null>(null);
  const [readError, setReadError] = useState<{key: string; message: string} | null>(null);
  const availability = availabilityResult?.key === availabilityKey ? availabilityResult.data : null;
  const scenarios = props.scenarios.filter(item => availability?.scenarios.some(available => available.id === item.id));
  const scenario = scenarios.some(item => item.id === scenarioChoice) ? scenarioChoice : scenarios[0]?.id;
  const metrics = availability?.scenarios.find(item => item.id === scenario)?.metrics ?? [];
  const metric = metrics.some(item => item.id === metricChoice) ? metricChoice : metrics[0]?.id;
  const clockKey = JSON.stringify([availabilityKey, scenario, metric]);
  const clockData = clockResult?.key === clockKey ? clockResult.data.clock : null;
  const stamps = useMemo(() => clockData ? expandClock(clockData) : [], [clockData]);
  const defaultPeriod = recordedPeriod(stamps, props.range);
  const [draftChoice, setDraft] = useState<{key: string; range: TimeRange} | null>(null);
  const [appliedChoice, setApplied] = useState<{key: string; range: TimeRange} | null>(null);
  const period = draftChoice?.key === clockKey ? draftChoice.range : defaultPeriod;
  const applied = appliedChoice?.key === clockKey ? appliedChoice.range : defaultPeriod;
  const periodReady = stamps.length > 0;
  const [result, setResult] = useState<{ key: string; data: ChartAnalysis } | null>(null);
  const [failure, setFailure] = useState<{ key: string; message: string } | null>(null);
  const [savedKey, setSavedKey] = useState<string | null>(null);
  const [saveError, setSaveError] = useState(false);
  const key = JSON.stringify([clockKey, applied.from, applied.to]);
  // Redispatch values cover whole hours: the last chosen hour belongs to the period up to its end.
  const periodEnd = (metric === 'cost' || metric === 'energy') && applied.to !== null ? applied.to + 3599 : applied.to;
  const isPlant = PLANTS.includes(plot.className ?? '');
  const [totalsResult, setTotals] = useState<{ key: string; data: EquipmentTotals } | null>(null);
  const totals = totalsResult?.key === key ? totalsResult.data : null;
  const saveSelection = { analysis: props.analysis, element: plot.elementId, scenario: scenario ?? '', metric: metric ?? 'loading', range: { from: applied.from, to: periodEnd } };
  const saveKey = mapChartKey(saveSelection);
  const previouslySaved = hasSavedMapChart(saveKey);
  const saved = savedKey === saveKey || previouslySaved;
  useEffect(() => {
    const controller = new AbortController();
    api.get<EquipmentAvailability>('/network/equipment-availability', {params: {analysis: props.analysis, element: plot.elementId}, signal: controller.signal})
      .then(({data}) => { if (!controller.signal.aborted) { setAvailability({key: availabilityKey, data}); setReadError(old => old?.key === availabilityKey ? null : old); } })
      .catch(error => { if (!controller.signal.aborted) setReadError({key: availabilityKey, message: loadError(error).message}); });
    return () => controller.abort();
  }, [availabilityKey, props.analysis, plot.elementId]);
  useEffect(() => {
    if (!scenario || !metric || plot.minimized) return;
    const controller = new AbortController();
    api.get<EquipmentClock>('/network/equipment-clock', {params: {analysis: props.analysis, element: plot.elementId, scenario, metric}, signal: controller.signal})
      .then(({data}) => { if (!controller.signal.aborted) { setClock({key: clockKey, data}); setReadError(old => old?.key === clockKey ? null : old); } })
      .catch(error => { if (!controller.signal.aborted) setReadError({key: clockKey, message: loadError(error).message}); });
    return () => controller.abort();
  }, [clockKey, props.analysis, plot.elementId, scenario, metric, plot.minimized]);
  useEffect(() => {
    if (!scenario || !metric || !periodReady || plot.minimized) return;
    const controller = new AbortController();
    setFailure(null);
    api.post<ChartAnalysis>('/custom-charts', { kind: 'timeSeries', analysis: props.analysis, elements: [plot.elementId], scenarios: [scenario],
      metric, start: applied.from, end: periodEnd, aggregation: 'raw', top: 1 }, { signal: controller.signal }).then(({ data }) => {
      if (!controller.signal.aborted) { setResult({ key, data }); setFailure(null); }
    }).catch(error => { if (!controller.signal.aborted) setFailure({ key, message: loadError(error).message }); });
    return () => controller.abort();
  }, [key, props.analysis, plot.elementId, scenario, metric, applied.from, periodEnd, periodReady, plot.minimized]);
  useEffect(() => {
    if (!isPlant || !scenario || !periodReady || plot.minimized) return;
    const controller = new AbortController();
    api.get<EquipmentTotals>('/network/equipment-totals', { params: { analysis: props.analysis, element: plot.elementId, scenario, start: applied.from, end: applied.to }, signal: controller.signal })
      .then(({ data }) => { if (!controller.signal.aborted) setTotals({ key, data }); })
      // The chart shows its own error; without totals the strip is simply left out.
      .catch(() => {});
    return () => controller.abort();
  }, [key, isPlant, props.analysis, plot.elementId, scenario, applied.from, applied.to, periodReady, plot.minimized]);
  const shown = maximized ? { x: 0, y: 0, width: bounds.width, height: bounds.height } : fitMapPlot(rect, bounds);
  const start = (event: PointerEvent<HTMLButtonElement>, mode: 'move' | 'resize') => {
    if (event.button !== 0 || maximized) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    gesture.current = { mode, x: event.clientX, y: event.clientY, rect: shown };
  };
  const move = (event: PointerEvent<HTMLButtonElement>) => {
    const current = gesture.current;
    if (!current) return;
    const dx = event.clientX - current.x, dy = event.clientY - current.y;
    setRect(fitMapPlot(current.mode === 'move' ? { ...current.rect, x: current.rect.x + dx, y: current.rect.y + dy } :
      { ...current.rect, width: Math.min(bounds.width - current.rect.x, current.rect.width + dx), height: Math.min(bounds.height - current.rect.y, current.rect.height + dy) }, bounds));
  };
  const stop = () => { gesture.current = null; };
  const data = result?.key === key ? result.data : null;
  const error = readError && [availabilityKey, clockKey].includes(readError.key) ? readError.message : failure?.key === key ? failure.message : null;
  const invalid = !periodReady || period.from === null || period.to === null || period.from > period.to;
  return <LiquidGlassSurface role="region" aria-label={`Zeitreihe P${plot.slot + 1}: ${plot.name}`} hidden={plot.minimized}
    className="nw-plot-window" style={{ left: shown.x, top: shown.y, width: shown.width, height: shown.height, zIndex, '--plot-color': color } as CSSProperties}
    onPointerDownCapture={() => props.onActivate(plot.elementId)} onFocusCapture={() => props.onActivate(plot.elementId)}
    onPointerDown={event => event.stopPropagation()} onPointerMove={event => event.stopPropagation()}
    onPointerUp={event => event.stopPropagation()} onPointerCancel={event => event.stopPropagation()}
    onPointerOver={event => event.stopPropagation()} onDoubleClick={event => event.stopPropagation()} onWheel={event => event.stopPropagation()}>
    <header className="nw-plot-titlebar">
      <button type="button" className="nw-plot-drag" aria-label={`Plot ${plot.name} verschieben`} title="Ziehen oder Pfeiltasten zum Verschieben"
        onPointerDown={event => start(event, 'move')} onPointerMove={move} onPointerUp={stop} onPointerCancel={stop} onLostPointerCapture={stop}
        onDoubleClick={() => setMaximized(value => !value)} onKeyDown={event => {
          if (!event.key.startsWith('Arrow') || maximized) return;
          event.preventDefault();
          const step = event.shiftKey ? 40 : 10;
          setRect(fitMapPlot({ ...shown, x: shown.x + (event.key === 'ArrowLeft' ? -step : event.key === 'ArrowRight' ? step : 0),
            y: shown.y + (event.key === 'ArrowUp' ? -step : event.key === 'ArrowDown' ? step : 0) }, bounds));
        }}><GripHorizontal size={15} /><span className="nw-plot-badge">P{plot.slot + 1}</span><strong>{plot.name}</strong></button>
      <button type="button" className="nw-icon" aria-label={`Plot ${plot.name} minimieren`} onClick={() => props.onMinimize(plot.elementId)}><Minus size={14} /></button>
      <button type="button" className="nw-icon" aria-label={`Plot ${plot.name} ${maximized ? 'wiederherstellen' : 'maximieren'}`} onClick={() => setMaximized(value => !value)}>{maximized ? <Minimize2 size={14} /> : <Maximize2 size={14} />}</button>
      <button type="button" className="nw-icon" aria-label={`Plot ${plot.name} schließen`} onClick={() => props.onClose(plot.elementId)}><X size={14} /></button>
    </header>
    <div className="nw-plot-content">
      <div className="nw-plot-controls">
        <label>Szenario<select aria-label={`Szenario für ${plot.name}`} value={scenario ?? ''} disabled={!scenarios.length} onChange={event => setScenario(event.target.value)}>
          {!scenarios.length && <option value="">Keine aufgezeichneten Messwerte</option>}{scenarios.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        <label>Messgröße<select aria-label={`Messgröße für ${plot.name}`} value={metric ?? ''} disabled={!metrics.length} onChange={event => setMetric(event.target.value as Metric)}>{!metrics.length && <option value="">Keine Messgrößen</option>}{metrics.map(item => <option key={item.id} value={item.id}>{METRICS.find(metric => metric.id === item.id)?.name} · {item.unit}</option>)}</select></label>
      </div>
      <form className="nw-plot-period" onSubmit={event => { event.preventDefault(); if (!invalid) setApplied({key: clockKey, range: period}); }}>
        <RecordedTimePicker caption="Von" label={`Von für ${plot.name}`} times={stamps} value={period.from} max={period.to} onChange={from => setDraft({key: clockKey, range: {...period, from}})} />
        <RecordedTimePicker caption="Bis" label={`Bis für ${plot.name}`} times={stamps} value={period.to} min={period.from} end onChange={to => setDraft({key: clockKey, range: {...period, to}})} />
        <button type="submit" className="nw-button" disabled={invalid}>Anwenden</button>
        <button type="button" className="nw-icon" disabled={!periodReady} aria-label={`Gesamten Zeitraum für ${plot.name} anzeigen`} onClick={() => {
          const range = {from: stamps[0], to: stamps[stamps.length - 1]};
          setDraft({key: clockKey, range}); setApplied({key: clockKey, range});
        }}><RotateCcw size={14} /></button>
      </form>
      {periodReady && <p className="nw-plot-note">{stamps.length.toLocaleString('de')} gespeicherte Zeitpunkte · Nur Tage und Uhrzeiten mit Messwerten sind auswählbar.</p>}
      {totals && <PlantTotals totals={totals} />}
      {error ? <div className="nw-error" role="alert">{error}<button type="button" className="nw-button" onClick={() => setReload(value => value + 1)}>Erneut laden</button></div> : !availability ? <p className="nw-empty" role="status">Verfügbare Messwerte werden geprüft …</p> : !scenario ? <p className="nw-empty">Für dieses Betriebsmittel sind keine Messwerte gespeichert.</p> : !periodReady || !data ?
        <p className="nw-empty" role="status">Zeitreihe wird geladen …</p> : !data.panels.some(panel => panel.rows.some(row => typeof row.y === 'number')) ?
          <p className="nw-empty">Keine Messwerte für dieses Betriebsmittel, Szenario und Zeitfenster aufgezeichnet. Eine andere Messgröße oder einen anderen Zeitraum wählen.</p> :
          data.panels.map((panel, index) => <MapPlotChart key={`${scenario}|${metric}|${index}`} panel={panel} color={color} />)}
      <footer className="nw-plot-footer"><span className="nw-plot-note">UTC</span>
        <button type="button" className="nw-button" disabled={!scenario || !data?.panels.some(panel=>panel.rows.some(row=>typeof row.y==='number')) || saved} onClick={() => {
          const result = saveMapChart(saveSelection);
          setSaveError(result === 'error');
          if (result !== 'error') setSavedKey(saveKey);
        }}>{saved ? <Check size={13}/> : <Plus size={13}/>} {saved ? 'In Custom Charts gespeichert' : 'Zu Custom Charts'}</button>
        <InfoBubble label={`Informationen zur Zeitreihe ${plot.name}`}><p>Zoom: Mausrad oder Bereichsleiste. Legende: Reihe ein-/ausblenden. Lücken bleiben offen.</p>
          {data&&<p>{data.panels.reduce((sum,panel)=>sum+panel.rows.length,0).toLocaleString('de')} dargestellte Punkte.</p>}{data?.notes.map(note=><p key={note}>{note}</p>)}
        </InfoBubble>
      </footer>
      {saveError&&<p role="alert" className="nw-error">Die Ansicht konnte nicht lokal gespeichert werden. Bitte Browserspeicher prüfen und erneut versuchen.</p>}
    </div>
    {!maximized && <button type="button" className="nw-plot-resize" aria-label={`Größe von Plot ${plot.name} ändern`} title="Ziehen oder Pfeiltasten zum Skalieren"
      onPointerDown={event => start(event, 'resize')} onPointerMove={move} onPointerUp={stop} onPointerCancel={stop} onLostPointerCapture={stop}
      onKeyDown={event => {
        if (!event.key.startsWith('Arrow')) return;
        event.preventDefault();
        setRect(fitMapPlot({ ...shown, width: shown.width + (event.key === 'ArrowLeft' ? -20 : event.key === 'ArrowRight' ? 20 : 0),
          height: shown.height + (event.key === 'ArrowUp' ? -20 : event.key === 'ArrowDown' ? 20 : 0) }, bounds));
      }}><Grip size={16} /></button>}
  </LiquidGlassSurface>;
}

function MapPlotChart({ panel, color }: { panel: ChartPanel; color: string }) {
  const theme = useChartTheme();
  const option = useMemo(() => {
    const groups = new Map<string, (number | null)[][]>();
    for (const row of panel.rows) {
      const label = String(row.label ?? 'Zeitreihe');
      const points = groups.get(label) ?? [];
      points.push([Number(row.x) * 1000, typeof row.y === 'number' && Number.isFinite(row.y) ? row.y : null]);
      groups.set(label, points);
    }
    return {
      useUTC: true, animation: false, backgroundColor: 'transparent', color: [color, ...theme.palette],
      textStyle: { color: theme.text },
      tooltip: { trigger: 'axis' as const, confine: true, backgroundColor: theme.tooltipBg, borderColor: theme.tooltipBorder, textStyle: { color: theme.text } },
      legend: { type: 'scroll' as const, top: 0, textStyle: { color: theme.text, fontSize: 10 } },
      grid: { left: 12, right: 18, top: 38, bottom: 42, outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const },
      xAxis: { type: 'time' as const, axisLabel: { color: theme.mutedText, fontSize: 10 }, axisLine: { lineStyle: { color: theme.axis } } },
      yAxis: { type: 'value' as const, scale: true, name: panel.unit, nameTextStyle: { color: theme.mutedText }, axisLabel: { color: theme.mutedText, fontSize: 10 }, splitLine: { lineStyle: { color: theme.grid } } },
      dataZoom: [{ type: 'inside' as const, xAxisIndex: 0 }, { type: 'slider' as const, xAxisIndex: 0, height: 14, bottom: 4, borderColor: theme.axis, textStyle: { color: theme.mutedText } }],
      series: [...groups].map(([name, data]) => ({ name, type: 'line' as const, data, showSymbol: false, connectNulls: false,
        // The reference run stays in the background: grey and dashed, never mistaken for the scenario.
        ...(name.endsWith(' · REF') ? { lineStyle: { width: 1.4, type: 'dashed' as const, color: theme.mutedText }, itemStyle: { color: theme.mutedText } } : { lineStyle: { width: 1.8 } }) })),
    };
  }, [panel, color, theme]);
  return <div className="nw-plot-chart"><ReactECharts echarts={echarts} option={option} notMerge style={{ height: '100%', minHeight: 160 }} exportName={`netzkarte-${panel.unit}`} /></div>;
}
