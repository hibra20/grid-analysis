import { useEffect, useMemo, useState } from 'react';
import type { DashboardChartConfig, DashboardSeries } from '../../util/dynamicCharts';
import { analyzeChart, type ChartAnalysis, type ChartRow } from '../../api/chartAnalysis';
import { useAnalysis } from '../../hooks/useAnalysis';
import { useGridFilter } from '../../hooks/useGridFilter';
import { useScenarioSelection } from '../../hooks/useScenarioSelection';
import { useTimeRange, setTimeRange } from '../../hooks/useTimeRange';
import { inGrid, atVoltage, inScope } from '../../util/grids';
import { isPlantChart } from '../../util/across/acrossSelection';
import { interpretChart } from '../../util/chartInterpretation';
import { SectionCard } from '../across/shared';
import ScenarioOptions from '../across/ScenarioOptions';
import PlotFilters from './PlotFilters';
import AnalysisControls from './AnalysisControls';
import { ANALYSIS_KIND } from './analysisKinds';
import AnalysisPlot from './AnalysisPlot';
import ChartInfoDialog from './ChartInfoDialog';
import { getTemplate } from './chartTemplates';
import { mapLink } from '../../util/pageView';
import { ASSESSMENT } from '../../config/assessment';
import { LOADING_LIMITS } from '../../config/loadingBands';
import CoffeeLoader from '../ui/CoffeeLoader';
import { formatUtc, parseUtc } from '../../util/timeRange';

export default function AnalysisChartCard({ instance, availableSeries, onRemove, onUpdateConfig }: {
  instance: DashboardChartConfig; availableSeries: DashboardSeries[];
  onRemove:(id:string)=>void; onUpdateConfig:(id:string,c:DashboardChartConfig['config'])=>void;
}) {
  const template=getTemplate(instance.templateId)!;
  const config=instance.config;
  const {analysis:globalAnalysis}=useAnalysis();
  const analysis=config.analysisId===undefined?globalAnalysis:config.analysisId;
  const pinned=config.analysisId!==undefined;
  const header=useGridFilter();
  const globalScenario=useScenarioSelection();
  const globalRange=useTimeRange();
  const range=config.timeRange??globalRange;
  const [selected,setSelected]=useState<ChartRow|null>(null);
  const [result,setResult]=useState<{key:string;data:ChartAnalysis}|null>(null);
  const [error,setError]=useState('');
  const update=(c:typeof config)=>onUpdateConfig(instance.id,c);
  const defaultModes:Record<string,string>={boxplot:'violinBox',acrossLoading:'maximum',acrossVoltage:'range',pareto:'intensity',contingencyHeatmap:'maximum'};
  const mode=config.analysisMode??defaultModes[template.kind]??'default';
  const cost=template.kind==='durationCurve'&&mode==='cost';
  const grid=config.grid===undefined?header.grid:config.grid;
  const kv=config.kv===undefined?header.kv:config.kv;
  const sources=useMemo(()=>config.sourceKeys.map(key=>availableSeries.find(s=>s.key===key)).filter((s):s is DashboardSeries=>!!s)
    .filter(s=>inGrid(s,grid)&&atVoltage({nominal_kv:s.nominalKv},kv)&&inScope({grid:s.grid,nominal_kv:s.nominalKv},header.scope)
      &&(!config.componentId||s.componentId===config.componentId)),[config.sourceKeys,config.componentId,availableSeries,grid,kv,header.scope]);
  const selection=useMemo(()=>{
    const globalIds=pinned?null:globalScenario.comparisons??(globalScenario.scenario?[globalScenario.scenario]:null);
    const localIds=config.scenarioIds?.length?config.scenarioIds:null;
    const ids=localIds&&globalIds?localIds.filter(id=>globalIds.includes(id)):localIds??globalIds??[];
    return {ids,empty:!!localIds&&!!globalIds&&!ids.length};
  },[config.scenarioIds,globalScenario.comparisons,globalScenario.scenario,pinned]);
  const scenarioIds=selection.ids;
  const emptyIntersection=selection.empty;
  const missing=!template.scenarioLevel&&!cost&&(template.kind==='correlationScatter'?sources.length<2:sources.length===0);
  const requireElements=template.kind==='acrossLoading'&&['delta','relief','worsening'].includes(mode);
  const chosenRequired=(requireElements||config.elementMode==='selected')&&!(config.elementIds?.length);
  const request=useMemo(()=>({
    kind:cost?'costDuration':ANALYSIS_KIND[template.kind],mode,analysis,
    sources:cost||template.scenarioLevel?[]:sources.map(s=>({component_id:s.componentId,metric:s.measurementType})),
    scenarios:scenarioIds,excluded_scenarios:pinned?[]:header.scope.cases,elements:config.elementMode==='selected'||requireElements?config.elementIds??[]:[],
    equipment:isPlantChart(template.kind,config.metric)?'generator':config.equipment??'all',grid,kv,global_grid:pinned?null:header.grid,global_kv:pinned?null:header.kv,excluded_grids:pinned?[]:header.scope.grids,excluded_kvs:pinned?[]:header.scope.kvs,
    start:range.from,end:range.to,metric:template.kind==='acrossVoltage'?'voltage':config.metric??'loading',
    group_by:config.groupBy??(template.kind==='fan'?'scenario':'equipment'),profile:config.profile??'day',
    threshold:['episodes','exceedance'].includes(template.kind)?config.threshold??null:null,
    voltage_lower:config.voltageMinPct!==undefined?config.voltageMinPct/100:ASSESSMENT.voltageBandPu.lower,
    voltage_upper:config.voltageMaxPct!==undefined?config.voltageMaxPct/100:ASSESSMENT.voltageBandPu.upper,
    loading_limit:LOADING_LIMITS.overload,criteria:config.frontierCriteria??['cost','loading','voltage'],
    bins:config.bins??40,bandwidth:config.bandwidth??1,normalization:config.densityNormalization??'area',
    percentiles:config.percentiles??[5,25,50,75,95],method:config.correlationMethod??'pearson',aggregation:config.aggregation??'raw',
    resolution:Math.max(1,Math.round((config.resolutionMinutes??60)*60)),rolling:Math.round((config.rollingMinutes??0)*60),top:config.elementMode==='selected'?Math.min(100,Math.max(config.topN??20,config.elementIds?.length??0)):config.topN??20,
  }),[cost,template.kind,template.scenarioLevel,mode,analysis,sources,scenarioIds,header.scope,config,requireElements,grid,kv,header.grid,header.kv,range,pinned]);
  const key=JSON.stringify(request);
  useEffect(()=>{
    if(missing||emptyIntersection||chosenRequired)return;
    const controller=new AbortController();
    const timer=window.setTimeout(()=>{
      setError('');
      analyzeChart(JSON.parse(key),controller.signal).then(data=>{if(!controller.signal.aborted)setResult({key,data});})
        .catch((e:unknown)=>{if(!controller.signal.aborted){const failure=e as {response?:{data?:{detail?:string}};message?:string};setError(failure.response?.data?.detail??failure.message??'Auswertung nicht verfügbar.');}});
    },250);
    return()=>{window.clearTimeout(timer);controller.abort();};
  // `key` is the whole request; size and other presentation settings change `config` but never ask again.
  },[key,missing,emptyIntersection,chosenRequired]);
  const data=result?.key===key?result.data:null;
  const pick=(row:ChartRow)=>setSelected(row);
  const applyRange=()=>{
    if(!selected)return;
    const a=typeof selected.start==='number'?selected.start:typeof selected.t==='number'?selected.t:typeof selected.day==='string'?Date.parse(selected.day+'T00:00:00Z')/1000:null;
    const b=typeof selected.stop==='number'?selected.stop-1:a!==null?a+(selected.day?86399:3599):null;
    if(a!==null&&b!==null)setTimeRange({from:a,to:b});
  };
  const networkHref=mapLink(window.location.search,'charts',{analysis,element:typeof selected?.element==='string'?selected.element:null,
    scenario:typeof selected?.scenario==='string'?selected.scenario:null,t:typeof selected?.t==='number'?String(selected.t):null,focus:'map'});
  return <div><SectionCard persistKey={instance.id} title={template.name} actions={<>
    <ChartInfoDialog kind={template.kind} mode={mode}/>
    <button type="button" className="ab-chip" aria-label="Remove chart" onClick={()=>onRemove(instance.id)}>✕</button>
  </>}>
    {config.migrationNotes?.map(note=><p key={note} className="ab-progress" role="note">{note}</p>)}
    <PlotFilters template={template} config={config} availableSeries={availableSeries} onChange={update}/>
    {config.timeRange&&<div className="ab-chips" role="group" aria-label="Gespeicherter Plotzeitraum">
      <label className="ab-sub">Von · UTC<input type="datetime-local" className="ab-control" value={formatUtc(range.from)} onChange={event=>update({...config,timeRange:{...range,from:parseUtc(event.target.value)}})}/></label>
      <label className="ab-sub">Bis · UTC<input type="datetime-local" className="ab-control" value={formatUtc(range.to)} onChange={event=>update({...config,timeRange:{...range,to:parseUtc(event.target.value)}})}/></label>
      <button type="button" className="ab-chip" onClick={()=>update({...config,timeRange:undefined})}>Globalen Zeitraum verwenden</button>
    </div>}
    {!template.scenarioLevel&&!cost&&<details className="chart-analysis-options"><summary>Quellsignale für dieses Diagramm ({config.sourceKeys.length})</summary>
      <div className="chart-source-options">{availableSeries.map(s=><label key={s.key} className="chart-check"><input type="checkbox" checked={config.sourceKeys.includes(s.key)}
        onChange={e=>{const next=e.target.checked?[...config.sourceKeys,s.key]:config.sourceKeys.filter(key=>key!==s.key);if(next.length<=32)update({...config,sourceKeys:next});}}/>{s.componentName} · {s.measurementType}</label>)}</div>
      <p className="ab-sub">Signale über die Messgrößenauswahl hinzufügen. Für einen Scatterplot werden die ersten beiden Signale als Achsen, das dritte als optionale Farbe verwendet.</p>
    </details>}
    <details className="chart-analysis-options"><summary>Darstellung einstellen</summary>
      <AnalysisControls kind={template.kind} scenarioLevel={template.scenarioLevel} config={config} onChange={update}/>
    </details>
    {template.scenarioLevel&&<details className="chart-analysis-options"><summary>Szenarien und Betriebsmittel auswählen</summary>
      <ScenarioOptions kind={template.kind==='acrossLoading'&&['delta','relief','worsening'].includes(mode)?'acrossDelta':template.kind} config={config} onChange={patch=>update({...config,...patch})}/>
    </details>}
    {missing?<p className="ab-empty">Bitte die benötigten Quellsignale hinzufügen. Für den Scatterplot werden mindestens zwei zeitgleich vergleichbare Messgrößen benötigt.</p>
      :emptyIntersection?<p className="ab-empty">Globale und lokale Szenarioauswahl haben keine gemeinsame Teilmenge.</p>
      :chosenRequired?<p className="ab-empty">Bitte für die zeitgleiche Auslastungsänderung ausdrücklich Betriebsmittel auswählen.</p>
      :error?<p role="alert" className="ab-empty">{error}</p>
      :!data?<CoffeeLoader minHeight={280} label="Diagramm wird berechnet …" />:<>
        {!data.panels.length&&<p className="ab-empty">Keine gültigen Daten für diesen Umfang.</p>}
        <div className={data.panels.length>1?'chart-result-grid':undefined}>{data.panels.map((p,i)=><SectionCard className="chart-result-panel" key={p.title+'|'+i} persistKey={`result:${i}:${p.title}`} title={p.title} actions={<span>{p.unit}</span>}>
          {p.method&&<p className="ab-sub">{p.method}: {p.correlation==null?'nicht definiert':p.correlation.toLocaleString('de-DE',{maximumFractionDigits:4})} · {p.pairs??0} gültige Zeitpaare · {(p.hours??0).toLocaleString('de-DE',{maximumFractionDigits:2})} gemeinsame Studienintervallstunden</p>}
          {p.complete===false&&<p className="ab-progress" role="status">Unvollständige Paarabdeckung: Die Darstellung umfasst ausschließlich vergleichbare Lieferwerte; fehlende Gegenwerte sind keine Nullwerte.</p>}
          {p.note&&<p className="ab-sub">{p.note}</p>}
          {!p.rows.length?<p className="ab-empty">Keine auswertbaren Werte. Unbekannt ist nicht null.</p>:<AnalysisPlot panel={p} config={config} onPick={pick}/>}
          {['episodes','timeline','matrix','frontier','violin'].includes(p.kind)&&p.rows.length>0&&<details className="chart-data-quality"><summary>Ergebniswerte als Tabelle / Auswahl</summary>
            <div className="chart-result-table"><table className="ab-table"><thead><tr>{Object.keys(p.rows[0]).filter(k=>!Array.isArray(p.rows[0][k])).map(k=><th key={k}>{k}</th>)}<th>Auswahl</th></tr></thead><tbody>
              {p.rows.slice(0,500).map((r,j)=><tr key={j}>{Object.keys(p.rows[0]).filter(k=>!Array.isArray(p.rows[0][k])).map(k=><td key={k}>{r[k]===null?'unbekannt':typeof r[k]==='number'?r[k].toLocaleString('de-DE',{maximumFractionDigits:5}):String(r[k]??'')}</td>)}<td><button type="button" className="ab-chip" onClick={()=>pick(r)}>Auswählen</button></td></tr>)}
            </tbody></table></div>{p.rows.length>500&&<p>Die Tabelle zeigt 500 Darstellungszeilen.</p>}</details>}
          {config.showInterpretation&&<p className="chart-interpretation">{interpretChart(p)}</p>}
          {p.total_equipment&&p.total_equipment>p.rows.length&&p.kind!=='matrix'?<p className="ab-sub">{p.rows.length} Darstellungszeilen aus {p.total_equipment} Betriebsmitteln. Für weitere Elemente Auswahl oder Filter einschränken.</p>:null}
          {p.total_cells&&p.total_cells>p.rows.length?<p className="ab-sub">{p.rows.length} von {p.total_cells} Kontingenz-Betriebsmittel-Zellen angezeigt. Die Achsen werden nach vollständiger Auswertung auf den eingestellten Umfang begrenzt.</p>:null}
          {p.total_groups&&p.total_groups>p.rows.length?<p className="ab-sub">{p.rows.length} von {p.total_groups} Gruppen angezeigt. Kennzahlen wurden vor der Darstellungsbegrenzung vollständig berechnet.</p>:null}
        </SectionCard>)}</div>
        <details className="chart-data-quality"><summary>Vollständige Ergebnisdaten · Abdeckung und Bezugsgrößen</summary>
          <p>Statistik aus allen gültigen Werten im gewählten Umfang. Eine grafische Reduktion ändert die Kennzahlen nicht.</p>
          <table className="ab-table"><thead><tr><th>Messgröße</th><th>Gültige Betriebsmittelstunden</th><th>Fehlende Betriebsmittelstunden</th><th>Betriebsmittel</th></tr></thead>
            <tbody>{data.coverage.map(r=><tr key={r.metric+'|'+r.unit}><td>{r.metric} ({r.unit})</td><td>{(r.valid_element_hours??0).toLocaleString('de-DE')}</td><td>{(r.missing_element_hours??0).toLocaleString('de-DE')}</td><td>{r.elements}</td></tr>)}</tbody></table>
          {data.notes.map(note=><p key={note} className="ab-sub">{note}</p>)}
          <p>Kalenderstunden, Betriebsmittelstunden und gewichtete n-1-Studienzeitstunden sind nicht austauschbar. Nicht aufgezeichnete Studienintervalle bleiben unbekannt.</p>
        </details>
      </>}
    {selected&&<aside className="chart-drilldown" aria-label="Ausgewählter Datenpunkt">
      {selected.contingency&&<p>Kontingenz: {String(selected.contingency_name??selected.contingency)}</p>}
      <p>{String(selected.element_name??selected.label??selected.day??selected.scenario_name??'Auswahl')}</p>
      {(selected.start!==undefined||selected.t!==undefined||selected.day!==undefined)&&<button type="button" className="ab-chip" onClick={applyRange}>Zeitraum für weitere Analysen übernehmen</button>}
      {selected.element&&<a className="ab-chip" href={networkHref}>Betriebsmittel in der Netzkarte öffnen</a>}
      <button type="button" className="ab-chip" onClick={()=>setSelected(null)}>Auswahl schließen</button>
    </aside>}
  </SectionCard></div>;
}
