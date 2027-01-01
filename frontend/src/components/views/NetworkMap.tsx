import { SlidersHorizontal } from 'lucide-react';
import { sanitizeSvg } from '../../util/sanitizeSvg';
import { useCallback, useEffect, useEffectEvent, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent } from 'react';
import api from '../../api/client';
import { MapBlockCache } from '../../util/map/mapBlocks';
import { LOADING_LIMITS } from '../../config/loadingBands';
import { useAnalysis } from '../../hooks/useAnalysis';
import { useGridFilter } from '../../hooks/useGridFilter';
import { LIGHT_ACROSS_COLORS, type AcrossColors } from '../../util/across/acrossColors';
import { readParam, writeParam } from '../../util/shareLink';
import { costHeatColour, costMagnitude, mapVoltageBounds } from '../../util/map/mapHeat';
import { clearMapBackground, outlineEquipment, outlineMapPlots, prepareHeatBackground } from '../../util/map/mapBackground';
import CgmesDrop from '../network/CgmesDrop';
import MapViewSwitch from '../network/MapViewSwitch';
import { mapIn, mapNetworks, viewOf } from '../../util/map/mapViews';
import MapMapping from '../network/MapMapping';
import MapEquipmentHover from '../network/MapEquipmentHover';
import { clearRoad, drawRoad, drawnEnds, isCircuit, roadEnds, shapeEnds, type RoadEnd, type RoadTerminal } from '../../util/map/mapRoad';
import { SvgMapViewport } from '../../util/map/svgMapViewport';
import { figmaGroupName } from '../../util/map/mapFilter';
import CoffeeLoader from '../ui/CoffeeLoader';
import InfoBubble from '../InfoBubble';
import { MapWorkMarkers, OVERLOAD_ICON, WORK_ICON } from '../../util/map/mapWorkMarkers';
import { levelColour, paintGeneratedLevels, paintVoltageLevels, VOLTAGE_LEGEND } from '../../util/map/voltageLevels';
import { latestStages, networkAt, showVariations, variationSummary, variedElements, variedNodes, type MapVariations } from '../../util/map/mapVariations';
import '../network/mapWorkMarkers.css';
import '../network/mapVariations.css';

interface MapInfo { name: string; bytes: number }
interface MapMatch {
  map: string;
  uuid_layers: number;
  /** Matched elements once: [id, name, grid, nominal kV, class]; the values come in this order. */
  elements: [string, string, string | null, number | null, string | null][];
  /** Layer id -> index in `elements`. */
  layers: Record<string, number>;
  counts: { layers: number; matched: number; elements: number; elements_without_layer: number };
  unmatched_layers: string[];
  elements_without_layer: { element_id: string; name: string; grid: string }[];
  /** Figma IDs drawn more than once: visible, never assigned (absent from older servers). */
  duplicate_layers?: string[];
  mapping?: MappingReport;
}
type MappingIssues = {
  malformed: { line: number }[];
  unknown_figma: { line: number; figma_id: string }[];
  unknown_element: { line: number; figma_id: string; element_id: string }[];
  conflicting: { figma_id: string; lines: number[]; element_ids: string[] }[];
  duplicate: { figma_id: string; lines: number[]; element_id: string }[];
};
/** Where the assignments come from: the optional `<map>.mapping.csv` and the links stored by the dashboard import. */
interface MappingReport {
  verifiable: boolean;
  /** False when the results database could not be opened (absent from older servers). */
  database?: boolean;
  file: { file: string; state: 'absent' | 'read' | 'invalid'; error: string | null; lines: number; empty: number;
    applied: number; unverified: number; issues: MappingIssues };
  /** Only for a map generated from CGMES: linked to the results by mRID. */
  cgmes?: { objects: number; linked: number; ambiguous: number; elements_without_mrid: number } | null;
  /** Links of earlier dashboard imports in the database: no longer applied, offered in the template. */
  stored: number;
}
/** GET /maps/{name}/values: columns in the order of `elements` (m: 0 loading, 1 voltage, null not in the run). */
interface MapValues {
  scenario_id:string;
  t: number;
  in_window: boolean;
  m: ArrayLike<number | null>;
  v: ArrayLike<number | null>;
  valid?: Uint8Array | null;
  planned?: Uint8Array;
  lo: ArrayLike<number | null>;
  up: ArrayLike<number | null>;
  units?: (string|null)[];
  off?: number[];
}
/** Keep the original drawing separate from the result background. */


interface Paint { heatColour?:string; heatDisplay?:string; heatOpacity?:string; offline?: boolean; dimmed?: boolean; filtered?: boolean; strokes: SVGElement[]; dashes: string[]; all: SVGElement[]; opacity: string[]; nodes:SVGGraphicsElement[]; heat: SVGGElement | null; hit:SVGGElement|null; visible:boolean }
interface MapTimings { fetchMs?:number; buildMs?:number; valuesMs?:number; decodeMs?:number; mappingMs?:number; svgMs?:number; cacheBytes?:number; drawMs?:number; hoverMs?:number; labelsMs?:number; shapes?:number; svgBytes?:number }

const stageDate = new Intl.DateTimeFormat('de-DE', { timeZone: 'UTC', dateStyle: 'short', timeStyle: 'short' });
const SHAPES = 'path,line,polyline,polygon,rect,circle,ellipse';
const MIN_ZOOM = 0.5;
const MAX_ZOOM = 40;
/** Equipment without a result, on the white sheet. */
const SHEET_MUTED = '#8a857d';

/** Marks every matched layer (one pass over all ids, not one search per layer) and collects its colour shapes. */
const SVG_UUID = /^_(?:[\da-f]{32}|[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12})$/i;
const DEFINITIONS = 'defs,mask,clipPath,symbol,pattern';
const OWNER = '[data-index],[data-map-object]';

function prepare(svg: SVGSVGElement, layers: Record<string, number>, count: number, uuidMap: boolean): Paint[] {
  const paints: Paint[] = Array.from({ length: count }, () => ({ strokes: [], dashes: [], all: [], opacity: [], nodes:[], heat: null, hit:null,visible:true }));
  const objects: [SVGElement, number][] = [];
  for (const node of svg.querySelectorAll<SVGElement>('[id]')) {
    const matched = Object.hasOwn(layers, node.id);
    if (!matched && !(uuidMap && SVG_UUID.test(node.id))) continue;
    if (uuidMap && node.closest(DEFINITIONS)) continue;
    if (!matched) {
      node.setAttribute('data-map-object', '');
      continue;
    }
    const index = layers[node.id];
    node.setAttribute('data-index', String(index));
    objects.push([node, index]);
  }
  for (const [node, index] of objects) {
    const paint = paints[index];
    if(node instanceof SVGGraphicsElement)paint.nodes.push(node);
    for (const shape of node.matches(SHAPES) ? [node] : node.querySelectorAll<SVGElement>(SHAPES)) {
      if (uuidMap && (shape.closest(OWNER) !== node || shape.closest(DEFINITIONS))) continue;
      const stroke = shape.getAttribute('stroke');
      paint.all.push(shape);
      paint.opacity.push(shape.style.opacity);
      if (stroke && stroke !== 'none') { paint.strokes.push(shape); paint.dashes.push(shape.style.strokeDasharray); }
    }
  }
  return paints;
}

/** Per element the named Figma groups around its layers, outermost first (`Netzkarte › Leitungen 380 › LK1`). */
function groupPaths(svg: SVGSVGElement, paints: Paint[]): string[][] {
  const ids = new Set(Array.from(svg.querySelectorAll('g[id]'), (g) => g.id));
  return paints.map((paint) => {
    const path: string[] = [];
    for (const node of paint.nodes) {
      const own: string[] = [];
      for (let parent = node.parentElement; parent && parent !== (svg as Element); parent = parent.parentElement) {
        if (parent.localName === 'g' && parent.id && !SVG_UUID.test(parent.id) && !parent.hasAttribute('data-index')) own.unshift(figmaGroupName(parent.id, ids));
      }
      for (const group of own) if (!path.includes(group)) path.push(group);
    }
    return path;
  });
}

function sampleAt(values: MapValues, i: number): number | null {
  const value = values.v[i];
  return (values.valid && !values.valid[i]) || value == null || !Number.isFinite(value) ? null : value;
}
function colourOf(values: MapValues, i: number, colors: AcrossColors, muted: string): string {
  const v = sampleAt(values, i);
  if (v === null) return muted;
  if (values.m[i] === 0) {
    const l = LOADING_LIMITS;
    return v >= l.severe ? colors.bands.severe : v > l.clear ? colors.bands.clear : v > l.overload
      ? colors.bands.light : v >= l.warning ? colors.bands.high : colors.bands.ok;
  }
  if (values.m[i] === 2) return colors.lodf;
  const {lower,upper,margin}=mapVoltageBounds(values.units?.[1],values.lo[i],values.up[i]);
  if ((lower!==null&&v<lower)||(upper!==null&&v>upper)) return colors.bands.severe;
  if(lower===null||upper===null)return muted;
  return v < lower + margin || v > upper - margin ? colors.bands.high : colors.bands.ok;
}

function criticalValue(values:MapValues,i:number):boolean {
  const value=sampleAt(values,i);
  const {lower,upper,margin}=mapVoltageBounds(values.units?.[1],values.lo[i],values.up[i]);
  return value!=null&&(values.m[i]===0?value>=LOADING_LIMITS.warning:values.m[i]===1&&
    ((lower!==null&&value<lower+margin)||(upper!==null&&value>upper-margin)));
}

/**
 * The network map at one time: original SVG colours preserve voltage levels; a separate background shows
 * results (branches by loading, busbars by voltage). Hover shows the value, click opens the element in the
 * asset view. Built for large maps: the drawing is inserted once, a new time only changes colours, and zooming and
 * panning update the SVG camera and visible equipment without rebuilding the React scene.
 */
export default function NetworkMap({ scenarioId, t, onPickAsset, onOpenAssetPlot, selectedElementId, onElementsLoaded, onValuesPending, onStagesLoaded, mode='results', resultLayer='combined', confidence='unconfirmed', costs, costScale, dataRevision='', canImportMapping=false, filterMask=null, filterMode='hide', noResultsReason, frameOverlay, plotHighlights, contextInfo, toolbarStart, toolbarEnd }: {
  /** The scenario and time whose results colour the map; null draws the map as a plain drawing (no QDS results). */
  scenarioId: string | null;
  t: number | null;
  /** Why there are no results to show (scenarioId or t null); shown as a notice above the drawing. */
  noResultsReason?: string;
  onPickAsset?: (elementId: string) => void;
  onOpenAssetPlot?: (elementId: string) => void;
  contextInfo?: ReactNode;
  /** Compose the map's own controls into one row with its page-level disclosure and filters. */
  toolbarStart?: ReactNode;
  toolbarEnd?: ReactNode;
  selectedElementId?: string | null;
  frameOverlay?: ReactNode;
  plotHighlights?: { elementId: string; color: string; label: string }[];
  /** The matched elements (in the order of every value array) and the name of the shown map. */
  onElementsLoaded?: (elements: MapMatch['elements'], map: string, groups: string[][]) => void;
  onValuesPending?: (pending: boolean) => void;
  /** The expansion stages of the calculation, once known (empty for a calculation without variations). */
  onStagesLoaded?: (stages: MapVariations['stages']) => void;
  /** The page's map filter: 1 keeps the element at that index of `elements`; null shows everything. */
  filterMask?: Uint8Array | null;
  /** Filtered-out equipment is removed from the drawing ('hide') or drawn faint ('dim'). */
  filterMode?: 'hide' | 'dim';
  mode?: 'results' | 'redispatch';
  resultLayer?: 'combined' | 'voltage';
  confidence?: 'confirmed' | 'not-converged' | 'unconfirmed';
  costs?: { element_id: string; cost_eur: number | null }[];
  costScale?: number;
  dataRevision?: string;
  canImportMapping?: boolean;
}) {
  const { analysis } = useAnalysis();
  const redrawPlotHighlights = useRef<() => void>(() => undefined);
  const redrawWorkMarkers = useRef<() => void>(() => undefined);
  const workMarkers = useRef<MapWorkMarkers | null>(null);
  const overloadMarkers = useRef<MapWorkMarkers | null>(null);
  const pickedOnMap = useRef<string | null>(null);
  const { grid, kv } = useGridFilter();
  // The sheet of the map is white in both themes, so everything drawn on it uses the light colours.
  const colors = LIGHT_ACROSS_COLORS;
  const [list, setList] = useState<{ folder: string; maps: MapInfo[] } | null>(null);
  const [chosen, setChosen] = useState<string | null>(()=>readParam('map'));
  const [mapRevision,setMapRevision]=useState(0);
  const [listError,setListError]=useState('');
  const [map, setMap] = useState<{ key: string; svg: string; match: MapMatch; /** null: could not be read. */ variations: MapVariations | null } | null>(null);
  const [loaded, setValues] = useState<{ map: string; data: MapValues } | null>(null);
  const [error, setError] = useState('');
  const [contrast,setContrast]=useState(()=>readParam('contrast')==='strong'?'strong':'normal');
  // Hovering only focuses the equipment; the comparison of the scenarios opens on click and stays until closed.
  const [hovered,setHovered]=useState<{mapKey:string;index:number}|null>(null);
  const [opened,setOpened]=useState<{mapKey:string;index:number}|null>(null);
  const [profiling]=useState(()=>readParam('perf')==='1');
  const [timings,setTimings]=useState<MapTimings>({});
  const recordTiming=useCallback((part:Partial<MapTimings>)=>{if(profiling)setTimings(previous=>({...previous,...part}));},[profiling]);
  const recordHoverTiming=useCallback((ms:number)=>recordTiming({hoverMs:ms}),[recordTiming]);
  const host = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const tip = useRef<HTMLDivElement>(null);
  const lastPointer=useRef({x:0,y:0});
  const view = useRef({ x: 0, y: 0, k: 1 });
  const pending = useRef(0);
  const viewport=useRef<SvgMapViewport<Paint>|null>(null);
  const backgrounds=useRef<ReturnType<typeof prepareHeatBackground>|null>(null);
  const selectedIndex=useRef<number|undefined>(undefined);
  const paintVisible=useRef<(indices?:Set<number>)=>void>(()=>undefined);
  const labelVisible=useRef<()=>void>(()=>undefined);
  const settleTimer=useRef(0);
  const [visibleCount,setVisibleCount]=useState(0);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const gesture = useRef<{ moved: boolean; distance: number } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    api.get<{ folder: string; maps: MapInfo[] }>('/maps', { signal: controller.signal })
      .then((response) => {setList(response.data);setListError('');})
      .catch(() => { if (!controller.signal.aborted) setListError('Der Kartenordner konnte nicht gelesen werden. Bitte erneut laden.'); });
    return () => controller.abort();
  }, [mapRevision]);
  const name = list?.maps.some(m=>m.name===chosen)?chosen:list?.maps[0]?.name ?? null;
  const mapKey = `${name}|${analysis}|${mapRevision}|${dataRevision}`;
  const openedIndex=opened?.mapKey===mapKey?opened.index:null;
  const focusIndex=hovered?.mapKey===mapKey?hovered.index:openedIndex;
  // Selecting an asset refreshes page details; unchanged cost deliveries must not repaint 30,000 loading halos.
  const activeCosts=mode==='redispatch'?costs:undefined;
  const costsById=useMemo(()=>new Map(activeCosts?.map(c=>[c.element_id,c.cost_eur])??[]),[activeCosts]);
  const maxCost=mode==='redispatch'?(costScale??costMagnitude(activeCosts?.map(c=>c.cost_eur)??[])):0;

  useEffect(() => {
    if (!name) return;
    const controller = new AbortController();
    const started=performance.now();
    const params = analysis === null ? {} : { analysis };
    Promise.all([
      api.get<string>(`/maps/${encodeURIComponent(name)}.svg`, { signal: controller.signal, responseType: 'text' }),
      api.get<MapMatch>(`/maps/${encodeURIComponent(name)}/match`, { signal: controller.signal, params }),
      // The map works without them, but must then say that it shows no network state.
      api.get<MapVariations>(`/maps/${encodeURIComponent(name)}/variations`, { signal: controller.signal, params }).then(answer => answer.data, () => null),
    ])
      .then(([svg, match, variations]) => { setMap({ key: mapKey, svg: svg.data, match: match.data, variations }); setError('');
        recordTiming({fetchMs:performance.now()-started,svgBytes:new Blob([svg.data]).size}); })
      .catch((e: unknown) => {
        if (controller.signal.aborted) return;
        const detail = (e as { response?: { data?: { detail?: string } } }).response?.data?.detail;
        setError(detail ?? 'The network map could not be loaded.');
      });
    return () => controller.abort();
  }, [name, analysis, mapKey,recordTiming]);

  const blockContext = useMemo(() => ({ key: mapKey, cache: new MapBlockCache(async (scenario, time, knownLayout, signal) => {
    const { data } = await api.get<ArrayBuffer>(`/maps/${encodeURIComponent(name ?? '')}/block`, {
      signal, responseType: 'arraybuffer', headers: { Accept: 'application/vnd.gridlens.columns.v1' },
      params: { scenario, t: time, steps: 12, known_layout: knownLayout },
    });
    return data;
  // A new analysis, database revision or mapping has another numerical context.
  }) }), [name, mapKey]);
  const blocks = blockContext.cache;
  useEffect(() => () => blocks.clear(), [blocks]);
  const matchedCount = map?.key === mapKey ? map.match.counts.matched : null;
  const hasResults = scenarioId !== null && t !== null;
  useEffect(() => {
    if (!name || scenarioId === null || t === null || matchedCount === 0) {onValuesPending?.(false);return;}
    const controller = new AbortController();
    onValuesPending?.(true);
    blocks.load(scenarioId, t, controller.signal).then(({ frame, next, timing }) => {
      if (controller.signal.aborted) return;
      setValues({ map: mapKey, data: frame }); setError('');
      onValuesPending?.(false);
      recordTiming({ valuesMs: timing.requestMs, decodeMs: timing.decodeMs, mappingMs: timing.mappingMs, cacheBytes: blocks.info().bytes });
      // Prefetch one adjacent block only near the boundary, so jumps do not download a year.
      if (next !== null && next - t <= 3 * 3600) {
        void blocks.load(scenarioId, next, controller.signal).catch(() => undefined);
      }
    }).catch(() => { if (!controller.signal.aborted) {setError('The values of this time could not be loaded.');onValuesPending?.(false);} });
    return () => controller.abort();
  }, [name, scenarioId, t, mapKey, matchedCount, recordTiming, blocks, onValuesPending]);

  const shownMap = map?.key === mapKey ? map : null;
  const elementIndex=useMemo(()=>new Map(shownMap?.match.elements.map((element,i)=>[element[0],i])??[]),[shownMap]);
  // Values of another map have another order; the previous time of the same map is kept while the next loads.
  const values = loaded?.map === mapKey ? loaded.data : null;
  // The hint appears only when a block takes noticeably long; during playback each step would otherwise flash it.
  const valuesStale = Boolean(shownMap && hasResults && matchedCount !== 0 && (values?.t !== t || values.scenario_id !== scenarioId));
  const [pendingHint, setPendingHint] = useState(false);
  useEffect(() => {
    if (!valuesStale) { setPendingHint(false); return; }
    const timer = window.setTimeout(() => setPendingHint(true), 500);
    return () => window.clearTimeout(timer);
  }, [valuesStale, t]);
  const variations = shownMap?.variations ?? null;
  useEffect(() => { if (shownMap) onStagesLoaded?.(shownMap.variations?.stages ?? []); }, [shownMap, onStagesLoaded]);
  // The equipment goes with the values on the map: while the next time loads, both still show the previous one.
  const networkTime = hasResults ? values?.t ?? t : null;
  const networkState = useMemo(() => variations ? networkAt(variations, networkTime) : null, [variations, networkTime]);
  const varied = useMemo(() => variedElements(networkState, shownMap?.match.layers ?? {}), [networkState, shownMap]);
  const absentRef = useRef<ReadonlySet<number>>(new Set());
  const drawing = useMemo(() => {
    if (!shownMap) return null;
    const svg = sanitizeSvg(shownMap.svg);
    if (!svg) return 'invalid' as const;
    const paints = prepare(svg, shownMap.match.layers, shownMap.match.elements.length, shownMap.match.uuid_layers > 0);
    return { svg, paints, groups: groupPaths(svg, paints), elements: shownMap.match.elements };
  }, [shownMap]);
  const variedObjects = useMemo(() => drawing && drawing !== 'invalid' && variations ? variedNodes(drawing.svg, variations) : null, [drawing, variations]);
  useLayoutEffect(() => {
    absentRef.current = varied.absent;
    if (variedObjects) showVariations(variedObjects, networkState);
  }, [variedObjects, networkState, varied]);
  useEffect(()=>{ if(shownMap&&drawing&&drawing!=='invalid') onElementsLoaded?.(shownMap.match.elements,shownMap.match.map,drawing.groups); },[shownMap,drawing,onElementsLoaded]);
  // A mask of another map (other length) is ignored until the page has recomputed it for this one.
  const mask=filterMask&&filterMask.length===(shownMap?.match.elements.length??-1)?filterMask:null;
  const maskRef=useRef<{mask:Uint8Array|null;hide:boolean}>({mask:null,hide:true});

  // Hiding touches every element once per filter change (not only the visible ones), so panning never reveals
  // filtered-out equipment. The original shapes keep their colours; only their display changes.
  useLayoutEffect(()=>{
    maskRef.current={mask,hide:filterMode==='hide'};
    if(!drawing||drawing==='invalid')return;
    const hide=filterMode==='hide';
    drawing.paints.forEach((paint,i)=>{
      const filtered=Boolean(mask&&hide&&!mask[i]);
      if(filtered===Boolean(paint.filtered))return;
      for(const node of paint.nodes)node.style.display=filtered?'none':'';
      if(paint.hit)paint.hit.style.pointerEvents=filtered?'none':'';
      paint.filtered=filtered;
    });
    paintVisible.current();labelVisible.current();
  },[drawing,mask,filterMode]);

  // The SVG camera and viewport overlays share one update per animation frame.
  const apply = () => {
    pending.current = 0;
    const scene=viewport.current,area=frame.current;
    if(!scene||!area)return;
    const changed = scene.update(view.current,area.clientWidth,area.clientHeight);
    if(changed){
      if(!scene.overview && changed.size)backgrounds.current?.ensure(changed);
      paintVisible.current(changed);labelVisible.current();
      const selected=selectedIndex.current;
      outlineEquipment(scene.svg,selected==null?null:scene.paints[selected]?.heat,'selected');
      redrawPlotHighlights.current();
    }
    redrawWorkMarkers.current();
    window.clearTimeout(settleTimer.current);
    settleTimer.current=window.setTimeout(()=>setVisibleCount(scene.visible.size),120);
  };
  const move = (next: { x: number; y: number; k: number }) => {
    view.current = next;
    if (!pending.current) pending.current = requestAnimationFrame(apply);
  };
  const zoomAt = (px: number, py: number, factor: number) => {
    const v = view.current;
    const k = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, v.k * factor));
    move({ k, x: px - ((px - v.x) * k) / v.k, y: py - ((py - v.y) * k) / v.k });
  };
  const zoomCentre = (factor: number) => {
    const box = frame.current?.getBoundingClientRect();
    if (box) zoomAt(box.width / 2, box.height / 2, factor);
  };
  const fit = () => move({ x: 0, y: 0, k: 1 });
  const detail=()=>{
    const scene=viewport.current,area=frame.current;
    if(scene&&area)move(scene.detail(area.clientWidth,area.clientHeight,selectedElementId?elementIndex.get(selectedElementId):undefined));
  };

  const initialSelectionIndex = useEffectEvent(() => selectedElementId ? elementIndex.get(selectedElementId) : undefined);
  const wheelZoom = useEffectEvent((px: number, py: number, factor: number) => zoomAt(px, py, factor));

  useLayoutEffect(() => {
    const started=performance.now();
    const target = host.current;
    if (!target) return;
    target.replaceChildren();
    target.style.transform='none';
    viewport.current=null;
    if (drawing && drawing !== 'invalid') {
      target.appendChild(drawing.svg);
      backgrounds.current=prepareHeatBackground(drawing.svg, drawing.paints);
      // Voltage levels: lines, busbars and each transformer side take the colour of their nominal voltage. Painted
      // here, before the viewport hides off-screen shapes, because the transformer sides are read from the drawing.
      paintVoltageLevels(drawing.paints, drawing.elements, true);
      paintGeneratedLevels(drawing.svg, true);
      viewport.current=new SvgMapViewport(drawing.svg,drawing.paints);
      workMarkers.current=new MapWorkMarkers(drawing.svg,viewport.current.boxes);
      overloadMarkers.current=new MapWorkMarkers(drawing.svg,viewport.current.boxes,'overload');
    }
    view.current = { x: 0, y: 0, k: 1 };
    const area=frame.current;
    if(viewport.current&&area&&drawing&&drawing!=='invalid'&&drawing.paints.length>2000&&readParam('overview')!=='1')
      view.current=viewport.current.detail(area.clientWidth,area.clientHeight,initialSelectionIndex());
    apply();
    if(drawing&&drawing!=='invalid')recordTiming({buildMs:performance.now()-started,shapes:drawing.paints.reduce((n,p)=>n+p.all.length,0)});
    let width=area?.clientWidth??0,height=area?.clientHeight??0;
    const scene=viewport.current;
    const observer=new ResizeObserver(()=>{
      if(area&&scene&&(width!==area.clientWidth||height!==area.clientHeight)){
        view.current=scene.reframe(area.clientWidth,area.clientHeight,view.current.k);
        width=area.clientWidth;height=area.clientHeight;
      }
      apply();
    });
    if(area)observer.observe(area);
    return ()=>{
      observer.disconnect();window.clearTimeout(settleTimer.current);cancelAnimationFrame(pending.current);
      scene?.dispose();if(viewport.current===scene)viewport.current=null;
      backgrounds.current=null;
      workMarkers.current?.dispose(); workMarkers.current=null;
      overloadMarkers.current?.dispose(); overloadMarkers.current=null;
      if(drawing&&drawing!=='invalid')clearMapBackground(drawing.svg,drawing.paints);
    };
    // Initial scene/selection only; hour/asset changes must not rebuild or reset the viewport.
  }, [drawing,recordTiming]);

  // A new drawing gets the outlines of the current selection and plots.
  useEffect(() => {
    if (!drawing || drawing === 'invalid') return;
    const scene = viewport.current;
    const selected = selectedIndex.current;
    outlineEquipment(drawing.svg, selected == null ? null : drawing.paints[selected]?.heat, 'selected');
    if (scene) redrawPlotHighlights.current();
  }, [drawing]);

  // Only the background changes colour. The SVG's line/fill colours retain their original meaning.
  useEffect(() => {
    if (!drawing || drawing === 'invalid' || !values) return;
    let first=0,second=0;
    const off = new Set(values.off ?? []);
    const isPlanned = (i:number) => varied.off.has(i) || (values.planned ? Boolean(values.planned[i]) : off.has(i));
    const paint=(indices?:Set<number>)=>{
    const started=performance.now();
    const elements = shownMap?.match.elements ?? [];
    const scene=viewport.current;
    const visible = indices ?? scene?.visible;
    if (!visible?.size) return;
    if(scene?.overview)backgrounds.current?.ensure([...visible].filter(i=>(!mask||mask[i]===1)&&(mode==='redispatch'
      ? costsById.get(elements[i]?.[0])!=null&&costsById.get(elements[i]?.[0])!==0 : criticalValue(values,i))),false);
    for(const i of visible){
      const paint=viewport.current?.paints[i];if(!paint)continue;
      // Filters dim the original drawing without replacing its voltage-level colours.
      const [, , elementGrid, elementKv] = elements[i] ?? [];
      const outside = (grid !== null && elementGrid !== grid) || (kv !== null && elementKv !== kv) || (mask !== null && mask[i] !== 1);
      const cost = costsById.get(elements[i]?.[0]);
      const isPlant=['ElmSym','ElmGenstat','ElmPvsys'].includes(elements[i]?.[4]??'');
      const colour = mode==='redispatch'
        ? costHeatColour(cost,maxCost,colors.bands.severe,colors.neg,SHEET_MUTED)
        : (isPlanned(i)||confidence!=='confirmed') && !criticalValue(values,i) ? SHEET_MUTED : colourOf(values, i, colors, SHEET_MUTED);
      let hasHeat = !outside && !varied.absent.has(i) && (!isPlanned(i) || criticalValue(values,i)) && (mode==='redispatch'
        ? isPlant && cost != null : sampleAt(values,i) != null && (values.m[i]===0 || values.m[i]===1));
      if(mode==='results'&&resultLayer==='voltage'&&values.m[i]!==1)hasHeat=false;
      if (paint.heat) {
        if (paint.heatColour !== colour) { paint.heat.style.color = colour; paint.heatColour = colour; }
        const critical=criticalValue(values,i);
        if(viewport.current?.overview)hasHeat=hasHeat&&(mode==='redispatch'?cost!==0:critical);
        const display = hasHeat ? '' : 'none';
        if (paint.heatDisplay !== display) { paint.heat.style.display = display; paint.heatDisplay = display; }
        const opacity=mode==='redispatch'
          ? contrast==='normal'?'0.35':'0.52'
          : critical ? contrast==='normal'?'0.32':'0.50' : contrast==='normal'?'0.16':'0.26';
        if (paint.heatOpacity !== opacity) {
          if (paint.heat.style.strokeOpacity) paint.heat.style.strokeOpacity = opacity;
          else paint.heat.style.opacity = opacity;
          paint.heatOpacity = opacity;
        }
      }
      const offline = isPlanned(i);
      if (offline !== Boolean(paint.offline)) {
        paint.strokes.forEach((shape,j) => { shape.style.strokeDasharray = offline ? '6 5' : paint.dashes[j]; });
        paint.offline = offline;
      }
      if (outside !== Boolean(paint.dimmed)) {
        paint.all.forEach((shape,j) => { shape.style.opacity = outside ? '0.18' : paint.opacity[j]; });
        paint.dimmed = outside;
      }
    }
    recordTiming({svgMs:performance.now()-started});
    if (frame.current) {
      frame.current.dataset.renderedTime = String(values.t);
      frame.current.dataset.renderedScenario = values.scenario_id;
    }
    cancelAnimationFrame(first);cancelAnimationFrame(second);
    if(profiling)first=requestAnimationFrame(()=>{second=requestAnimationFrame(()=>recordTiming({drawMs:performance.now()-started}));});
    };
    paintVisible.current=paint;paint();
    return ()=>{paintVisible.current=()=>undefined;cancelAnimationFrame(first);cancelAnimationFrame(second);};
  }, [drawing, values, colors, grid, kv, shownMap,mode,resultLayer,confidence,costsById,maxCost,contrast,profiling,recordTiming,mask,varied]);

  useLayoutEffect(()=>{
    if(!drawing||drawing==='invalid'||!shownMap)return;
    const i=selectedElementId?elementIndex.get(selectedElementId):undefined;
    selectedIndex.current=i;
    outlineEquipment(drawing.svg,i==null?null:drawing.paints[i]?.heat,'selected');
    if (selectedElementId && pickedOnMap.current === selectedElementId) { pickedOnMap.current = null; return; }
    const scene=viewport.current,area=frame.current;
    if(i===undefined||!scene||!area)return;
    const target=scene.detail(area.clientWidth,area.clientHeight,i),from={...view.current};
    const redraw=()=>{pending.current=0;const changed=scene.update(view.current,area.clientWidth,area.clientHeight);if(changed){if(!scene.overview&&changed.size)backgrounds.current?.ensure(changed);paintVisible.current(changed);labelVisible.current();outlineEquipment(scene.svg,scene.paints[i]?.heat??null,'selected');redrawPlotHighlights.current();}redrawWorkMarkers.current();};
    if(window.matchMedia('(prefers-reduced-motion: reduce)').matches){view.current=target;redraw();setVisibleCount(scene.visible.size);return;}
    let animation=0;const began=performance.now();
    const cancel=()=>cancelAnimationFrame(animation);
    const animate=(now:number)=>{const p=Math.min(1,(now-began)/360),ease=1-(1-p)**3;
      view.current={x:from.x+(target.x-from.x)*ease,y:from.y+(target.y-from.y)*ease,k:from.k+(target.k-from.k)*ease};
      if(!pending.current)pending.current=requestAnimationFrame(redraw);
      if(p<1)animation=requestAnimationFrame(animate);else setVisibleCount(scene.visible.size);
    };
    animation=requestAnimationFrame(animate);area.addEventListener('pointerdown',cancel,{once:true});area.addEventListener('wheel',cancel,{once:true});
    return()=>{cancel();area.removeEventListener('pointerdown',cancel);area.removeEventListener('wheel',cancel);};
  },[drawing,shownMap,selectedElementId,elementIndex]);

  useLayoutEffect(() => {
    const planned = new Set<number>();
    if (values?.planned) { for (let i=0;i<values.planned.length;i++) if (values.planned[i]) planned.add(i); }
    else for (const index of values?.off ?? []) planned.add(index);
    // Branches loaded above their limit (not those switched off for planned work, not unconfirmed results).
    const overloaded = new Set<number>();
    if (values && mode === 'results' && confidence === 'confirmed' && resultLayer !== 'voltage') {
      for (let i = 0; i < values.m.length; i++) {
        const value = sampleAt(values, i);
        if (values.m[i] === 0 && value != null && value > LOADING_LIMITS.overload && !planned.has(i)) overloaded.add(i);
      }
    }
    for (const index of varied.absent) { planned.delete(index); overloaded.delete(index); }
    const redraw = () => {
      const scene=viewport.current, area=frame.current;
      if (!scene || !area) return;
      workMarkers.current?.update(planned,scene.visible,area.clientWidth,area.clientHeight,mask);
      overloadMarkers.current?.update(overloaded,scene.visible,area.clientWidth,area.clientHeight,mask);
    };
    redrawWorkMarkers.current=redraw; redraw();
    return () => { redrawWorkMarkers.current=()=>undefined; };
  }, [drawing, values, mask, mode, confidence, resultLayer, varied]);

  useLayoutEffect(() => {
    if (!drawing || drawing === 'invalid') return;
    const redraw = () => {
      const entries = (plotHighlights ?? []).flatMap(plot => {
        const index = elementIndex.get(plot.elementId);
        if (index === undefined || !viewport.current?.visible.has(index) || (mask && !mask[index])) return [];
        backgrounds.current?.ensure([index], false);
        const heat = drawing.paints[index]?.heat;
        return heat ? [{ heat, color: plot.color, label: plot.label }] : [];
      });
      outlineMapPlots(drawing.svg, entries);
    };
    redrawPlotHighlights.current = redraw;
    redraw();
    return () => { redrawPlotHighlights.current = () => undefined; outlineMapPlots(drawing.svg, []); };
  }, [drawing, plotHighlights, elementIndex, mask]);

  useEffect(()=>{
    if(drawing&&drawing!=='invalid')outlineEquipment(drawing.svg,focusIndex==null?null:drawing.paints[focusIndex]?.heat,'hover');
  },[drawing,focusIndex]);

  // Hovering a circuit greys everything else and shows where it starts and ends. The ends come from the imported
  // connection model; without it only the circuit itself stands out.
  useEffect(()=>{
    if(!drawing||drawing==='invalid'||focusIndex==null)return;
    const element=drawing.elements[focusIndex];
    if(!element||!isCircuit(element[4]))return;
    const controller=new AbortController();
    const draw=(ends:RoadEnd[])=>drawRoad(drawing.svg,drawing.paints[focusIndex].all,
      ends.map(end=>({shapes:drawing.paints[end.index].all,label:end.label})));
    // Without imported connections, the ends are read from the drawing: the busbars the line stops at.
    const fromDrawing=():RoadEnd[]=>{
      const boxes=viewport.current?.boxes, extent=viewport.current?.extent;
      if(!boxes||!extent)return [];
      const busbars=drawing.elements.flatMap((other,i)=>other[4]==='ElmTerm'?[{index:i,box:boxes[i]}]:[]);
      return drawnEnds(shapeEnds(drawing.svg,drawing.paints[focusIndex].all),busbars,extent.width*.008)
        .map(index=>({index,label:drawing.elements[index][1]}));
    };
    // A short pause, so that crossing the map with the pointer does not flash it grey.
    const timer=window.setTimeout(()=>{
      const drawn=fromDrawing();
      draw(drawn);
      api.get<{terminals?:RoadTerminal[]}>('/network/equipment-connections',{params:{analysis,element:element[0],limit:1},signal:controller.signal})
        .then(({data})=>{const known=roadEnds(data.terminals??[],elementIndex);
          if(!controller.signal.aborted&&known.length)draw(known);})
        .catch(()=>{/* The ends read from the drawing stay. */});
    },120);
    return ()=>{window.clearTimeout(timer);controller.abort();clearRoad(drawing.svg);};
  },[drawing,focusIndex,elementIndex,analysis]);

  useEffect(()=>{
    if(!drawing||drawing==='invalid'||!shownMap)return;
    let group:SVGGElement|null=null;
    const label=()=>{
    group?.remove();group=null;
    if(!costs||mode!=='redispatch'||viewport.current?.overview)return;
    const started=performance.now();
    group=document.createElementNS('http://www.w3.org/2000/svg','g');group.setAttribute('data-cost-labels','true');
    for(const item of costs){
      const i=elementIndex.get(item.element_id);
      if(i===undefined||!drawing.paints[i]?.visible||drawing.paints[i]?.filtered||viewport.current?.overview)continue;
      const box=viewport.current?.boxes[i];if(!box)continue;
      const label=document.createElementNS('http://www.w3.org/2000/svg','text');
      label.setAttribute('x',String(box.x+box.width+8));label.setAttribute('y',String(box.y+box.height-3));
      label.setAttribute('text-anchor','start');label.setAttribute('class','ab-map__cost-label');label.setAttribute('data-index',String(i));
      label.textContent=item.cost_eur===null?'RD —':`${item.cost_eur.toLocaleString('de-DE',{maximumFractionDigits:2})} €`;
      group.append(label);
    }
    drawing.svg.append(group);
    recordTiming({labelsMs:performance.now()-started});
    };
    labelVisible.current=label;label();
    return ()=>{labelVisible.current=()=>undefined;group?.remove();};
  },[drawing,shownMap,costs,mode,elementIndex,recordTiming,mask,filterMode]);

  // Wheel and trackpad: smooth zoom around the pointer (a pinch arrives as wheel with ctrlKey, in small steps).
  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    const wheel = (event: WheelEvent) => {
      if(event.target instanceof Element&&event.target.closest('.ab-map__hover, .nw-frame-overlay'))return;
      event.preventDefault();
      const box = element.getBoundingClientRect();
      const step = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY;
      wheelZoom(event.clientX - box.left, event.clientY - box.top, Math.exp(-step * (event.ctrlKey ? 0.01 : 0.0015)));
    };
    element.addEventListener('wheel', wheel, { passive: false });
    return () => element.removeEventListener('wheel', wheel);
    // zoomAt only reads refs.
  }, [drawing]);

  const indexAt = (target: EventTarget | null) => {
    const node = target instanceof Element ? target.closest(OWNER) : null;
    const index = node?.getAttribute('data-index');
    if (index == null) return null;
    const i = Number(index);
    const { mask: current, hide } = maskRef.current;
    return absentRef.current.has(i) || (current && hide && !current[i]) ? null : i;
  };
  const positionTip=()=>{
    const box=tip.current; const area=frame.current?.getBoundingClientRect();
    if(!box||!area||box.hidden)return;
    box.style.maxWidth=`${Math.max(0,area.width-24)}px`;
    box.style.maxHeight=`${Math.max(0,Math.min(520,area.height-24))}px`;
    const {x,y}=lastPointer.current;
    const px=x-area.left,py=y-area.top;
    const left=px+18+box.offsetWidth<area.width?px+18:px-box.offsetWidth-18;
    const top=py+18+box.offsetHeight<area.height?py+18:py-box.offsetHeight-18;
    box.style.transform=`translate(${Math.max(12,Math.min(area.width-box.offsetWidth-12,left))}px,${Math.max(12,Math.min(area.height-box.offsetHeight-12,top))}px)`;
  };
  useLayoutEffect(()=>{
    positionTip();
    const observer=new ResizeObserver(positionTip);
    if(tip.current)observer.observe(tip.current);
    if(frame.current)observer.observe(frame.current);
    return ()=>observer.disconnect();
  },[openedIndex,drawing]);
  const closeTip=()=>setOpened(null);
  const openTip=(i:number,x:number,y:number)=>{
    lastPointer.current={x,y};
    setOpened({mapKey,index:i});
    positionTip();
  };
  const focus=(i:number|null)=>setHovered(old=>i===null?null:old?.mapKey===mapKey&&old.index===i?old:{mapKey,index:i});
  const showTip = (event: ReactPointerEvent | null) => {
    if(event?.target instanceof Element&&event.target.closest('.ab-map__hover')){focus(null);return;}
    focus(event&&shownMap?indexAt(event.target):null);
  };
  const onDown = (event: ReactPointerEvent) => {
    frame.current?.setPointerCapture(event.pointerId);
    pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    const [a, b] = [...pointers.current.values()];
    gesture.current = { moved: false, distance: b ? Math.hypot(a.x - b.x, a.y - b.y) : 0 };
  };
  const onMove = (event: ReactPointerEvent) => {
    const last = pointers.current.get(event.pointerId);
    if (!last || !gesture.current) { showTip(event); return; }
    const now = { x: event.clientX, y: event.clientY };
    pointers.current.set(event.pointerId, now);
    if (pointers.current.size === 2) {  // two fingers: pinch around their middle
      const [a, b] = [...pointers.current.values()];
      const distance = Math.hypot(a.x - b.x, a.y - b.y);
      const area = frame.current!.getBoundingClientRect();
      if (gesture.current.distance > 0) zoomAt((a.x + b.x) / 2 - area.left, (a.y + b.y) / 2 - area.top, distance / gesture.current.distance);
      gesture.current = { moved: true, distance };
      return;
    }
    const dx = now.x - last.x;
    const dy = now.y - last.y;
    if (!gesture.current.moved && Math.abs(dx) + Math.abs(dy) < 3) return;
    gesture.current.moved = true;
    focus(null);
    move({ ...view.current, x: view.current.x + dx, y: view.current.y + dy });
  };
  const onUp = (event: ReactPointerEvent) => {
    pointers.current.delete(event.pointerId);
    const moved = gesture.current?.moved;
    if (pointers.current.size === 0) gesture.current = null;
    if (event.type === 'pointercancel' || moved || !shownMap) return;
    // Pointer capture sends pointerup to the frame; hit-test the SVG underneath the release position.
    const i = indexAt(document.elementFromPoint(event.clientX, event.clientY));
    if (i !== null) { pickedOnMap.current = shownMap.match.elements[i][0]; onPickAsset?.(pickedOnMap.current); openTip(i,event.clientX,event.clientY); }
    else closeTip();
  };
  const onDoubleClick = (event: ReactMouseEvent) => {
    const index = indexAt(document.elementFromPoint(event.clientX, event.clientY));
    if (index !== null && shownMap && onOpenAssetPlot) {
      event.preventDefault(); closeTip(); onOpenAssetPlot(shownMap.match.elements[index][0]); return;
    }
    const area = frame.current?.getBoundingClientRect();
    if (area) zoomAt(event.clientX - area.left, event.clientY - area.top, event.shiftKey ? 1 / 2 : 2);
  };

  const showGenerated=useCallback((maps:string[])=>{
    setChosen(maps[0]);writeParam('map',maps[0]);setMapRevision(n=>n+1);
  },[]);
  const cgmesDrop=(large=false)=>canImportMapping&&<CgmesDrop large={large} onImported={showGenerated}/>;
  const mapFiles=<div id="map-files-panel" className="ab-map__files">
    <p>Aktiver Kartenordner: <code>{list?.folder??'wird geladen …'}</code></p>
    <MapFileSteps />
    {name && map?.match.map === name && map.match.counts.layers > 0 && <MapMapping key={`${name}|${analysis}`} name={name} analysis={analysis}
      canImport={canImportMapping} onImported={()=>setMapRevision(n=>n+1)} />}
    <MapFileRequirements />
    <button type="button" className="ab-chip" onClick={()=>setMapRevision(n=>n+1)}>Karten neu laden</button>
    {listError&&<p role="alert">{listError}</p>}
  </div>;

  // Nothing to filter or to zoom yet: only the place to drop a data set.
  if (list && list.maps.length === 0) {
    return <div className="ab-map ab-map--empty">{cgmesDrop(true) || <p className="across-card__hint">Noch keine Netzkarte.</p>}</div>;
  }
  const m = shownMap?.match;
  const l = LOADING_LIMITS;
  const networks = mapNetworks(list?.maps.map(item => item.name) ?? []);
  const network = networks.find(item => name !== null && item.names.includes(name));
  const showMap = (next: string) => { setChosen(next); writeParam('map', next); };
  const viewControls = <>
        {networks.length > 1 && network && (
          <label className="ab-map__select">Netz <select className="ab-control" aria-label="Netz auswählen" value={networks.indexOf(network)} onChange={(e) => showMap(mapIn(networks[Number(e.target.value)], viewOf(name ?? '')))}>
            {networks.map((item, i) => <option key={item.names[0]} value={i}>{item.label}</option>)}
          </select></label>
        )}
        {network && name && <MapViewSwitch network={network} name={name} onChange={showMap}/>}
        {hasResults&&<label className="ab-map__contrast">Heatmap-Kontrast <select className="ab-control" aria-label="Heatmap-Kontrast" value={contrast} onChange={e=>{setContrast(e.target.value);writeParam('contrast',e.target.value);}}><option value="strong">Stark</option><option value="normal">Dezent</option></select></label>}
        <button type="button" className="ab-chip" onClick={() => zoomCentre(1.5)} aria-label="Zoom in">+</button>
        <button type="button" className="ab-chip" onClick={() => zoomCentre(1 / 1.5)} aria-label="Zoom out">−</button>
        <button type="button" className="ab-chip" onClick={fit}>Gesamtnetz</button>
        {(m?.counts.matched??0)>2000&&<button type="button" className="ab-chip" onClick={detail}>Detailansicht</button>}
        {m&&<span className="ab-sub" title="Sichtbare / zugeordnete Betriebsmittel">{visibleCount.toLocaleString('de-DE')} / {m.counts.matched.toLocaleString('de-DE')}</span>}
  </>;
  return (
    <div className="ab-map" aria-label="Network map">
      <div className="ab-chips ab-map__controls">
        {toolbarStart}
        <div className="ab-map__view-controls">{viewControls}</div>
        <div className="ab-map__view-menu"><InfoBubble label="Kartenansicht und Zoom" icon={<SlidersHorizontal size={16} />}><div className="ab-chips">{viewControls}</div></InfoBubble></div>
        {cgmesDrop()}
        <InfoBubble label="Informationen zur Netzkarte" warning={!hasResults || !!m?.unmatched_layers.length || !!m?.duplicate_layers?.length}>{() => <>
          <h3>Bedienung</h3><p>Klick: Betriebsmittel auswählen. {onOpenAssetPlot?'Doppelklick: Zeitreihe öffnen.':'Doppelklick: vergrößern.'} Mausrad: Zoom. Ziehen: Karte verschieben.</p>
          {contextInfo}
          <h3>Farben und Symbole</h3>
          <p>Linien und Sammelschienen sind nach Nennspannung eingefärbt (rot 380 kV, grün 220 kV, blau 110 kV, orange 30–60 kV, violett bis 20 kV); höhere Ebenen sind zusätzlich dicker gezeichnet. Die Heatmap liegt dahinter. Das Warndreieck kennzeichnet eine Überlastung, das Baustellensymbol eine geplante Freischaltung; eine Zahl fasst benachbarte Symbole zusammen.</p>
          {!hasResults ? <p>{noResultsReason ?? 'Originalzeichnung ohne Ergebnisfarben.'}</p> : mode==='results'?<>{resultLayer!=='voltage'&&<><p>Hintergrund Auslastung:</p>
        {[[colors.bands.ok, `< ${l.warning} %`], [colors.bands.high, `${l.warning}–${l.overload} %`], [colors.bands.light, `${l.overload}–${l.clear} %`],
          [colors.bands.clear, `${l.clear}–${l.severe} %`], [colors.bands.severe, `≥ ${l.severe} %`]].map(([color, text]) => (
          <span key={text} className="ab-map__key"><i style={{ background: color }} />{text}</span>
        ))}
        </>}<span className="ab-sub">Sammelschienen: Spannungsband ({values?.units?.[1]??'Einheit nicht gespeichert'}) · fehlende Grenzen neutral · gestrichelt = geplante Freischaltung{confidence!=='confirmed'?' · Konvergenz unbelegt: neutrale Werte ohne Zulässigkeitsurteil':''}</span></>:<>
          <span className="ab-map__cost-scale" aria-label={`Kostenskala von minus bis plus ${maxCost.toLocaleString('de-DE')} Euro je Stunde`}>
            <span>−{maxCost.toLocaleString('de-DE',{maximumFractionDigits:2})} €</span>
            <i style={{background:`linear-gradient(to right, ${colors.neg}, #e8eef2, ${colors.bands.severe})`}}/>
            <span>+{maxCost.toLocaleString('de-DE',{maximumFractionDigits:2})} € / h</span>
          </span>
          <span className="ab-sub">Kraftwerk-Hintergrund nach Kostenbetrag · gleiche Skala für alle Szenarien dieser Stunde · ohne Hintergrund = keine Kostendaten</span>
        </>}
          {variations && variations.stages.length > 0 && <><h3>Netzvariationen</h3>
            <p>Betriebsmittel erscheinen mit ihrer Ausbaustufe und verschwinden mit ihrem Rückbau; gestrichelt = außer Betrieb. Zeiten in UTC.</p>
            <ul className="ab-map__stages">{variations.stages.map(stage => <li key={`${stage.t}|${stage.label}`} data-in-force={networkTime !== null && stage.t <= networkTime}>{stageDate.format(stage.t * 1000)} · {stage.label}</li>)}</ul>
            {variations.not_drawn_total > 0 && <p>{variations.not_drawn_total.toLocaleString('de-DE')} geänderte Leitungen oder Transformatoren fehlen auf der Karte, zum Beispiel {variations.not_drawn.slice(0, 5).map(item => item.name).join(', ')}. Sie stehen nicht im CGMES-Datensatz oder haben dort eine andere mRID.</p>}
          </>}
          <h3>Karten laden und zuordnen</h3>{mapFiles}
          {m && <MapStatus match={m} hasResults={hasResults} noResultsReason={noResultsReason}/>}
          {m && <details><summary>Zuordnungsdetails</summary><p>Nicht zugeordnete Ebenen: {m.unmatched_layers.join(', ') || 'keine'}</p><p>{m.counts.elements_without_layer.toLocaleString('de-DE')} Betriebsmittel ohne Kartenebene.</p></details>}
        </>}</InfoBubble>
        {toolbarEnd}
      </div>
      {profiling&&<details className="ab-map__performance" open>
        <summary>Performance · {(m?.counts.matched??0).toLocaleString('de-DE')} Betriebsmittel · {(timings.shapes??0).toLocaleString('de-DE')} Originalformen · {((timings.svgBytes??0)/1e6).toLocaleString('de-DE',{maximumFractionDigits:2})} MB SVG</summary>
        <div>{([['Karte laden',timings.fetchMs],['SVG-Ebenen aufbauen',timings.buildMs],['Werte übertragen',timings.valuesMs],['Binär dekodieren',timings.decodeMs],['Arrays zuordnen',timings.mappingMs],['SVG aktualisieren',timings.svgMs],['Sichtbarer Zeichenframe',timings.drawMs],['Hover-Daten',timings.hoverMs]] as const).map(([label,ms])=><span key={label}>{label}: <b>{ms==null?'—':`${ms.toLocaleString('de-DE',{maximumFractionDigits:0})} ms`}</b></span>)}</div>
        {mode==='redispatch'&&<div>Kostenlabels aufbauen: <b>{timings.labelsMs==null?'—':`${timings.labelsMs.toLocaleString('de-DE',{maximumFractionDigits:0})} ms`}</b></div>}
        <small>Messung in diesem Browser. Laden enthält Server und Übertragung; Ebenenaufbau misst Einfügen und Erzeugen der Hintergründe ohne XML-Parsing. Zeichenframe enthält zwei Animationsframes, aber keine garantierte GPU-Fertigstellung. Hover ohne die 120-ms-Verzögerung; kurzfristig zwischengespeicherte Antworten können nahezu 0 ms benötigen.</small>
      </details>}
      {(error || drawing === 'invalid') && <div className="ab-empty" role="alert">{error || 'The map is not valid SVG.'}</div>}
      {!shownMap && !error && <CoffeeLoader size="lg" label="Loading network map …" />}
      <div ref={frame} className="ab-map__frame" title={onOpenAssetPlot?'Mausrad: Zoom · Ziehen: Verschieben · Doppelklick auf Betriebsmittel: Zeitreihe':'Mausrad: Zoom · Ziehen: Verschieben · Doppelklick: Vergrößern'}
        onPointerDown={onDown} onPointerMove={onMove} onPointerOver={event=>{if(!pointers.current.size)showTip(event);}} onPointerUp={onUp} onPointerCancel={onUp}
        onPointerLeave={() => showTip(null)} onDoubleClick={onDoubleClick}>
        <div ref={host} className="ab-map__canvas" />
        <div className="ab-map__legend" aria-label="Legende der Karte">
          {VOLTAGE_LEGEND.map(level => <span key={level.id} title={level.hint}><i style={{ background: levelColour(level, true), height: `${2 * level.widthFactor + 1}px` }} />{level.label}</span>)}
          {hasResults && mode === 'results' && <span className="ab-map__legend-mark ab-map__legend-mark--overload"><svg viewBox="0 0 24 24" aria-hidden>{OVERLOAD_ICON.map(d => <path key={d} d={d} />)}</svg>Überlastung</span>}
          <span className="ab-map__legend-mark ab-map__legend-mark--work"><svg viewBox="0 0 24 24" aria-hidden><rect x="2" y="6" width="20" height="8" rx="1" />{WORK_ICON.map(d => <path key={d} d={d} />)}</svg>Wartung</span>
          {hasResults && shownMap && (variations === null
            ? <span className="ab-map__network-state">Netzvariationen nicht lesbar: Die Karte zeigt alle Betriebsmittel.</span>
            : networkState && variations.stages.length > 0 && <span className="ab-map__network-state">
              <b>Netzstand: {latestStages(networkState) || 'vor der ersten Ausbaustufe'}</b>
              {variationSummary(networkState) && <small>{variationSummary(networkState)}</small>}
              {networkState.next && <small>Nächste Stufe: {stageDate.format(networkState.next.t * 1000)}</small>}
            </span>)}
        </div>
        {valuesStale&&pendingHint&&<div className="ab-map__pending" role="status">Stundenwerte werden aktualisiert …</div>}
        <div ref={tip} className="ab-map__hover" hidden={openedIndex===null||!hasResults} role="region" aria-label="Szenarienvergleich des Betriebsmittels" tabIndex={0}
          onPointerDown={event=>event.stopPropagation()} onPointerUp={event=>event.stopPropagation()} onDoubleClick={event=>event.stopPropagation()}
          onKeyDown={event=>{if(event.key==='Escape'){event.stopPropagation();closeTip();}}}>
          <button type="button" className="ab-map__hover-close" aria-label="Szenarienvergleich schließen" onClick={closeTip}>✕</button>
          {openedIndex!==null&&shownMap&&scenarioId!==null&&t!==null&&<MapEquipmentHover showConnections={shownMap.match.elements[openedIndex][0] === selectedElementId} onPickRelated={id => { onPickAsset?.(id); closeTip(); }} analysis={analysis} t={t} elementId={shownMap.match.elements[openedIndex][0]}
            name={shownMap.match.elements[openedIndex][1]} scenarioId={scenarioId} revision={`${mapRevision}|${dataRevision}`} onTiming={profiling?recordHoverTiming:undefined}/>}
        </div>
        <div className="nw-frame-overlay" onPointerDown={event => event.stopPropagation()} onPointerMove={event => event.stopPropagation()}
          onPointerUp={event => event.stopPropagation()} onPointerCancel={event => event.stopPropagation()} onPointerOver={event => event.stopPropagation()}
          onDoubleClick={event => event.stopPropagation()} onWheel={event => event.stopPropagation()}>{frameOverlay}</div>
      </div>
    </div>
  );
}

const ISSUE_TEXT: Record<keyof MappingIssues, string> = {
  malformed: 'Zeilen ohne Figma-ID oder mit zu wenigen Spalten',
  unknown_figma: 'Figma-IDs, die in der SVG nicht (oder doppelt) vorkommen',
  unknown_element: 'element_ids, die die gewählte Berechnung nicht kennt',
  conflicting: 'Figma-IDs mit widersprüchlichen Zielen (nicht übernommen)',
  duplicate: 'Figma-IDs mehrfach mit gleichem Ziel (einmal übernommen)',
};
const issueLine = (kind: keyof MappingIssues, item: MappingIssues[keyof MappingIssues][number]): string => {
  const i = item as Partial<{ line: number; lines: number[]; figma_id: string; element_id: string; element_ids: string[] }>;
  const where = i.line !== undefined ? `Zeile ${i.line}` : `Zeilen ${i.lines?.join(', ')}`;
  if (kind === 'malformed') return where;
  if (kind === 'unknown_element') return `${where}: ${i.figma_id} → ${i.element_id}`;
  if (kind === 'conflicting') return `${where}: ${i.figma_id} → ${i.element_ids?.join(' / ')}`;
  if (kind === 'duplicate') return `${where}: ${i.figma_id} → ${i.element_id}`;
  return `${where}: ${i.figma_id}`;
};

/**
 * What the map can do right now, in three independent levels: drawing (always), assignment to PowerFactory
 * elements (optional CSV or stored links) and results (QDS of the chosen case). A missing CSV is no error.
 */
function MapStatus({ match: m, hasResults, noResultsReason }: { match: MapMatch; hasResults: boolean; noResultsReason?: string }) {
  const report = m.mapping;
  const file = report?.file;
  const issues = file ? (Object.keys(ISSUE_TEXT) as (keyof MappingIssues)[]).filter((kind) => file.issues[kind].length > 0) : [];
  const duplicates = m.duplicate_layers ?? [];
  const warn = issues.length > 0 || file?.state === 'invalid' || duplicates.length > 0;
  const headline = m.counts.layers === 0
    ? 'Karte geladen – die SVG enthält keine zuordenbaren Objekte (UUID-Gruppen oder Ebenen unter „Elements“).'
    : m.counts.matched === 0 ? 'Karte geladen – keine PowerFactory-Zuordnung vorhanden.'
    : `Karte geladen – ${m.counts.matched.toLocaleString('de-DE')} von ${m.counts.layers.toLocaleString('de-DE')} Betriebsmitteln zugeordnet.`;
  const cgmes = report?.cgmes;
  const source = !file || (cgmes && file.state === 'absent') ? null
    : file.state === 'absent' ? `Keine Zuordnungsdatei ${file.file} im Kartenordner (optional).`
    : file.state === 'invalid' ? `Zuordnungsdatei ${file.file} nicht verwendet: ${file.error}`
    : `Zuordnungsdatei ${file.file}: ${file.applied.toLocaleString('de-DE')} Zuordnungen übernommen${file.empty ? `, ${file.empty.toLocaleString('de-DE')} Zeilen ohne element_id` : ''}.`;
  return <div className={`ab-map__status${warn ? ' ab-map__status--warn' : ''}`} role="status">
    <p><strong>{headline}</strong></p>
    {m.counts.matched === 0 && m.counts.layers > 0 && <p>Zoom und Verschieben funktionieren; Betriebsmittel sind nicht auswählbar und es gibt keine Messwerte oder Ergebnisfarben.</p>}
    {source && <p>{source}</p>}
    {cgmes && <p>Aus CGMES erzeugt: {cgmes.linked.toLocaleString('de-DE')} von {cgmes.objects.toLocaleString('de-DE')} gezeichneten Objekten über die mRID mit der Berechnung verknüpft.{cgmes.elements_without_mrid > 0 && ` ${cgmes.elements_without_mrid.toLocaleString('de-DE')} Betriebsmittel der Berechnung haben keine mRID.`}{cgmes.ambiguous > 0 && ` ${cgmes.ambiguous.toLocaleString('de-DE')} mRIDs sind mehrfach vergeben und werden nicht verwendet.`}</p>}
    {cgmes && <p>Je Station und Spannungsebene ist eine Sammelschiene gezeichnet; sie zeigt den Knoten mit den meisten Anschlüssen. Leitungen ohne Verlauf im GL-Profil sind auf der Geokarte nur als Verbindung dargestellt.</p>}
    {report && report.stored > 0 && <p>{report.stored.toLocaleString('de-DE')} frühere Dashboard-Zuordnungen sind nicht mehr wirksam; sie stehen als Vorschlag in der CSV-Vorlage („Figma-Karte laden · Speicherort & Zuordnung“).</p>}
    {report?.database === false && <p>Die Ergebnisdatenbank ist nicht erreichbar; die Karte wird allein aus der SVG gezeichnet.</p>}
    {report && !report.verifiable && <p>Keine PowerFactory-Berechnung geöffnet: Zuordnungen lassen sich nicht gegen den Betriebsmittelkatalog prüfen und werden deshalb nicht angewendet{file?.unverified ? ` (${file.unverified.toLocaleString('de-DE')} Zeilen warten auf Prüfung)` : ''}.</p>}
    {m.counts.matched > 0 && !hasResults && <p>Keine Messwerte: {noResultsReason ?? 'Für diese Auswahl liegen keine QDS-Ergebnisse vor.'} Zugeordnete Betriebsmittel bleiben auswählbar.</p>}
    {warn && <details className="ab-map__status-issues"><summary>Zuordnungsprobleme anzeigen</summary>
      {file?.state === 'invalid' && <p>Die Datei wurde komplett ignoriert; kein Objekt ist zugeordnet.</p>}
      {issues.map((kind) => <div key={kind}><p>{ISSUE_TEXT[kind]}: {file!.issues[kind].length.toLocaleString('de-DE')}</p>
        <ul>{file!.issues[kind].map((item, i) => <li key={i}>{issueLine(kind, item)}</li>)}</ul></div>)}
      {duplicates.length > 0 && <div><p>In der SVG doppelt vergebene Figma-IDs (sichtbar, nie zugeordnet): {duplicates.length}</p><ul>{duplicates.map((id) => <li key={id}>{id}</li>)}</ul></div>}
    </details>}
  </div>;
}

function MapFileSteps() {
  return <>
    <p>Am einfachsten: einen CGMES-Datensatz (XML oder ZIP) auf die Seite ziehen. Geokarte und Single Line werden erzeugt und über die mRID mit den Ergebnissen verknüpft. Alternativ eine eigene Zeichnung:</p>
    <ol><li>Netzplan in Figma als SVG mit „Include id attribute“ exportieren.</li>
      <li>Die SVG-Datei in diesen Ordner kopieren, zum Beispiel <code>nord.svg</code>. Mehrere Karten können nebeneinander liegen.</li>
      <li>„Karten neu laden“ klicken und oben das Netz auswählen. Der Server muss nicht neu gestartet werden.</li></ol>
    <p>Die SVG allein genügt für die Anzeige. Nur <code>nord.mapping.csv</code> (Spalten <code>figma_id,element_id</code>, Komma oder Semikolon, UTF-8) neben <code>nord.svg</code> macht Betriebsmittel auswählbar und liefert Messwerte; die Datei wird bei „Karten neu laden“ ohne Neustart erkannt.</p>
    <p>Für UUID-Karten trägt jede Objektgruppe ihre Figma-ID mit führendem Unterstrich. Bei älteren Karten stehen die Ebenen unter „Elements“ oder „Generators“; ihre Ebenennamen sind dann die <code>figma_id</code>.</p>
  </>;
}

function MapFileRequirements() {
  return <p>Für Messwerte zusätzlich: Ergebnisdatenbank mit Stammdaten, Szenarien und Zeitreihen (bei Parquet-Speicherung auch der zugehörige <code>.values</code>-Ordner). Für Redispatch: Stunden-CSV mit Szenario-ID, Kraftwerk-ID, UTC-Intervall, MWh und €/MWh. Die CSV-Vorlage schlägt für ältere Karten passende PowerFactory-Namen vor; wirksam werden sie erst als gespeicherte Datei.</p>;
}
