import {
  forwardRef,
  useMemo,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type CSSProperties,
  type Ref,
} from 'react';
import { connect, use as registerEcharts, type ECharts, type EChartsCoreOption } from 'echarts/core';
import { ToolboxComponent } from 'echarts/components';
import { useSimulationTime } from '../../hooks/useSimulationTime';

// Every chart offers its picture as PNG (see withExport); registered once for all charts.
registerEcharts([ToolboxComponent]);

type EChartsModule = {
  init: (
    dom: HTMLElement,
    theme?: string | object | null,
    opts?: object,
  ) => ECharts;
};

export interface ReactEChartsHandle {
  getEchartsInstance: () => ECharts | null;
}

interface Props {
  echarts: EChartsModule;
  option: EChartsCoreOption;
  notMerge?: boolean;
  lazyUpdate?: boolean;
  theme?: string | object;
  opts?: { renderer?: 'canvas' | 'svg'; width?: number | string; height?: number | string };
  style?: CSSProperties;
  className?: string;
  onEvents?: Record<string, (params: unknown) => void>;
  /** File name of the PNG download; false hides the download. Charts with their own toolbox keep it. */
  exportName?: string | false;
  /** Let unmodified wheel events scroll the page before ECharts' roam controller consumes them. */
  wheelZoomModifier?: 'ctrl';
}

/** The option with a PNG download in the corner, drawn on the page background so the picture stays readable. */
function withExport(option: EChartsCoreOption, exportName: string | false | undefined): EChartsCoreOption {
  if (exportName === false || (option as { toolbox?: unknown }).toolbox) return option;
  const background = typeof document === 'undefined' ? '#fff' : getComputedStyle(document.body).backgroundColor || '#fff';
  return {
    ...option,
    toolbox: {
      right: 0, top: 0, itemSize: 11,
      feature: { saveAsImage: { title: 'PNG', name: exportName ?? 'chart', pixelRatio: 2, backgroundColor: background } },
    },
  };
}

/** Only interaction settings survive suspension; series data remains owned by the supplied option. */
function rememberInteractions(chart: ECharts): EChartsCoreOption {
  const current = chart.getOption();
  const zoom = (current.dataZoom ?? []) as { start?: number; end?: number }[];
  const legends = (current.legend ?? []) as { selected?: Record<string, boolean> }[];
  return {
    dataZoom: zoom.map(({ start, end }) => ({ start, end })),
    legend: legends.map(({ selected }) => ({ selected })),
  };
}
function restoreInteractions(chart: ECharts, option: EChartsCoreOption, saved: EChartsCoreOption) {
  const restored = {
    ...(option.dataZoom && saved.dataZoom ? { dataZoom: saved.dataZoom } : {}),
    ...(option.legend && saved.legend ? { legend: saved.legend } : {}),
  };
  if (Object.keys(restored).length) chart.setOption(restored);
}

function ReactECharts(
  { echarts, option: given, notMerge = false, lazyUpdate = false, theme, opts, style, className, onEvents, exportName, wheelZoomModifier }: Props,
  ref: Ref<ReactEChartsHandle>,
) {
  const simulation=useSimulationTime();
  const axes=given.xAxis;
  const timeAxis=!!axes&&given.useUTC!==false&&(Array.isArray(axes)?axes:[axes]).every(axis=>(axis as {type?:string}).type==='time');
  const option = useMemo(() => withExport(timeAxis?{useUTC:true,...given}:given, exportName), [given, exportName,timeAxis]);
  const containerRef = useRef<HTMLDivElement>(null);
  const instanceRef = useRef<ECharts | null>(null);
  // Activity suspends chart effects while a card is folded. Keep its small interaction state,
  // without retaining another copy of the plotted raw series.
  const interactions = useRef<EChartsCoreOption>({});
  const viewConfig = JSON.stringify({
    zoom: option.dataZoom && (Array.isArray(option.dataZoom) ? option.dataZoom : [option.dataZoom]).map(z => {
      const config = z as { start?: number; end?: number; startValue?: unknown; endValue?: unknown };
      return [config.start, config.end, config.startValue, config.endValue];
    }),
    legend: option.legend && (Array.isArray(option.legend) ? option.legend : [option.legend]).map(l => (l as { selected?: unknown }).selected),
  });
  const previousViewConfig = useRef(viewConfig);

  useImperativeHandle(
    ref,
    () => ({ getEchartsInstance: () => instanceRef.current }),
    [],
  );

  // The effect below applies option/notMerge/lazyUpdate/opts updates to the
  // existing instance without re-initializing it; read the latest values via
  // ref here so init/dispose isn't tied to their identity. Refreshed after
  // every render (not during render, which is unsafe for refs).
  const initPropsRef = useRef({ option, notMerge, lazyUpdate, opts });
  useEffect(() => {
    initPropsRef.current = { option, notMerge, lazyUpdate, opts };
  });

  // The instance as state as well, so the event bindings below follow it once it exists.
  const [instance, setInstance] = useState<ECharts | null>(null);

  // Init / dispose. Re-runs only when the echarts module or theme identity changes.
  // Each chart starts in a task of its own: a section whose charts mount together (the comparison has five, one of
  // them with a point per line and scenario) would otherwise block scrolling and input for all of them in one go.
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    let inst: ECharts | null = null;
    let ro: ResizeObserver | null = null;
    const timer = window.setTimeout(() => {
      const initial = initPropsRef.current;
      inst = echarts.init(container, theme ?? null, initial.opts);
      instanceRef.current = inst;
      inst.setOption(initial.option, { notMerge: initial.notMerge, lazyUpdate: initial.lazyUpdate });
      restoreInteractions(inst, initial.option, interactions.current);
      // A newer interaction supersedes the last suspended view. Snapshot the new view only
      // on suspension, since getOption clones the full data as well as these small settings.
      const changed = () => { interactions.current = {}; };
      inst.on('datazoom', changed);
      inst.on('legendselectchanged', changed);
      const current = inst;
      ro = new ResizeObserver(([entry]) => {
        const { width, height } = entry.contentRect;
        if (Math.round(width) !== current.getWidth() || Math.round(height) !== current.getHeight()) current.resize();
      });
      ro.observe(container);
      setInstance(inst);
    }, 0);

    return () => {
      window.clearTimeout(timer);
      ro?.disconnect();
      if (inst && !inst.isDisposed()) {
        interactions.current = rememberInteractions(inst);
        inst.dispose();
      }
      instanceRef.current = null;
    };
  }, [echarts, theme]);

  // Apply option updates to the existing instance (until it exists, the init above takes the latest option).
  useEffect(() => {
    if (previousViewConfig.current !== viewConfig) interactions.current = {};
    previousViewConfig.current = viewConfig;
    const chart = instanceRef.current;
    if (!chart || chart.isDisposed()) return;
    chart.setOption(option, { notMerge, lazyUpdate });
    restoreInteractions(chart, option, interactions.current);
  }, [option, notMerge, lazyUpdate, viewConfig]);

  // Bind/unbind event handlers.
  useEffect(() => {
    if (!instance || instance.isDisposed() || !onEvents) return;
    const entries = Object.entries(onEvents);
    for (const [event, handler] of entries) instance.on(event, handler);
    return () => {
      if (instance.isDisposed()) return;
      for (const [event, handler] of entries) instance.off(event, handler);
    };
  }, [instance, onEvents]);

  // ECharts forwards dataZoom and axis-pointer actions between compatible UTC time axes only.
  useEffect(()=>{
    const chart=instanceRef.current;
    if(!chart||chart.isDisposed()||!timeAxis||!simulation.syncCharts)return;
    chart.group='gridlens-utc-time';connect(chart.group);
    return()=>{if(!chart.isDisposed())chart.group='';};
  },[instance,timeAxis,simulation.syncCharts]);
  useEffect(()=>{
    if(!instance||instance.isDisposed()||!timeAxis||!simulation.syncCharts||simulation.time===null)return;
    const x=instance.convertToPixel({xAxisIndex:0},simulation.time*1000);
    if(typeof x==='number'&&Number.isFinite(x))instance.dispatchAction({type:'updateAxisPointer',x,y:instance.getHeight()/2,axesInfo:[{axisDim:'x',axisIndex:0,value:simulation.time*1000}]});
  },[instance,timeAxis,simulation.syncCharts,simulation.time,option]);

  return <div ref={containerRef} style={style} className={`gridlens-echart ${className??''}`}
    onWheelCapture={wheelZoomModifier ? (event) => { if (!event.ctrlKey) event.stopPropagation(); } : undefined} />;
}

export default forwardRef<ReactEChartsHandle, Props>(ReactECharts);
