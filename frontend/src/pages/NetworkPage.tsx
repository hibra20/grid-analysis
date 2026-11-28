import RedispatchComparison from '../components/network/RedispatchComparison';
import { isWorkspaceId, workspaceHref } from '../util/workspaces';
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Undo2, Redo2, ChevronLeft, ChevronRight, Map as MapIcon, Maximize2, Minimize2, RefreshCw, X } from 'lucide-react';
import { loadError } from '../util/loadError';
import { ValidationGate } from '../components/ValidationDetails';
import { useDataValidation } from '../hooks/useDataValidation';
import AnalysisPicker from '../components/AnalysisPicker';
import SearchableDropdown from '../components/SearchableDropdown';
import LimitsDialog from '../components/LimitsDialog';
import { useAnalysis } from '../hooks/useAnalysis';
import { GridFilterContext } from '../hooks/useGridFilter';
import { useGridFilter } from '../hooks/useGridFilter';
import { useScenarioSelection } from '../hooks/useScenarioSelection';
import { useTimeRange } from '../hooks/useTimeRange';
import EvaluationScopeBar from '../components/EvaluationScopeBar';
import WorkspaceRail from '../components/WorkspaceRail';
import { FULL_SCOPE } from '../util/grids';

/** The dashboard's grid/voltage-level filter switched off for the map page (its map filter replaces it). */
const NO_GLOBAL_FILTER = { grid: null, kv: null, setGrid: () => {}, setKv: () => {}, scope: FULL_SCOPE, setScope: () => {} };
import { networkApi, type NetworkHour, type NetworkTimeline, type NetworkMetric } from '../api/network';
import api from '../api/client';
import { readParam, writeParam } from '../util/shareLink';
import { applyGridThemeMode, storedThemeMode } from '../util/theme';
import { downloadText, toCsv } from '../util/csv';
import { costMagnitude } from '../util/mapHeat';
import { useInView } from '../hooks/useInView';
import NetworkMap from '../components/views/NetworkMap';
import RedispatchImportDialog from '../components/network/RedispatchImportDialog';
import MapFilterBar from '../components/network/MapFilterBar';
import MapScenarioComparison from '../components/network/MapScenarioComparison';
import FilterTh, { FilterStatus } from '../components/table/FilterTh';
import { FILTER_TEXTS, FilterLanguage } from '../components/table/filterLanguage';
import { useColumnFilters } from '../hooks/useColumnFilters';
import { useUndoHistory } from '../hooks/useUndoHistory';
import type { ColumnDef } from '../util/columnFilter';
import type { PlantHour } from '../api/network';
import { mapFilterMask, readMapFilter, writeMapFilter, type MapElement, type MapFilter } from '../util/mapFilter';
import '../network.css';
import CoffeeLoader from '../components/ui/CoffeeLoader';

const ScenarioTimeHeatmap = lazy(() => import('../components/network/ScenarioTimeHeatmap'));
const utcDate = new Intl.DateTimeFormat('de-DE', { timeZone: 'UTC', dateStyle: 'short', timeStyle: 'short' });
const euro = new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR' });
const decimals = [0, 1, 2, 3].map(maximumFractionDigits => new Intl.NumberFormat('de-DE', { maximumFractionDigits }));
const date = (t: number) => utcDate.format(t * 1000);
const money = (n: number | null | undefined) => n == null ? '—' : euro.format(n);
const number = (n: number | null | undefined, digits=1) => n == null ? '—' : decimals[digits].format(n);
const code = (i: number) => `S${String(i+1).padStart(2,'0')}`;
type AssetChoice = { id: string; name: string };
const assetId = (item: AssetChoice) => item.id;
const assetName = (item: AssetChoice) => item.name;
const compareAssets = (a: AssetChoice, b: AssetChoice) => a.name.localeCompare(b.name);
const NO_TIMES: number[] = [];
const empty = <CoffeeLoader label="Ergebnisse werden geladen …" />;

function SimulationClockSlider({ times, index, onPick }: {
  times: number[]; index: number; onPick: (t: number) => void;
}) {
  const pointer = useRef(false);
  const [preview, setPreview] = useState<number | null>(null);
  const position = preview ?? Math.max(0, index);
  const finish = (input: HTMLInputElement) => {
    if (!pointer.current) return;
    pointer.current = false;
    setPreview(null);
    const next = input.valueAsNumber;
    if (times[next] !== undefined && next !== index) onPick(times[next]);
  };
  return <div className="nw-clock-slider">
    <input aria-label="Simulationszeitpunkt" aria-valuetext={times[position] === undefined ? undefined : date(times[position])}
      type="range" min={0} max={Math.max(0, times.length - 1)} step={1} value={position} disabled={!times.length}
      onPointerDown={e => { pointer.current = true; e.currentTarget.setPointerCapture(e.pointerId); }}
      onChange={e => {
        const next = e.currentTarget.valueAsNumber;
        if (pointer.current) setPreview(next);
        else onPick(times[next]);
      }}
      onPointerUp={e => finish(e.currentTarget)} onLostPointerCapture={e => finish(e.currentTarget)}
      onBlur={e => finish(e.currentTarget)} onPointerCancel={() => { pointer.current = false; setPreview(null); }} />
    <div><span>{times.length ? date(times[0]) : '—'}</span>
      <span>{index >= 0 && <>{preview !== null && date(times[position]) + ' · '}{position + 1} / {times.length} verfügbare Zeitpunkte</>}</span>
      <span>{times.length ? date(times[times.length - 1]) : '—'}</span></div>
  </div>;
}

export default function NetworkPage() {
  const { analysis } = useAnalysis();
  // The map page has its own map filter (voltage levels, grids, Figma groups, names); the dashboard's grid and
  // voltage-level filter does not apply here, so nothing on this page is hidden by a filter set elsewhere.
  const headerScope = useGridFilter();
  const { grid, kv, scope } = headerScope;
  const range = useTimeRange();
  const selection = useScenarioSelection();
  // The global resolution (minutes, 0 = automatic) sets the heat map columns, as it does for the profile charts.
  const resolution = selection.resolution;
  const filterKey = JSON.stringify([analysis, grid, kv, scope.grids, scope.kvs, range.from, range.to, resolution]);
  const timeBounds = useMemo(() => ({
    ...(range.from === null ? {} : { start: range.from }), ...(range.to === null ? {} : { end: range.to }),
    ...(resolution ? { bucket_seconds: resolution * 60 } : {}),
  }), [range.from, range.to, resolution]);
  const { canDisplay } = useDataValidation();
  const [revision, setRevision] = useState(0);
  const [base, setBase] = useState<{ key: string | null; data: NetworkTimeline } | null>(null);
  const [error, setError] = useState('');
  const { scenario: scenarioId, setScenario: setScenarioId } = selection;
  const [chosenTime, setChosenTime] = useState<number | null>(()=>{
    const raw = readParam('t'); return raw !== null && Number.isFinite(Number(raw)) ? Number(raw) : null;
  });
  const [element, setElement] = useState<string | null>(()=>readParam('element'));
  const [mapElements, setMapElements] = useState<MapElement[]>([]);
  const [mapName, setMapName] = useState<string | null>(null);
  const [mapGroups, setMapGroups] = useState<string[][]>([]);
  const onMapLoaded = useCallback((elements: MapElement[], name: string, groups: string[][]) => {
    setMapElements(elements); setMapName(name); setMapGroups(groups);
  }, []);
  const [mapFilter, setMapFilter] = useState<MapFilter>(() => readMapFilter(readParam));
  const changeMapFilter = (next: MapFilter) => { setMapFilter(next); writeMapFilter(next, writeParam); };
  const filterMask = useMemo(() => {
    const mask = mapFilterMask(mapElements, mapFilter, mapGroups) ?? new Uint8Array(mapElements.length).fill(1);
    mapElements.forEach(([, , g, voltage], i) => { if ((grid !== null && g !== grid) || (kv !== null && voltage !== kv) || scope.grids.includes(g ?? '') || (voltage !== null && scope.kvs.includes(voltage))) mask[i] = 0; });
    return mask;
  }, [mapElements, mapFilter, mapGroups, grid, kv, scope]);
  const drawnGrids = useMemo(() => {
    const names = new Set<string>();
    mapElements.forEach((e, i) => { if (filterMask[i] === 1) names.add(e[2] || '(ohne Grid)'); });
    return [...names].sort((a, b) => a.localeCompare(b));
  }, [mapElements, filterMask]);
  const filterShown = useMemo(() => (filterMask ? filterMask.reduce((n, x) => n + x, 0) : mapElements.length), [filterMask, mapElements]);
  const [heatRef, heatVisible] = useInView<HTMLElement>({ rootMargin: '0px' });
  const [heatMetric, setHeatMetric] = useState<NetworkMetric>('loading');
  const [elementHeat, setElementHeat] = useState(false);
  const [mapMode, setMapMode] = useState<'results' | 'redispatch'>(()=>readParam('layer')==='cost'?'redispatch':'results');
  const [mapFocus, setMapFocus] = useState(()=>readParam('focus')==='map');
  const [inspectorVisible,setInspectorVisible]=useState(true);
  const [heat, setHeat] = useState<{ key: string; data: NetworkTimeline } | null>(null);
  const [hour, setHour] = useState<{ key: string; data: NetworkHour } | null>(null);
  const [hourError, setHourError] = useState('');
  const [heatError, setHeatError] = useState('');
  const [allowed, setAllowed] = useState(false);
  const [plantScope, setPlantScope] = useState<'scenario'|'all'>('scenario');
  const [plantQuery, setPlantQuery] = useState('');
  const [plantLimit, setPlantLimit] = useState(50);
  const [theme, setTheme] = useState(storedThemeMode);
  useEffect(()=>applyGridThemeMode(theme),[theme]);
  useEffect(()=>{
    const leave=()=>{setMapFocus(false);writeParam('focus',null);};
    const key=(event:KeyboardEvent)=>{if(event.key==='Escape')leave();};
    const fullscreen=()=>{if(!document.fullscreenElement)leave();};
    document.addEventListener('keydown',key);
    document.addEventListener('fullscreenchange',fullscreen);
    return ()=>{document.removeEventListener('keydown',key);document.removeEventListener('fullscreenchange',fullscreen);};
  },[]);
  useEffect(()=>{
    const controller = new AbortController();
    api.get<{database_switch:boolean}>('/capabilities',{signal:controller.signal}).then(r=>setAllowed(r.data.database_switch)).catch(()=>undefined);
    return ()=>controller.abort();
  },[]);
  useEffect(()=>{
    const controller = new AbortController(); setError('');
    networkApi.timeline({analysis,metric:'loading', grid, kv, scope, ...timeBounds},controller.signal).then(data=>setBase({key:filterKey,data}))
      .catch(failure=>{if(!controller.signal.aborted)setError(loadError(failure).message);});
    return ()=>controller.abort();
  },[analysis,revision,filterKey,grid,kv,scope,timeBounds]);
  // Undo/redo of the whole view: map filter, grid, voltage level, scenario, selected equipment and map layer.
  const view = useMemo(() => ({ filter: mapFilter, scenario: scenarioId, element, mode: mapMode }),
    [mapFilter, scenarioId, element, mapMode]);
  const restoreView = useCallback((v: typeof view) => {
    setMapFilter(v.filter); writeMapFilter(v.filter, writeParam);
    setScenarioId(v.scenario);
    setElement(v.element); writeParam('element', v.element);
    setMapMode(v.mode); writeParam('layer', v.mode === 'redispatch' ? 'cost' : 'loading');
  }, [setScenarioId]);
  const history = useUndoHistory(view, restoreView);
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== 'z') return;
      const target = event.target as HTMLElement | null;
      if (target && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))) return; // their own undo
      event.preventDefault();
      if (event.shiftKey) history.redo(); else history.undo();
    };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [history]);
  const data = base?.key === filterKey ? base.data : null;
  // Cases left out in the evaluation scope are left out everywhere on this page (list, heat map, inspector,
  // plants). Codes S01 … stay those of the full calculation, so a case keeps its code when others are excluded.
  const excludedCases = scope.cases;
  const keep = useCallback((id: string) => !excludedCases.includes(id), [excludedCases]);
  const scenarios = useMemo(() => (data?.scenarios ?? []).filter(s => keep(s.id)), [data, keep]);
  const codeOf = useMemo(() => {
    const index = new Map((data?.scenarios ?? []).map((s, i) => [s.id, code(i)]));
    return (id: string | undefined) => (id === undefined ? '' : index.get(id) ?? '—');
  }, [data]);
  const scenario = scenarios.find(s=>s.id===scenarioId) ?? scenarios[0];
  const times = data?.times ?? NO_TIMES;
  const timeIndex = useMemo(()=>{
    if (!times.length) return -1;
    if (chosenTime === null) {
      const cells = scenario?.cells.filter(c=>c!==null) ?? [];
      const worst = cells.reduce<(typeof cells)[number] | null>((best,c)=>!best || c.value>best.value ? c : best,null);
      return Math.max(0,times.indexOf(worst?.t ?? times[0]));
    }
    let lo=0,hi=times.length-1;
    while(lo<hi) { const mid=Math.floor((lo+hi)/2); if(times[mid]<chosenTime)lo=mid+1;else hi=mid; }
    return lo>0 && Math.abs(times[lo-1]-chosenTime)<Math.abs(times[lo]-chosenTime) ? lo-1 : lo;
  },[times,chosenTime,scenario]);
  const t = timeIndex>=0 ? times[timeIndex] : null;
  // The drawing needs neither results nor a Figma ↔ PowerFactory mapping; without them it is shown uncoloured, with a notice.
  // Results exist for this page: valid data with at least one case. The map itself needs none of it.
  const results = canDisplay && !!data && scenarios.length > 0;
  const showInspector = results && !mapFocus && inspectorVisible;
  const mapResults = results && t !== null && scenario?.has_qds ? scenario.id : null;
  const noResultsReason = !canDisplay ? 'Keine gültige Ergebnisdatenbank geöffnet (Validierungsbericht unten).'
    : error ? 'Die Netzdaten konnten nicht geladen werden.'
    : !data ? 'Netzdaten werden geladen …'
    : scenarios.length === 0 ? (data.scenarios.length ? 'Alle Fälle sind im Auswertungsfilter ausgeschlossen.' : 'Diese Berechnung enthält keine Szenarien.')
    : !scenario?.has_qds ? 'Der gewählte Fall hat keine QDS-Zeitreihe (n-1-Ergebnisse bleiben im Dashboard verfügbar).'
    : t === null ? 'Es liegen keine QDS-Zeitpunkte vor.' : undefined;
  const scopeSummary = [
    grid !== null ? `nur Grid ${grid}` : scope.grids.length ? `ohne ${scope.grids.length} Grid(s): ${scope.grids.join(', ')}` : 'alle Grids',
    kv !== null ? `nur ${kv} kV` : scope.kvs.length ? `ohne ${scope.kvs.join(', ')} kV` : null,
    scope.cases.length ? `${scope.cases.length} Fall/Fälle ausgeschlossen` : null,
  ].filter(Boolean).join(' · ');
  const pickTime = (value: number) => {setChosenTime(value);writeParam('t',value);};
  const pickScenario = (id: string) => setScenarioId(id);
  const pickElement = (id: string | null) => {setElement(id);writeParam('element',id);};
  const hourKey = `${filterKey}|${t}|${element}|${revision}`;
  useEffect(()=>{
    if(t===null) return;
    const controller = new AbortController(); setHourError('');
    networkApi.hour({analysis,t,element:element??undefined,grid,kv,scope},controller.signal).then(result=>setHour({key:hourKey,data:result}))
      .catch(failure=>{if(!controller.signal.aborted)setHourError(loadError(failure).message);});
    return ()=>controller.abort();
  },[analysis,t,element,grid,kv,scope,hourKey]);
  const loadedHour = hour?.key===hourKey ? hour.data : null;
  const current = useMemo(() => loadedHour && { ...loadedHour,
    scenarios: loadedHour.scenarios.filter(s => keep(s.id)), plants: loadedHour.plants.filter(p => keep(p.scenario_id)) }, [loadedHour, keep]);
  const heatElement = elementHeat && element ? element : undefined;
  const effectiveMetric = heatMetric==='active_power' && !heatElement ? 'loading' : heatMetric;
  const heatKey = `${filterKey}|${effectiveMetric}|${heatElement}|${revision}`;
  useEffect(()=>{
    if(effectiveMetric==='loading' && !heatElement) return;
    const controller = new AbortController();setHeatError('');
    networkApi.timeline({analysis,element:heatElement,metric:effectiveMetric,grid,kv,scope,...timeBounds},controller.signal).then(result=>setHeat({key:heatKey,data:result}))
      .catch(failure=>{if(!controller.signal.aborted)setHeatError(loadError(failure).message);});
    return ()=>controller.abort();
  },[analysis,effectiveMetric,heatElement,heatKey,grid,kv,scope,timeBounds]);
  const rawHeat = effectiveMetric==='loading'&&!heatElement ? data : heat?.key===heatKey ? heat.data : null;
  const heatData = useMemo(() => rawHeat && { ...rawHeat, scenarios: rawHeat.scenarios.filter(s => keep(s.id)) }, [rawHeat, keep]);
  const selectedHour = current?.scenarios.find(s=>s.id===scenario?.id);
  const plants = useMemo(()=>{
    const q=plantQuery.trim().toLowerCase();
    return (current?.plants ?? []).filter(p=>(plantScope==='all'||p.scenario_id===scenario?.id)&&(!q||`${p.name} ${p.scenario_name}`.toLowerCase().includes(q)));
  },[current,plantScope,scenario?.id,plantQuery]);
  const plantColumns = useMemo<ColumnDef<PlantHour>[]>(() => [
    { key: 'scenario', label: 'Szenario', type: 'text', value: (p) => codeOf(p.scenario_id) },
    { key: 'name', label: 'Kraftwerk', type: 'text', value: (p) => p.name },
    { key: 'grid', label: 'Netz', type: 'text', value: (p) => p.grid },
    { key: 'power', label: 'Erzeugung MW', type: 'number', value: (p) => p.active_power_mw },
    { key: 'energy', label: 'Redispatch MWh', type: 'number', value: (p) => p.energy_mwh },
    { key: 'price', label: '€/MWh', type: 'number', value: (p) => p.price_eur_per_mwh },
    { key: 'cost', label: 'Kosten / Stunde', type: 'number', value: (p) => p.cost_eur },
  ], [codeOf]);
  const plantTable = useColumnFilters(plants, plantColumns);
  const costLabels = useMemo(()=>(current?.plants ?? []).filter(p=>p.scenario_id===scenario?.id).map(p=>({element_id:p.element_id,cost_eur:p.cost_eur})),[current,scenario?.id]);
  const costScale=useMemo(()=>costMagnitude((current?.plants??[]).map(p=>p.cost_eur)),[current]);
  const mapChoices = useMemo(() => {
    const choices = mapElements.map(([id, name]) => ({ id, name })).sort(compareAssets);
    return { choices, names: new Map(choices.map(item => [item.id, item.name])) };
  }, [mapElements]);
  const selectedName = current?.element?.name ?? (element ? mapChoices.names.get(element) : undefined);
  const elementChoices = useMemo(() => {
    const extra = new Map<string, AssetChoice>();
    for (const plant of current?.plants ?? []) {
      if (mapChoices.names.get(plant.element_id) !== plant.name) {
        extra.set(plant.element_id, { id: plant.element_id, name: plant.name });
      }
    }
    if (!extra.size) return mapChoices.choices;
    return [...mapChoices.choices.filter(item => !extra.has(item.id)), ...extra.values()].sort(compareAssets);
  }, [mapChoices, current]);
  // The dashboard passes the section it was showing (view); the back link returns there, not to a fixed section.
  const backQuery = new URLSearchParams(window.location.search); backQuery.delete('t'); backQuery.delete('element');
  const backView = backQuery.get('view');
  const backHref = workspaceHref(isWorkspaceId(backView) ? backView : 'network', `?${backQuery}`);
  const railQuery = new URLSearchParams(backQuery); railQuery.delete('view');
  const currentUnit = current?.scenarios.find(s=>s.metric)?.metric==='voltage' ? 'p.u.' : current?.scenarios.find(s=>s.metric)?.metric==='active_power' ? 'MW' : '%';
  const generatorSelected = ['ElmSym','ElmGenstat','ElmPvsys'].includes(current?.element?.class_name ?? '');
  const moveHour = (direction:number)=>{
    if(t===null)return;
    const target=t+direction*3600;
    let lo = 0, hi = times.length;
    while (lo < hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (direction > 0 ? times[mid] < target : times[mid] <= target) lo = mid + 1;
      else hi = mid;
    }
    const next = times[direction > 0 ? lo : lo - 1];
    if(next!==undefined)pickTime(next);
  };
  return <GridFilterContext.Provider value={NO_GLOBAL_FILTER}><FilterLanguage.Provider value={FILTER_TEXTS.de}><div className="grid-theme-scope nw-shell">
    <WorkspaceRail page="network" value={null} search={`?${railQuery}`} />
    <div className={`grid-theme-scope across-scope nw-page${mapFocus?' nw-page--map-only':''}`}>
    <header className="nw-header">
      <div className="nw-brand"><a href={backHref} className="nw-back" aria-label="Zurück zum Dashboard"><ArrowLeft size={18}/></a><MapIcon size={23}/><div><h1>Netzkarte</h1><p>Szenarien, Netzbelastung und Redispatch</p></div></div>
      <div className="nw-actions">
        <button className="nw-icon" aria-label="Rückgängig (Strg/Cmd+Z)" title="Rückgängig (Strg/Cmd+Z): Kartenfilter, Szenario, Auswahl, Kartenmodus" disabled={!history.canUndo} onClick={history.undo}><Undo2 size={16}/></button>
        <button className="nw-icon" aria-label="Wiederholen (Strg/Cmd+Umschalt+Z)" title="Wiederholen (Strg/Cmd+Umschalt+Z)" disabled={!history.canRedo} onClick={history.redo}><Redo2 size={16}/></button>
        {!mapFocus&&<a href="#network-heatmap" className="nw-button">Zeitvergleich</a>}
        {!mapFocus&&<button className="nw-button" aria-pressed={inspectorVisible} onClick={()=>setInspectorVisible(v=>!v)}>{inspectorVisible?'Details ausblenden':'Details anzeigen'}</button>}<LimitsDialog/>
        <button className="nw-button" onClick={()=>setTheme(v=>v==='dark'?'light':'dark')}>{theme==='dark'?'Hell':'Dunkel'}</button>
        <button className="nw-icon" aria-label="Ergebnisse neu laden" onClick={()=>setRevision(n=>n+1)}><RefreshCw size={16}/></button>
        <button className="nw-icon" aria-label={mapFocus?'Vollmodus verlassen':'Karten-Vollmodus'} aria-pressed={mapFocus} onClick={()=>{
          const next=!mapFocus;setMapFocus(next);writeParam('focus',next?'map':null);
          if(!next&&document.fullscreenElement)void document.exitFullscreen?.().catch(()=>undefined);
          else if(next)void document.documentElement.requestFullscreen?.().catch(()=>undefined);
        }}>{mapFocus?<Minimize2 size={16}/>:<Maximize2 size={16}/>}</button>
      </div>
    </header>
    <div className="nw-context"><AnalysisPicker refreshKey={revision} label="Berechnung" placeholder="- Neueste Berechnung -"/>
      <label className="nw-select">Szenario<select value={scenario?.id??''} onChange={e=>pickScenario(e.target.value)} disabled={!scenarios.length}>{scenarios.map(s=><option key={s.id} value={s.id}>{codeOf(s.id)} · {s.name}</option>)}</select></label>
      <div className="nw-segment" role="group" aria-label="Kartenfärbung"><button aria-pressed={mapMode==='results'} onClick={()=>{setMapMode('results');writeParam('layer','loading');}}>Auslastung</button><button aria-pressed={mapMode==='redispatch'} onClick={()=>{setMapMode('redispatch');writeParam('layer','cost');}}>Kosten</button></div>
      {/* The scope bar edits the dashboard-wide filter; the rest of the page keeps NO_GLOBAL_FILTER because the
          page passes grid/kv/scope to its requests itself and masks the drawing with filterMask. */}
      <GridFilterContext.Provider value={headerScope}><EvaluationScopeBar refreshKey={revision} scenarioSelect={false} /></GridFilterContext.Provider>
    </div>
    <main className="nw-main">
      <p className="nw-map-context">Aktive SVG-Karte: <strong>{mapName ?? 'wird geladen …'}</strong> · Grids in der Zeichnung: <strong>{drawnGrids.join(', ') || 'noch nicht zugeordnet'}</strong> · Auswertungsfilter: {scopeSummary}. <a href="#map-files-panel" onClick={() => { const panel = document.getElementById('map-files-panel'); if (panel instanceof HTMLDetailsElement) panel.open = true; }}>Figma-Karte laden / Zuordnung</a></p>
      {/* The map needs only its SVG: no database, mapping or QDS results. Results colour it when they exist. */}
      {current?.delivery?.source.startsWith('DEMO_')&&<p className="nw-demo-notice">Synthetische Demo: stündliche Redispatch-Planung mit ausgeglichener Hoch- und Abregelung. Der Lastfluss zeigt den Zustand vor Redispatch; keine realen Betriebs- oder Abrechnungsdaten.</p>}
    <div className={`nw-stage${showInspector?'':' nw-stage--no-inspector'}`}>
        <section className="nw-map-panel" aria-label="Große interaktive Netzkarte">
          <div className="nw-panel-heading">{results?<div><span className="nw-eyebrow">{codeOf(scenario?.id)} · {scenario?.name}</span><h2>{t===null?'Keine QDS-Zeitpunkte':`${date(t)} UTC`}</h2></div>
            :<div><span className="nw-eyebrow">Figma-Netzkarte</span><h2>Ohne Ergebnisse</h2></div>}
            <span className="nw-state">{mapMode==='redispatch'?'Kosten je Kraftwerk und Stunde':'Leitungen: Auslastung · Sammelschienen: Spannung'}</span></div>
          <MapFilterBar elements={mapElements} groups={mapGroups} filter={mapFilter} onChange={changeMapFilter} shown={filterShown} />
          <Suspense fallback={empty}><NetworkMap canImportMapping={allowed} scenarioId={mapResults} t={mapResults === null ? null : t} noResultsReason={noResultsReason} onPickAsset={pickElement}
            selectedElementId={element} onElementsLoaded={onMapLoaded} mode={mapMode} costs={costLabels} costScale={costScale} dataRevision={`${revision}|${data?.delivery?.id??''}`}
            filterMask={filterMask} filterMode={mapFilter.mode}/></Suspense>
          {results && data?.delivery && scenario && <RedispatchComparison revision={revision} scenarioId={scenario.id} filter={headerScope} />}
        </section>
        {showInspector&&<aside className="nw-inspector" aria-label="Betriebsmittel über alle Szenarien">
          <div className="nw-inspector-title"><span className="nw-eyebrow">Betriebsmittel</span>{element&&<button className="nw-icon" aria-label="Auswahl aufheben" onClick={()=>pickElement(null)}><X size={14}/></button>}</div>
          <SearchableDropdown className="nw-asset-select" label="Betriebsmittel auswählen"
            placeholder="Auf der Karte auswählen" items={elementChoices} idOf={assetId} labelOf={assetName}
            value={element} onChange={pickElement} emptyHint="Keine passenden Betriebsmittel" allowReset={false} />
          <h2>{selectedName??'Netzüberblick'}</h2>
          <p className="nw-muted">{current?.element ? `${current.element.grid} · ${number(current.element.nominal_kv)} kV` : 'Ein Klick zeigt die zeitgleichen Werte in allen Szenarien.'}</p>
          <div className="nw-inspector-stats"><div><span>{selectedName?'Szenariowert':'Max. Auslastung · Gesamtnetz'}</span><strong>{number(selectedName?selectedHour?.value:selectedHour?.loading_max,3)} <small>{selectedName?currentUnit:'%'}</small></strong></div><div><span>{selectedName?'Referenz REF':'Grenzverletzungen · Gesamtnetz'}</span><strong>{number(selectedName?selectedHour?.ref:selectedHour?.loading_over,3)} <small>{selectedName?currentUnit:''}</small></strong></div></div>
          <div className="nw-table-title"><h3>Alle Szenarien</h3><span>{t===null?'':`${date(t)} UTC`}</span></div>
          {hourError?<p className="nw-error" role="alert">{hourError}</p>:!current?empty:<div className="nw-scenario-list">{current.scenarios.map(s=>{
            const cost = generatorSelected ? current.plants.find(p=>p.scenario_id===s.id&&p.element_id===element)?.cost_eur : s.redispatch?.cost_eur;
            const value = selectedName?s.value:s.loading_max;
            return <button className="nw-scenario-row" key={s.id} aria-pressed={s.id===scenario?.id} onClick={()=>pickScenario(s.id)} title={s.name}>
              <span className="nw-scenario-code">{codeOf(s.id)}</span><span className="nw-scenario-name">{s.name}<small>{s.outaged?'Abgeschaltet':!s.has_time?'Kein QDS-Wert zu diesem Zeitpunkt':`${number(value,selectedName?3:1)} ${selectedName?currentUnit:'%'}${!selectedName?' max.':''}`}</small></span>
              <span className="nw-scenario-cost">{money(cost)}<small>{generatorSelected?'Kraftwerk':'bekannte Kosten'}</small></span>
            </button>;
          })}</div>}
          <p className="nw-muted">— bedeutet nicht verfügbar. Bekannte Kosten sind Teilsummen; fehlende Kraftwerke werden nicht als 0 € gezählt.</p>
        </aside>}
      </div>
      <ValidationGate refreshKey={revision}>
      {error && <p className="nw-error" role="alert">{error}</p>}
      {!data&&!error&&empty}
      {data&&scenarios.length===0&&<div className="nw-empty">{noResultsReason}</div>}
      {results&&<>
        {!mapFocus&&<><MapScenarioComparison map={mapName} elements={mapElements} mask={filterMask} filter={mapFilter} scenarios={scenarios} codeOf={codeOf}
          t={t} selectedScenario={scenario?.id??null} onPickScenario={pickScenario} onPickElement={pickElement} revision={String(revision)} />
        <section ref={heatRef} id="network-heatmap" className="nw-section" aria-label="Szenarien-Zeit-Heatmap">
          <div className="nw-section-heading"><div><span className="nw-eyebrow">Szenario × Zeit</span><h2>Wo wird es kritisch?</h2><p>{elementHeat&&selectedName?selectedName:'Gesamtnetz, unabhängig vom Kartenfilter'} · {effectiveMetric==='voltage'?'Minimum':effectiveMetric==='redispatch'?'Betragsgrößte bekannte Stundenkosten':'Maximum'} je {resolution ? `${resolution % 60 === 0 ? `${resolution / 60}-h` : `${resolution}-min`}-Fenster (UTC, globale Auflösung)` : 'Zeitfenster'}. Klick öffnet Szenario und tatsächlichen Zeitpunkt.</p></div>
            <div className="nw-actions"><label className="nw-checkbox"><input type="checkbox" checked={elementHeat} disabled={!element} onChange={e=>{
              setElementHeat(e.target.checked);
              if(heatMetric!=='redispatch')setHeatMetric(e.target.checked&&generatorSelected?'active_power':e.target.checked&&current?.element?.class_name==='ElmTerm'?'voltage':'loading');
            }}/>Gewähltes Element</label>
              <select aria-label="Heatmap-Messgröße" value={effectiveMetric} onChange={e=>setHeatMetric(e.target.value as NetworkMetric)}><option value="loading">Auslastung %</option><option value="voltage">Spannung p.u.</option>{generatorSelected&&elementHeat&&<option value="active_power">Erzeugung MW</option>}<option value="redispatch">Redispatch € / Stunde</option></select></div></div>
          {heatError&&<p role="alert" className="nw-error">{heatError}</p>}
          {heatData ? heatData.scenarios.some(s=>s.cells.some(c=>c!==null)) ? <Suspense fallback={empty}>{heatVisible && <ScenarioTimeHeatmap data={heatData} scenario={scenario?.id??null} t={t} onPick={(id,time)=>{pickScenario(id);pickTime(time);}}/>}</Suspense>
            : <div className="nw-empty">{effectiveMetric==='redispatch'?'Noch keine Redispatch-Kosten für diese Auswahl importiert.':'Für diese Messgröße liegen keine Werte vor.'}</div>:!heatError&&empty}
          <div className="nw-scenario-key">{scenarios.map(s=><button key={s.id} aria-pressed={s.id===scenario?.id} onClick={()=>pickScenario(s.id)}><b>{codeOf(s.id)}</b>{s.name}</button>)}</div>
        </section>
        <section className="nw-section" aria-label="Redispatch-Kosten je Kraftwerk">
          <div className="nw-section-heading"><div><span className="nw-eyebrow">Kraftwerke · {current?`${date(current.hour_start)}–${date(current.hour_start+3600)} UTC`:'Stundenwerte'}</span><h2>Redispatch-Mengen und Kosten</h2><p>{current?.delivery?`${current.delivery.source} · ${current.delivery.quantity_kind==='delivered'?'gelieferte':current.delivery.quantity_kind==='planned'?'geplante':'angeforderte'} Mengen · ${current.delivery.rows.toLocaleString('de-DE')} Datensätze`:'Keine Redispatch-Lieferung angebunden. Netzberechnungswerte sind bereits verfügbar.'}</p></div>
            <div className="nw-actions">{allowed&&<RedispatchImportDialog data={current} onImported={()=>setRevision(n=>n+1)}/>}<button className="nw-button" disabled={!plantTable.rows.length} onClick={()=>downloadText('kraftwerke-stunde.csv',toCsv(['scenario_id','Szenario','element_id','Kraftwerk','UTC Stunde','P MW','Redispatch MWh','Preis EUR/MWh','Kosten EUR'],plantTable.rows.map(p=>[p.scenario_id,p.scenario_name,p.element_id,p.name,current?date(current.hour_start):'',p.active_power_mw,p.energy_mwh,p.price_eur_per_mwh,p.cost_eur])))}>CSV exportieren</button></div></div>
          <div className="nw-table-controls"><div className="nw-segment" role="group" aria-label="Kraftwerk-Szenariofilter"><button aria-pressed={plantScope==='scenario'} onClick={()=>{setPlantScope('scenario');setPlantLimit(50);}}>Aktuelles Szenario</button><button aria-pressed={plantScope==='all'} onClick={()=>{setPlantScope('all');setPlantLimit(50);}}>Alle Szenarien</button></div><input type="search" aria-label="Kraftwerke durchsuchen" placeholder="Kraftwerk oder Szenario suchen …" value={plantQuery} onChange={e=>{setPlantQuery(e.target.value);setPlantLimit(50);}}/></div>
          <div className="nw-table-scroll"><table className="nw-table"><thead><tr>{plantColumns.map(c=><FilterTh key={c.key} table={plantTable} column={c.key}/>)}</tr></thead><tbody>{plantTable.rows.slice(0,plantLimit).map(p=><tr key={`${p.scenario_id}|${p.element_id}`} className={element===p.element_id?'is-selected':undefined}><td>{codeOf(p.scenario_id)}</td><td><button onClick={()=>pickElement(p.element_id)}>{p.name}<ArrowRight size={12}/></button></td><td>{p.grid}</td><td>{number(p.active_power_mw,2)}</td><td>{number(p.energy_mwh,3)}</td><td>{number(p.price_eur_per_mwh,2)}</td><td>{money(p.cost_eur)}</td></tr>)}</tbody></table>{!plants.length&&<p className="nw-empty">Keine Kraftwerke für diese Auswahl aufgezeichnet.</p>}</div>
          <FilterStatus table={plantTable} noun="Kraftwerken" />
          {plantTable.rows.length>plantLimit&&<button className="nw-button" onClick={()=>setPlantLimit(n=>n+100)}>Weitere Kraftwerke ({plantLimit} / {plantTable.rows.length})</button>}
          <p className="nw-muted">Kosten = gelieferte MWh × gelieferter €/MWh-Preis, vorzeichengetreu. Die Mengenart steht an der Lieferung. Keine Ableitung aus REF-/Szenario-Leistungsdifferenzen.</p>
        </section></>}
      </>}
      </ValidationGate>
    </main>
    {canDisplay && <footer className="nw-clock" aria-label="Zeitnavigation">
      <div className="nw-clock-buttons"><button className="nw-icon" disabled={timeIndex<=0} aria-label="Eine Stunde zurück" onClick={()=>moveHour(-1)}><ChevronLeft size={20}/></button><div><span className="nw-eyebrow">Simulationszeit · UTC</span><strong>{t===null?'Keine Zeitpunkte':date(t)}</strong></div><button className="nw-icon" disabled={timeIndex<0||timeIndex>=times.length-1} aria-label="Eine Stunde weiter" onClick={()=>moveHour(1)}><ChevronRight size={20}/></button></div>
      <SimulationClockSlider key={analysis + '|' + revision} times={times} index={timeIndex} onPick={pickTime} />
      <label className="nw-time-input">Zu Datum / Uhrzeit<input type="datetime-local" aria-label="Zu UTC-Zeitpunkt springen" value={t===null?'':new Date(t*1000).toISOString().slice(0,16)} onChange={e=>{const target=Date.parse(e.target.value+'Z');if(Number.isFinite(target))pickTime(target/1000);}}/></label>
    </footer>}
  </div></div></FilterLanguage.Provider></GridFilterContext.Provider>;
}
