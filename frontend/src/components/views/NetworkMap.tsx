import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent } from 'react';
import api from '../../api/client';
import { ASSESSMENT } from '../../config/assessment';
import { LOADING_LIMITS } from '../../config/loadingBands';
import { useAnalysis } from '../../hooks/useAnalysis';
import { useChartTheme } from '../../hooks/useChartTheme';
import { useGridFilter } from '../../hooks/useGridFilter';
import { readAcrossColors, type AcrossColors } from '../../util/acrossColors';
import { readParam, writeParam } from '../../util/shareLink';
import { costHeatColour, costMagnitude } from '../../util/mapHeat';
import { clearMapBackground, outlineEquipment, prepareHeatBackground } from '../../util/mapBackground';
import MapMapping from '../network/MapMapping';
import MapEquipmentHover from '../network/MapEquipmentHover';
import { SvgMapViewport } from '../../util/svgMapViewport';
import { figmaGroupName } from '../../util/mapFilter';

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
  ambiguous_layers: string[];
  repeated_layers: string[];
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
  file: { file: string; state: 'absent' | 'read' | 'invalid'; error: string | null; lines: number; empty: number;
    applied: number; unverified: number; issues: MappingIssues };
  stored: number;
  stored_unknown: string[];
  overridden: { figma_id: string; stored: string; file: string }[];
}
/** GET /maps/{name}/values: columns in the order of `elements` (m: 0 loading, 1 voltage, null not in the run). */
interface MapValues {
  scenario_id:string;
  t: number;
  in_window: boolean;
  m: (0 | 1 | 2 | null)[];
  v: (number | null)[];
  lo: (number | null)[];
  up: (number | null)[];
  off: number[];
}
/** Keep the original drawing separate from the result background. */
type MapColumns = Pick<MapValues, 'm' | 'lo' | 'up'>;
type DisplayValues = Omit<MapValues, keyof MapColumns> & Partial<MapColumns> & { layout: string };

interface Paint { offline?: boolean; dimmed?: boolean; filtered?: boolean; strokes: SVGElement[]; dashes: string[]; all: SVGElement[]; opacity: string[]; nodes:SVGGraphicsElement[]; heat: SVGGElement | null; hit:SVGGElement|null; visible:boolean }
interface MapTimings { fetchMs?:number; buildMs?:number; valuesMs?:number; drawMs?:number; hoverMs?:number; labelsMs?:number; shapes?:number; svgBytes?:number }

const SHAPES = 'path,line,polyline,polygon,rect,circle,ellipse';
const DROP = 'script,foreignObject,iframe,object,embed,audio,video';
const MIN_ZOOM = 0.5;
const MAX_ZOOM = 40;

/** The SVG of a map as DOM, without anything that could run: scripts, embedded documents, handlers, links out. */
function sanitize(text: string): SVGSVGElement | null {
  const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
  const svg = doc.documentElement;
  if (doc.querySelector('parsererror') || svg.nodeName.toLowerCase() !== 'svg') return null;
  svg.querySelectorAll(DROP).forEach((node) => node.remove());
  const walker = doc.createTreeWalker(svg, NodeFilter.SHOW_ELEMENT);
  do {
    const node = walker.currentNode as Element;
    for (const attribute of node.getAttributeNames()) {
      const name = attribute.toLowerCase();
      if (name.startsWith('on')) node.removeAttribute(attribute);
      else if (name === 'href' || name === 'xlink:href') {
        const value = node.getAttribute(attribute)!.trim().toLowerCase();
        if (!value.startsWith('#') && !value.startsWith('data:image/')) node.removeAttribute(attribute);
      }
    }
  } while (walker.nextNode());
  svg.removeAttribute('width');
  svg.removeAttribute('height');
  svg.setAttribute('class', 'ab-map__svg');
  return document.adoptNode(svg) as unknown as SVGSVGElement;
}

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

function colourOf(values: MapValues, i: number, colors: AcrossColors, muted: string): string {
  const v = values.v[i];
  if (v === null) return muted;
  if (values.m[i] === 0) {
    const l = LOADING_LIMITS;
    return v >= l.severe ? colors.bands.severe : v > l.clear ? colors.bands.clear : v > l.overload
      ? colors.bands.light : v >= l.warning ? colors.bands.high : colors.bands.ok;
  }
  if (values.m[i] === 2) return colors.lodf;
  const lower = values.lo[i] ?? ASSESSMENT.voltageBandPu.lower;
  const upper = values.up[i] ?? ASSESSMENT.voltageBandPu.upper;
  if (v < lower || v > upper) return colors.bands.severe;
  return v < lower + ASSESSMENT.voltageMarginPu || v > upper - ASSESSMENT.voltageMarginPu ? colors.bands.high : colors.bands.ok;
}

function criticalValue(values:MapValues,i:number):boolean {
  const value=values.v[i];
  return value!=null&&(values.m[i]===0?value>=LOADING_LIMITS.warning:values.m[i]===1&&
    (value<(values.lo[i]??ASSESSMENT.voltageBandPu.lower)+ASSESSMENT.voltageMarginPu || value>(values.up[i]??ASSESSMENT.voltageBandPu.upper)-ASSESSMENT.voltageMarginPu));
}

/**
 * The network map at one time: original SVG colours preserve voltage levels; a separate background shows
 * results (branches by loading, busbars by voltage). Hover shows the value, click opens the element in the
 * asset view. Built for large maps: the drawing is inserted once, a new time only changes colours, and zooming and
 * panning update the SVG camera and visible equipment without rebuilding the React scene.
 */
export default function NetworkMap({ scenarioId, t, onPickAsset, selectedElementId, onElementsLoaded, mode='results', costs, costScale, dataRevision='', canImportMapping=false, filterMask=null, filterMode='hide', noResultsReason }: {
  /** The scenario and time whose results colour the map; null draws the map as a plain drawing (no QDS results). */
  scenarioId: string | null;
  t: number | null;
  /** Why there are no results to show (scenarioId or t null); shown as a notice above the drawing. */
  noResultsReason?: string;
  onPickAsset?: (elementId: string) => void;
  selectedElementId?: string | null;
  /** The matched elements (in the order of every value array) and the name of the shown map. */
  onElementsLoaded?: (elements: MapMatch['elements'], map: string, groups: string[][]) => void;
  /** The page's map filter: 1 keeps the element at that index of `elements`; null shows everything. */
  filterMask?: Uint8Array | null;
  /** Filtered-out equipment is removed from the drawing ('hide') or drawn faint ('dim'). */
  filterMode?: 'hide' | 'dim';
  mode?: 'results' | 'redispatch';
  costs?: { element_id: string; cost_eur: number | null }[];
  costScale?: number;
  dataRevision?: string;
  canImportMapping?: boolean;
}) {
  const { analysis } = useAnalysis();
  const { grid, kv } = useGridFilter();
  const theme = useChartTheme();
  const colors = useMemo(() => readAcrossColors(theme.isLight), [theme.isLight]);
  const [list, setList] = useState<{ folder: string; maps: MapInfo[] } | null>(null);
  const [chosen, setChosen] = useState<string | null>(()=>readParam('map'));
  const [mapRevision,setMapRevision]=useState(0);
  const [listError,setListError]=useState('');
  const [map, setMap] = useState<{ key: string; svg: string; match: MapMatch } | null>(null);
  const [loaded, setValues] = useState<{ map: string; data: MapValues } | null>(null);
  const layout = useRef<{ map: string; token: string; columns: MapColumns } | null>(null);
  const [error, setError] = useState('');
  const [contrast,setContrast]=useState(()=>readParam('contrast')==='strong'?'strong':'normal');
  const [hovered,setHovered]=useState<{mapKey:string;index:number}|null>(null);
  const [profiling]=useState(()=>readParam('perf')==='1');
  const [timings,setTimings]=useState<MapTimings>({});
  const recordTiming=useCallback((part:Partial<MapTimings>)=>{if(profiling)setTimings(previous=>({...previous,...part}));},[profiling]);
  const recordHoverTiming=useCallback((ms:number)=>recordTiming({hoverMs:ms}),[recordTiming]);
  const host = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const tip = useRef<HTMLDivElement>(null);
  const lastPointer=useRef({x:0,y:0});
  const hideTimer=useRef(0);
  const hoverKey=useRef('');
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
  const mapKey = `${name}|${analysis}|${mapRevision}`;
  const hoveredIndex=hovered?.mapKey===mapKey?hovered.index:null;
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
    ])
      .then(([svg, match]) => { setMap({ key: mapKey, svg: svg.data, match: match.data }); setError('');
        recordTiming({fetchMs:performance.now()-started,svgBytes:new Blob([svg.data]).size}); })
      .catch((e: unknown) => {
        if (controller.signal.aborted) return;
        const detail = (e as { response?: { data?: { detail?: string } } }).response?.data?.detail;
        setError(detail ?? 'The network map could not be loaded.');
      });
    return () => controller.abort();
  }, [name, analysis, mapKey,recordTiming]);

  // Without a scenario, a time or a single assigned layer there are no values to colour the drawing with.
  const matchedCount = map?.key === mapKey ? map.match.counts.matched : null;
  const hasResults = scenarioId !== null && t !== null;
  // The previous time's colours stay until the next time has arrived.
  useEffect(() => {
    if (!name || scenarioId === null || t === null || matchedCount === 0) return;
    const controller = new AbortController();
    const started=performance.now();
    const previous = layout.current?.map === mapKey ? layout.current : null;
    api.get<DisplayValues>(`/maps/${encodeURIComponent(name)}/values`, {
      signal: controller.signal,
      params: { scenario: scenarioId, t, display: true, known_layout: previous?.token },
    }).then(({ data }) => {
      if (controller.signal.aborted) return;
      const columns = data.m && data.lo && data.up ? { m: data.m, lo: data.lo, up: data.up }
        : previous?.token === data.layout ? previous.columns : null;
      if (!columns) throw new Error('Missing map layout');
      layout.current = { map: mapKey, token: data.layout, columns };
      setValues({ map: mapKey, data: { ...data, ...columns } });
      recordTiming({ valuesMs: performance.now() - started });
    }).catch(() => { if (!controller.signal.aborted) setError('The values of this time could not be loaded.'); });
    return () => controller.abort();
  }, [name, scenarioId, t, mapKey, matchedCount, recordTiming]);

  const shownMap = map?.key === mapKey ? map : null;
  const elementIndex=useMemo(()=>new Map(shownMap?.match.elements.map((element,i)=>[element[0],i])??[]),[shownMap]);
  // Values of another map have another order; the previous time of the same map is kept while the next loads.
  const values = loaded?.map === mapKey ? loaded.data : null;
  const drawing = useMemo(() => {
    if (!shownMap) return null;
    const svg = sanitize(shownMap.svg);
    if (!svg) return 'invalid' as const;
    const paints = prepare(svg, shownMap.match.layers, shownMap.match.elements.length, shownMap.match.uuid_layers > 0);
    return { svg, paints, groups: groupPaths(svg, paints) };
  }, [shownMap]);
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
    }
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
      viewport.current=new SvgMapViewport(drawing.svg,drawing.paints);
    }
    view.current = { x: 0, y: 0, k: 1 };
    const area=frame.current;
    if(viewport.current&&area&&drawing&&drawing!=='invalid'&&drawing.paints.length>2000&&readParam('overview')!=='1')
      view.current=viewport.current.detail(area.clientWidth,area.clientHeight,selectedElementId?elementIndex.get(selectedElementId):undefined);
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
      if(drawing&&drawing!=='invalid')clearMapBackground(drawing.svg,drawing.paints);
    };
    // Initial scene/selection only; hour/asset changes must not rebuild or reset the viewport.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [drawing,recordTiming]);

  // Only the background changes colour. The SVG's line/fill colours retain their original meaning.
  useEffect(() => {
    if (!drawing || drawing === 'invalid' || !values) return;
    let first=0,second=0;
    const off = new Set(values.off);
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
        ? costHeatColour(cost,maxCost,colors.bands.severe,colors.neg,theme.mutedText)
        : off.has(i) ? theme.mutedText : colourOf(values, i, colors, theme.mutedText);
      let hasHeat = !outside && !off.has(i) && (mode==='redispatch'
        ? isPlant && cost != null : values.v[i] != null && (values.m[i]===0 || values.m[i]===1));
      if (paint.heat) {
        paint.heat.style.color = colour;
        const critical=criticalValue(values,i);
        if(viewport.current?.overview)hasHeat=hasHeat&&(mode==='redispatch'?cost!==0:critical);
        paint.heat.style.display = hasHeat ? '' : 'none';
        const opacity=mode==='redispatch'
          ? contrast==='normal'?'0.35':'0.52'
          : critical ? contrast==='normal'?'0.32':'0.50' : contrast==='normal'?'0.16':'0.26';
        if (paint.heat.style.strokeOpacity) paint.heat.style.strokeOpacity = opacity;
        else paint.heat.style.opacity = opacity;
      }
      const offline = off.has(i);
      if (offline !== Boolean(paint.offline)) {
        paint.strokes.forEach((shape,j) => { shape.style.strokeDasharray = offline ? '6 5' : paint.dashes[j]; });
        paint.offline = offline;
      }
      if (outside !== Boolean(paint.dimmed)) {
        paint.all.forEach((shape,j) => { shape.style.opacity = outside ? '0.18' : paint.opacity[j]; });
        paint.dimmed = outside;
      }
    }
    cancelAnimationFrame(first);cancelAnimationFrame(second);
    if(profiling)first=requestAnimationFrame(()=>{second=requestAnimationFrame(()=>recordTiming({drawMs:performance.now()-started}));});
    };
    paintVisible.current=paint;paint();
    return ()=>{paintVisible.current=()=>undefined;cancelAnimationFrame(first);cancelAnimationFrame(second);};
  }, [drawing, values, colors, theme.mutedText, grid, kv, shownMap,mode,costsById,maxCost,contrast,profiling,recordTiming,mask]);

  useLayoutEffect(()=>{
    if(!drawing||drawing==='invalid'||!shownMap)return;
    const i=selectedElementId?elementIndex.get(selectedElementId):undefined;
    selectedIndex.current=i;
    outlineEquipment(drawing.svg,i==null?null:drawing.paints[i]?.heat,'selected');
  },[drawing,shownMap,selectedElementId,elementIndex]);

  useEffect(()=>{
    if(drawing&&drawing!=='invalid')outlineEquipment(drawing.svg,hoveredIndex==null?null:drawing.paints[hoveredIndex]?.heat,'hover');
  },[drawing,hoveredIndex]);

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
      if(event.target instanceof Element&&event.target.closest('.ab-map__hover'))return;
      event.preventDefault();
      const box = element.getBoundingClientRect();
      const step = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY;
      zoomAt(event.clientX - box.left, event.clientY - box.top, Math.exp(-step * (event.ctrlKey ? 0.01 : 0.0015)));
    };
    element.addEventListener('wheel', wheel, { passive: false });
    return () => element.removeEventListener('wheel', wheel);
    // zoomAt only reads refs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [drawing]);

  const indexAt = (target: EventTarget | null) => {
    const node = target instanceof Element ? target.closest(OWNER) : null;
    const index = node?.getAttribute('data-index');
    if (index == null) return null;
    const i = Number(index);
    const { mask: current, hide } = maskRef.current;
    return current && hide && !current[i] ? null : i;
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
  },[hoveredIndex,drawing]);
  useEffect(()=>()=>window.clearTimeout(hideTimer.current),[]);
  const keepTip=()=>{window.clearTimeout(hideTimer.current);hideTimer.current=0;};
  const hideTip=()=>{
    if(hideTimer.current)return;
    hideTimer.current=window.setTimeout(()=>{
      hideTimer.current=0;
      if(tip.current?.contains(document.activeElement))return;
      hoverKey.current='';setHovered(null);
    },250);
  };
  const closeTip=()=>{keepTip();hoverKey.current='';setHovered(null);};
  const openTip=(i:number,x:number,y:number)=>{
    keepTip();
    lastPointer.current={x,y};
    const key=`${mapKey}|${i}`;
    if(hoverKey.current!==key){hoverKey.current=key;setHovered({mapKey,index:i});}
    positionTip();
  };
  const showTip = (event: ReactPointerEvent | null) => {
    if(event?.target instanceof Element&&event.target.closest('.ab-map__hover'))return;
    const i = event ? indexAt(event.target) : null;
    if(i===null||!shownMap||!event){hideTip();return;}
    openTip(i,event.clientX,event.clientY);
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
    closeTip();
    move({ ...view.current, x: view.current.x + dx, y: view.current.y + dy });
  };
  const onUp = (event: ReactPointerEvent) => {
    pointers.current.delete(event.pointerId);
    const moved = gesture.current?.moved;
    if (pointers.current.size === 0) gesture.current = null;
    if (event.type === 'pointercancel' || moved || !shownMap) return;
    // Pointer capture sends pointerup to the frame; hit-test the SVG underneath the release position.
    const i = indexAt(document.elementFromPoint(event.clientX, event.clientY));
    if (i !== null) { onPickAsset?.(shownMap.match.elements[i][0]);openTip(i,event.clientX,event.clientY); }
  };
  const onDoubleClick = (event: ReactMouseEvent) => {
    const area = frame.current?.getBoundingClientRect();
    if (area) zoomAt(event.clientX - area.left, event.clientY - area.top, event.shiftKey ? 1 / 2 : 2);
  };

  const mapFiles=<details id="map-files-panel" className="ab-map__files">
    <summary className="ab-chip">Figma-Karte laden · Speicherort & Zuordnung</summary>
    <p>Aktiver Kartenordner: <code>{list?.folder??'wird geladen …'}</code></p>
    <MapFileSteps />
    {name && map?.match.map === name && map.match.counts.layers > 0 && <MapMapping key={`${name}|${analysis}`} name={name} analysis={analysis}
      canImport={canImportMapping} onImported={()=>setMapRevision(n=>n+1)} />}
    <MapFileRequirements />
    <button type="button" className="ab-chip" onClick={()=>setMapRevision(n=>n+1)}>Karten neu laden</button>
    {listError&&<p role="alert">{listError}</p>}
  </details>;

  if (list && list.maps.length === 0) {
    return (
      <div className="ab-map"><p className="across-card__hint">Noch keine SVG-Karte im Kartenordner.</p>{mapFiles}</div>
    );
  }
  const m = shownMap?.match;
  const l = LOADING_LIMITS;
  return (
    <div className="ab-map" aria-label="Network map">
      <div className="ab-chips">
        {list && list.maps.length > 0 && (
          <label className="ab-map__select">Karte <select className="ab-control" aria-label="Netzkarte auswählen" value={name ?? ''} onChange={(e) => {setChosen(e.target.value);writeParam('map',e.target.value);}}>
            {list.maps.map((x) => <option key={x.name} value={x.name}>{x.name}</option>)}
          </select></label>
        )}
        <span className="ab-sub">{hasResults ? "Linienfarben = Spannungsebene · Heatmap im Hintergrund" : "Originalzeichnung ohne Ergebnisfarben"}</span>
        {hasResults&&<label className="ab-map__contrast">Heatmap-Kontrast <select className="ab-control" aria-label="Heatmap-Kontrast" value={contrast} onChange={e=>{setContrast(e.target.value);writeParam('contrast',e.target.value);}}><option value="strong">Stark</option><option value="normal">Dezent</option></select></label>}
        {!hasResults?null:mode==='results'?<><span className="ab-sub">Hintergrund Auslastung:</span>
        {[[colors.bands.ok, `< ${l.warning} %`], [colors.bands.high, `${l.warning}–${l.overload} %`], [colors.bands.light, `${l.overload}–${l.clear} %`],
          [colors.bands.clear, `${l.clear}–${l.severe} %`], [colors.bands.severe, `≥ ${l.severe} %`]].map(([color, text]) => (
          <span key={text} className="ab-map__key"><i style={{ background: color }} />{text}</span>
        ))}
        <span className="ab-sub">Sammelschienen: Spannungsband · gestrichelt = abgeschaltet</span></>:<>
          <span className="ab-map__cost-scale" aria-label={`Kostenskala von minus bis plus ${maxCost.toLocaleString('de-DE')} Euro je Stunde`}>
            <span>−{maxCost.toLocaleString('de-DE',{maximumFractionDigits:2})} €</span>
            <i style={{background:`linear-gradient(to right, ${colors.neg}, #e8eef2, ${colors.bands.severe})`}}/>
            <span>+{maxCost.toLocaleString('de-DE',{maximumFractionDigits:2})} € / h</span>
          </span>
          <span className="ab-sub">Kraftwerk-Hintergrund nach Kostenbetrag · gleiche Skala für alle Szenarien dieser Stunde · ohne Hintergrund = keine Kostendaten</span>
        </>}
        <button type="button" className="ab-chip" onClick={() => zoomCentre(1.5)} aria-label="Zoom in">+</button>
        <button type="button" className="ab-chip" onClick={() => zoomCentre(1 / 1.5)} aria-label="Zoom out">−</button>
        <button type="button" className="ab-chip" onClick={fit}>Gesamtnetz</button>
        {(m?.counts.matched??0)>2000&&<button type="button" className="ab-chip" onClick={detail}>Detailansicht</button>}
        {m&&<span className="ab-sub">{visibleCount.toLocaleString('de-DE')} von {m.counts.matched.toLocaleString('de-DE')} Betriebsmitteln im Ausschnitt{mask?` · Kartenfilter: ${(m.counts.matched-mask.reduce((n,x)=>n+x,0)).toLocaleString('de-DE')} ${filterMode==='hide'?'ausgeblendet':'abgeblendet'}`:''}</span>}
      </div>
      {profiling&&<details className="ab-map__performance" open>
        <summary>Performance · {(m?.counts.matched??0).toLocaleString('de-DE')} Betriebsmittel · {(timings.shapes??0).toLocaleString('de-DE')} Originalformen · {((timings.svgBytes??0)/1e6).toLocaleString('de-DE',{maximumFractionDigits:2})} MB SVG</summary>
        <div>{([['Karte laden',timings.fetchMs],['SVG-Ebenen aufbauen',timings.buildMs],['Stundenwerte laden',timings.valuesMs],['Werte bis zum Zeichenframe',timings.drawMs],['Hover-Daten',timings.hoverMs]] as const).map(([label,ms])=><span key={label}>{label}: <b>{ms==null?'—':`${ms.toLocaleString('de-DE',{maximumFractionDigits:0})} ms`}</b></span>)}</div>
        {mode==='redispatch'&&<div>Kostenlabels aufbauen: <b>{timings.labelsMs==null?'—':`${timings.labelsMs.toLocaleString('de-DE',{maximumFractionDigits:0})} ms`}</b></div>}
        <small>Messung in diesem Browser. Laden enthält Server und Übertragung; Ebenenaufbau misst Einfügen und Erzeugen der Hintergründe ohne XML-Parsing. Zeichenframe enthält zwei Animationsframes, aber keine garantierte GPU-Fertigstellung. Hover ohne die 120-ms-Verzögerung; kurzfristig zwischengespeicherte Antworten können nahezu 0 ms benötigen.</small>
      </details>}
      {mapFiles}
      {m && <MapStatus match={m} hasResults={hasResults} noResultsReason={noResultsReason} />}
      {(error || drawing === 'invalid') && <div className="ab-empty" role="alert">{error || 'The map is not valid SVG.'}</div>}
      {!shownMap && !error && <div className="ab-empty" aria-busy>Loading network map …</div>}
      <div ref={frame} className="ab-map__frame" title="Wheel or pinch: zoom · drag: move · double-click: zoom in (Shift: out)"
        onPointerDown={onDown} onPointerMove={onMove} onPointerOver={event=>{if(!pointers.current.size)showTip(event);}} onPointerUp={onUp} onPointerCancel={onUp}
        onPointerLeave={() => showTip(null)} onDoubleClick={onDoubleClick}>
        <div ref={host} className="ab-map__canvas" />
        {shownMap&&hasResults&&matchedCount!==0&&(values?.t!==t||values.scenario_id!==scenarioId)&&<div className="ab-map__pending" role="status">Stundenwerte werden aktualisiert …</div>}
        <div ref={tip} className="ab-map__hover" hidden={hoveredIndex===null||!hasResults} role="region" aria-label="Stundenvergleich beim Hover" tabIndex={0}
          onPointerEnter={keepTip} onPointerLeave={hideTip} onFocus={keepTip} onBlur={hideTip}
          onPointerDown={event=>event.stopPropagation()} onDoubleClick={event=>event.stopPropagation()}
          onKeyDown={event=>{if(event.key==='Escape'){event.stopPropagation();closeTip();}}}>
          {hoveredIndex!==null&&shownMap&&scenarioId!==null&&t!==null&&<MapEquipmentHover analysis={analysis} t={t} elementId={shownMap.match.elements[hoveredIndex][0]}
            name={shownMap.match.elements[hoveredIndex][1]} scenarioId={scenarioId} revision={`${mapRevision}|${dataRevision}`} onTiming={profiling?recordHoverTiming:undefined}/>}
        </div>
      </div>
      {m && (m.unmatched_layers.length > 0 || m.ambiguous_layers.length > 0 || m.counts.elements_without_layer > 0 || m.repeated_layers.length > 0) && (
        <details className="ab-map__report">
          <summary className="ab-sub">
            {m.counts.matched} of {m.counts.layers} layers matched · {m.counts.elements_without_layer} elements of the analysis without a layer
          </summary>
          {m.unmatched_layers.length > 0 && <p className="ab-sub">Layers without element: {m.unmatched_layers.slice(0,200).join(', ')}{m.unmatched_layers.length>200?' …':''}</p>}
          {m.ambiguous_layers.length > 0 && <p className="ab-sub">Names in several grids (name the layer “grid name”): {m.ambiguous_layers.join(', ')}</p>}
          {m.repeated_layers.length > 0 && <p className="ab-sub">Repeated layer names: {m.repeated_layers.join(', ')}</p>}
          {m.elements_without_layer.length > 0 && (
            <p className="ab-sub">Elements without layer: {m.elements_without_layer.map((e) => `${e.name} (${e.grid})`).join(', ')}
              {m.counts.elements_without_layer > m.elements_without_layer.length ? ' …' : ''}</p>
          )}
        </details>
      )}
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
  const warn = issues.length > 0 || file?.state === 'invalid' || duplicates.length > 0 || (report?.overridden.length ?? 0) > 0;
  const headline = m.counts.layers === 0
    ? 'Karte geladen – die SVG enthält keine zuordenbaren Objekte (UUID-Gruppen oder Ebenen unter „Elements“).'
    : m.counts.matched === 0 ? 'Karte geladen – keine PowerFactory-Zuordnung vorhanden.'
    : `Karte geladen – ${m.counts.matched.toLocaleString('de-DE')} von ${m.counts.layers.toLocaleString('de-DE')} Betriebsmitteln zugeordnet.`;
  const source = !file ? null
    : file.state === 'absent' ? `Keine Zuordnungsdatei ${file.file} im Kartenordner (optional).`
    : file.state === 'invalid' ? `Zuordnungsdatei ${file.file} nicht verwendet: ${file.error}`
    : `Zuordnungsdatei ${file.file}: ${file.applied.toLocaleString('de-DE')} Zuordnungen übernommen${file.empty ? `, ${file.empty.toLocaleString('de-DE')} Zeilen ohne element_id` : ''}.`;
  return <div className={`ab-map__status${warn ? ' ab-map__status--warn' : ''}`} role="status">
    <p><strong>{headline}</strong></p>
    {m.counts.matched === 0 && m.counts.layers > 0 && <p>Zoom und Verschieben funktionieren; Betriebsmittel sind nicht auswählbar und es gibt keine Messwerte oder Ergebnisfarben.</p>}
    {source && <p>{source}{report && report.stored > 0 ? ` Gespeicherte Zuordnungen: ${report.stored.toLocaleString('de-DE')}.` : ''}</p>}
    {report && !report.verifiable && <p>Keine PowerFactory-Berechnung geöffnet: Zuordnungen lassen sich nicht gegen den Betriebsmittelkatalog prüfen und werden deshalb nicht angewendet{file?.unverified ? ` (${file.unverified.toLocaleString('de-DE')} Zeilen warten auf Prüfung)` : ''}.</p>}
    {m.counts.matched > 0 && !hasResults && <p>Keine Messwerte: {noResultsReason ?? 'Für diese Auswahl liegen keine QDS-Ergebnisse vor.'} Zugeordnete Betriebsmittel bleiben auswählbar.</p>}
    {warn && <details className="ab-map__status-issues"><summary>Zuordnungsprobleme anzeigen</summary>
      {file?.state === 'invalid' && <p>Die Datei wurde komplett ignoriert; es gelten die gespeicherten Zuordnungen.</p>}
      {issues.map((kind) => <div key={kind}><p>{ISSUE_TEXT[kind]}: {file!.issues[kind].length.toLocaleString('de-DE')}</p>
        <ul>{file!.issues[kind].map((item, i) => <li key={i}>{issueLine(kind, item)}</li>)}</ul></div>)}
      {duplicates.length > 0 && <div><p>In der SVG doppelt vergebene Figma-IDs (sichtbar, nie zugeordnet): {duplicates.length}</p><ul>{duplicates.map((id) => <li key={id}>{id}</li>)}</ul></div>}
      {report && report.overridden.length > 0 && <div><p>Gespeicherte Zuordnungen, die die Datei ersetzt: {report.overridden.length}</p>
        <ul>{report.overridden.map((o) => <li key={o.figma_id}>{o.figma_id}: {o.stored} → {o.file}</li>)}</ul></div>}
    </details>}
  </div>;
}

function MapFileSteps() {
  return <>
    <ol><li>Netzplan in Figma als SVG mit „Include id attribute“ exportieren.</li>
      <li>Die SVG-Datei in diesen Ordner kopieren, zum Beispiel <code>nord.svg</code>. Mehrere Karten können nebeneinander liegen.</li>
      <li>„Karten neu laden“ klicken und oben die Karte auswählen. Der Server muss nicht neu gestartet werden.</li></ol>
    <p>Die SVG allein genügt für die Anzeige. Optional macht <code>nord.mapping.csv</code> (Spalten <code>figma_id,element_id</code>, Komma oder Semikolon, UTF-8) neben <code>nord.svg</code> die zugeordneten Betriebsmittel auswählbar; die Datei wird bei „Karten neu laden“ ohne Neustart erkannt. Eine gültige Zeile der Datei hat Vorrang vor einer im Dashboard importierten Zuordnung.</p>
    <p>Für UUID-Karten trägt jede Objektgruppe ihre Figma-ID mit führendem Unterstrich. Bei älteren Karten stehen die PowerFactory-Namen unter „Elements“ oder „Generators“.</p>
  </>;
}

function MapFileRequirements() {
  return <p>Für Messwerte zusätzlich: Ergebnisdatenbank mit Stammdaten, Szenarien und Zeitreihen (bei Parquet-Speicherung auch der zugehörige <code>.values</code>-Ordner). Für Redispatch: Stunden-CSV mit Szenario-ID, Kraftwerk-ID, UTC-Intervall, MWh und €/MWh. Ältere Karten mit PowerFactory-Namen unter „Elements“ brauchen keine Zuordnungsdatei.</p>;
}
