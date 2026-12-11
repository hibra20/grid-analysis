import { useEffect, useMemo, useState } from 'react';
import api from '../../api/client';
import { useAnalysis } from '../../hooks/useAnalysis';
import { useGridFilter } from '../../hooks/useGridFilter';
import { scenarioCode } from '../../util/across/acrossScenarios';
import { equipmentChoices, isPlantChart, isVoltageKind } from '../../util/across/acrossSelection';
import EquipmentName from './EquipmentName';
import type { DynamicChartConfig } from '../../util/dynamicCharts';
import CoffeeLoader from '../ui/CoffeeLoader';

const TOP_OPTIONS = [5, 8, 12, 20, 30] as const;
type Equipment = NonNullable<DynamicChartConfig['equipment']>;
export type ScenarioConfigPatch = Pick<DynamicChartConfig, 'topN' | 'equipment' | 'elementMode' | 'elementIds' | 'scenarioIds' | 'grid' | 'kv' | 'metric'>;

/**
 * Options of the scenario evaluation charts: automatic top N or exactly the chosen equipment
 * (branches, or busbars for the voltage charts), and optionally only some scenarios.
 */
export default function ScenarioOptions({ kind, config, onChange, compact = false }: {
  kind: string;
  config: ScenarioConfigPatch & Pick<DynamicChartConfig, 'analysisId'>;
  onChange: (patch: Partial<ScenarioConfigPatch>) => void;
  compact?: boolean;
}) {
  const bus = isVoltageKind(kind)||config.metric==='voltage';
  const { analysis: globalAnalysis } = useAnalysis();
  const analysis = config.analysisId === undefined ? globalAnalysis : config.analysisId;
  const header=useGridFilter();
  type Catalog={items:{id:string;name:string;class_name:string;type:string;grid:string;nominal_kv:number|null}[];total:number;scenarios:{id:string;name:string}[]};
  const [catalog,setCatalog]=useState<{key:string;data:Catalog}|null>(null);
  const [page,setPage]=useState<{key:string;offset:number}|null>(null);
  const [failure,setFailure]=useState<{key:string;text:string}|null>(null);
  const [query, setQuery] = useState('');
  const mode = kind === 'acrossDelta' ? 'selected' : config.elementMode ?? 'auto';
  const modes: { id: 'auto' | 'selected'; text: string }[] = [
    ...(kind === 'acrossDelta' ? [] : [{ id: 'auto' as const, text: `Automatic (top ${config.topN ?? 12})` }]),
    { id: 'selected', text: `Selected${mode === 'selected' ? ` (${config.elementIds?.length ?? 0})` : ''}` },
  ];
  const topN = config.topN ?? 12;
  const plants = isPlantChart(kind, config.metric);
  const equipmentOptions = equipmentChoices(kind, config.metric);
  const requested = config.equipment ?? 'all';
  const equipment: Equipment = plants ? 'generator' : equipmentOptions.some((o) => o.id === requested) ? requested : 'all';
  const chosen = useMemo(() => new Set(config.elementIds ?? []), [config.elementIds]);
  const chosenScenarios = useMemo(() => new Set(config.scenarioIds ?? []), [config.scenarioIds]);

  const grid=config.grid===undefined?header.grid:config.grid;
  const kv=config.kv===undefined?header.kv:config.kv;
  const equipmentType=bus?'bus':equipment==='all'?'all':equipment;
  const scopeKey=JSON.stringify({analysis,query,grid,kv,globalGrid:header.grid,globalKv:header.kv,equipmentType,scope:header.scope});
  const offset=page?.key===scopeKey?page.offset:0;
  const data=catalog?.key===scopeKey?catalog.data:null;
  useEffect(()=>{
    const controller=new AbortController();
    const timer=window.setTimeout(()=>{
      api.get<Catalog>('/custom-charts/catalog',{params:{analysis,q:query,grid,kv,global_grid:header.grid,global_kv:header.kv,
        excluded_grids:JSON.stringify(header.scope.grids),excluded_kvs:JSON.stringify(header.scope.kvs),equipment:equipmentType,offset},signal:controller.signal})
        .then(({data:next})=>{if(!controller.signal.aborted){setFailure(null);setCatalog(previous=>({key:scopeKey,data:offset&&previous?.key===scopeKey?{...next,items:[...previous.data.items,...next.items]}:next}));}})
        .catch(()=>{if(!controller.signal.aborted)setFailure({key:scopeKey,text:'Betriebsmittelkatalog konnte nicht geladen werden.'});});
    },150);
    return()=>{window.clearTimeout(timer);controller.abort();};
  },[analysis,query,grid,kv,header.grid,header.kv,header.scope,equipmentType,offset,scopeKey]);
  const items=data?.items??[];
  const scenarios=data?.scenarios.filter(s=>config.analysisId!==undefined||!header.scope.cases.includes(s.id))??[];

  const toggle = (id: string) => {
    const next = new Set(chosen);
    if (next.has(id)) next.delete(id); else next.add(id);
    onChange({ elementIds: [...next] });
  };
  const toggleScenario = (id: string) => {
    const next = new Set(chosenScenarios);
    if (next.has(id)) next.delete(id); else next.add(id);
    onChange({ scenarioIds: [...next] });
  };
  const label = compact ? 'text-[10px] text-[var(--grid-muted)]' : 'mb-1 block text-xs text-[var(--grid-muted)]';
  const select = compact ? 'grid-form-input grid-form-input--compact h-6 min-w-24' : 'grid-form-input w-52';

  return (
    <div className={compact ? 'space-y-2' : 'space-y-4'}>
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <span className={label}>{bus ? 'Busbars' : 'Equipment'}</span>
          <div className="inline-flex overflow-hidden rounded border border-[var(--grid-border)] text-xs" role="group" aria-label="Selection mode">
            {modes.map(({ id, text }) => (
              <button key={id} type="button" aria-pressed={mode === id} onClick={() => onChange({ elementMode: id })}
                className={`px-2.5 py-1 transition-colors ${mode === id ? 'bg-[var(--grid-primary)] text-white' : 'bg-[var(--grid-control)] text-[var(--grid-text-soft)] hover:bg-[var(--grid-control-hover)]'}`}>
                {text}
              </button>
            ))}
          </div>
        </div>
        {mode === 'auto' && (
          <label>
            <span className={label}>Count</span>
            <select className={select} value={topN} onChange={(e) => onChange({ topN: Number(e.target.value) })}>
              {TOP_OPTIONS.map((n) => <option key={n} value={n}>Top {n}</option>)}
            </select>
          </label>
        )}
        {!bus && (
          <label>
            <span className={label}>Type</span>
            <select className={select} value={equipment} disabled={plants} onChange={(e) => onChange({ equipment: e.target.value as Equipment })}>
              {equipmentOptions.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
            </select>
          </label>
        )}
      </div>

      {mode === 'selected' && (
        <div>
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <input type="search" className="grid-form-input grid-form-input--compact h-6 w-44" placeholder="Search" aria-label="Search equipment" value={query} onChange={(e) => {setQuery(e.target.value);}} />
            <button type="button" className="text-xs text-[var(--grid-info)] hover:text-[var(--grid-primary)]" onClick={() => onChange({ elementIds: [...new Set([...chosen, ...items.map((i) => i.id)])] })}>All shown</button>
            <button type="button" className="text-xs text-[var(--grid-info)] hover:text-[var(--grid-primary)]" onClick={() => onChange({ elementIds: [] })}>None</button>
            <span className="text-xs text-[var(--grid-muted)]">{chosen.size} selected</span>
          </div>
          <div className="max-h-44 space-y-0.5 overflow-y-auto rounded border border-[var(--grid-border)] bg-[var(--grid-subpanel)] p-1.5" role="group" aria-label="Selection">
            {failure?.key===scopeKey&&<p role="alert">{failure.text}</p>}
            {!data && failure?.key!==scopeKey && <CoffeeLoader size="sm" label="Loading …" />}
            {data && items.length === 0 && <div className="px-2 py-1 text-xs text-[var(--grid-muted)]">No matches.</div>}
            {items.map((item) => (
              <label key={item.id} className="flex cursor-pointer items-center gap-2 rounded px-2 py-0.5 text-xs text-[var(--grid-text-soft)] hover:bg-[var(--grid-control-hover)]">
                <input type="checkbox" className="accent-[var(--grid-primary)]" checked={chosen.has(item.id)} onChange={() => toggle(item.id)} />
                <span className="truncate">{bus ? item.name : <EquipmentName type={item.type} name={item.name} />}{!['line','transformer','bus'].includes(item.type)&&<span className="text-[var(--grid-muted)]"> · {item.class_name}</span>}</span>
              </label>
            ))}
          </div>
          {chosen.size === 0 && <p className="mt-1 text-xs text-[var(--grid-warning)]">Please choose at least one element.</p>}
        </div>
      )}

      {data&&data.items.length<data.total&&<button type="button" className="ab-chip" onClick={()=>setPage({key:scopeKey,offset:data.items.length})}>Weitere Betriebsmittel laden ({data.items.length} / {data.total})</button>}
      {scenarios.length > 1 && (
        <div>
          <span className={label}>Scenarios {chosenScenarios.size === 0 ? '(all)' : `(${chosenScenarios.size})`}</span>
          <div className="flex flex-wrap gap-1" role="group" aria-label="Scenarios">
            <button type="button" className="ab-chip" aria-pressed={chosenScenarios.size === 0} onClick={() => onChange({ scenarioIds: [] })}>All</button>
            {scenarios.map((scenario, index) => (
              <button key={scenario.id} type="button" className="ab-chip" aria-pressed={chosenScenarios.has(scenario.id)} title={scenario.name} onClick={() => toggleScenario(scenario.id)}>
                {scenarioCode(index)}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
