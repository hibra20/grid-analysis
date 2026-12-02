import type { ChartKind } from './chartTemplates';
import type { DynamicChartConfig } from '../../util/dynamicCharts';

const MODES: Record<string, [string, string][]> = {
  overlay: [['default', 'Zeitreihe']],
  histogram: [['absolute','Absolute Betriebsmittelstunden'],['relative','Relative gültige Dauer (%)']],
  boxplot: [['violinBox', 'Violin + Boxplot'], ['violin', 'Violin Plot'], ['boxplot', 'Boxplot']],
  durationCurve: [['default', 'Dauerlinie'], ['cumulative', 'Kumulative Überschreitung'], ['cost', 'Cost Duration Curve']],
  correlationScatter: [['default', 'Scatterplot'], ['colour', 'Dritte Farbmessgröße'], ['hexbin', 'Hexbin-Dichte']],
  acrossLoading: [['maximum', 'Maximale Auslastung'], ['range', 'Auslastungsbereich'], ['delta', 'Zeitgleiche Änderung zu REF'], ['worsening', 'Verschärfung'], ['relief', 'Entlastung'], ['reserve', 'Thermische Reserve']],
  acrossVoltage: [['range', 'Spannungsbereich / Band'], ['minimum', 'Minimum'], ['maximum', 'Maximum'], ['delta', 'Zeitgleiche ΔU'], ['undervoltage', 'Unterspannung'], ['overvoltage', 'Überspannung'], ['reserve', 'Spannungsreserve']],
  acrossLodf: [['default', 'LODF / Auslastungsänderung'], ['bars', 'Balken je Betriebsmittel']],
  calendar: [['default', 'Verletzungsstunden'], ['maximum', 'Maximum'], ['intensity', 'Verletzungsintensität'], ['critical', 'Kritische Betriebsmittel'], ['quality', 'Datenqualität']],
  pareto: [['intensity', 'Verletzungsintensität'], ['hours', 'Verletzungsstunden'],['events','Zusammenhängende Episoden']],
  quadrant: [['default','Einzelpaare'],['hexbin','Dichte zeitgleicher Paare']],
  contingencyHeatmap: [['maximum', 'Maximum'], ['minimum','Minimum'],['delta','Zeitgleiche Änderung n-1′ zu n-1'],['duration', 'Verletzungsdauer'], ['intensity', 'Verletzungsintensität'],['verdict','Absolute technische Bewertung']],
};
const GROUPS = [['equipment','Betriebsmittel'],['grid','Grid'],['voltage','Spannungsebene'],['scenario','Szenario'],['state','Netzzustand'],
  ['hour','Tageszeit (UTC)'],['weekday','Wochentag (UTC)'],['daytype','Werktag / Wochenende (UTC)'],['month','Monat (UTC)'],['season','Jahreszeit'],['day','Tag (UTC)'],['plant','Kraftwerk'],['contingency','Kontingenz (n-1-Beiträge)']] as const;

export default function AnalysisControls({ kind, config, onChange, expanded=false, scenarioLevel=false }: { expanded?:boolean;scenarioLevel?:boolean;kind: ChartKind; config: DynamicChartConfig; onChange: (c: DynamicChartConfig) => void }) {
  const patch = (next: Partial<DynamicChartConfig>) => onChange({ ...config, ...next });
  const control = 'grid-form-input grid-form-input--compact';
  const select = <K extends keyof DynamicChartConfig,>(key: K, label: string, options: readonly (readonly [string, string])[], fallback: string) => (
    <label className="chart-option"><span>{label}</span><select aria-label={label} className={control} value={String(config[key] ?? fallback)}
      onChange={e => patch({ [key]: e.target.value, ...(key==='metric' ? { elementMode:'auto', elementIds:[] } : {}) } as Partial<DynamicChartConfig>)}>{options.map(([v,t]) => <option key={v} value={v}>{t}</option>)}</select></label>);
  const check = (key: 'regression'|'showInterpretation'|'showWhiskers'|'showOutliers'|'showBand'|'highlightViolations', label: string, fallback = false) => (
    <label className="chart-check"><input type="checkbox" checked={config[key] ?? fallback} onChange={e => patch({ [key]: e.target.checked })}/>{label}</label>);
  const numeric = (key: 'bandwidth'|'bins'|'rollingMinutes'|'resolutionMinutes'|'threshold'|'height'|'width', label: string, value: number, min: number, max: number, step = 1) => (
    <label className="chart-option"><span>{label}</span><input type="number" aria-label={label} className={control} value={config[key] ?? value} min={min} max={max} step={step}
      onChange={e => { const n=Number(e.target.value); if (Number.isFinite(n)) patch({ [key]: Math.min(max, Math.max(min,n)) }); }}/></label>);
  const economic = [['cost','Redispatch-Kosten (je Kraftwerk)'],['energy','Redispatch-Energie (je Kraftwerk)']] as const;
  const metricOptions = [
    ['loading','Auslastung (%)'],
    ['voltage','Spannung'],
    ...(kind==='overlay'
      ? [['active_power','Wirkleistung P (MW)'],['reactive_power','Blindleistung Q (Mvar)'],['current','Strom I (kA)'],['apparent_power','Scheinleistung S (MVA)']] as const
      : []),
    ...(['calendar','pareto','timeline'].includes(kind)||kind==='overlay' ? economic : []),
  ] as const;
  return <details className="chart-analysis-options" open={expanded}><summary>Darstellung und Statistik</summary><div className="chart-options-grid">
    {MODES[kind] && select('analysisMode','Darstellung',MODES[kind],MODES[kind][0][0])}
    {['boxplot','ridgeline','histogram','fan','pareto','waterfall'].includes(kind) && select('groupBy','Gruppierung',GROUPS.filter(([key])=>kind==='waterfall'?['equipment','plant','grid','day'].includes(key):kind==='pareto'?['equipment','plant','grid','voltage','scenario','state','day','contingency'].includes(key):key!=='contingency'),kind === 'fan' ? 'scenario' : 'equipment')}
    {(['calendar','episodes','quadrant','pareto','contingencyHeatmap'].includes(kind)||(kind==='overlay'&&scenarioLevel)) && select('metric','Messgröße',metricOptions, 'loading')}
    {kind==='overlay' && <>
      {select('aggregation','Zeitaggregation',[['raw','Unverändert'],['AVG','Zeitgewichteter Mittelwert'],['MIN','Minimum'],['MAX','Maximum'],['MINMAX','Min/Max-Band'],['SUM','Summe (nur additive Messgrößen)']], 'raw')}
      {numeric('resolutionMinutes','Intervall (min)',60,1,527040)}
      {numeric('rollingMinutes','Gleitender Mittelwert (min, 0 = aus)',0,0,527040)}
      {check('showBand','Spannungs-/Warnband')}{check('highlightViolations','Grenzwertverletzungen hervorheben')}
    </>}
    {['overlay','fan','boxplot','ridgeline','ramp'].includes(kind) && <>
      <label className="chart-option"><span>Grenzwertlinien (mit Komma trennen)</span><input className={control}
        defaultValue={config.thresholdLevels?.join(', ') ?? ''} onBlur={e => patch({ thresholdLevels: e.target.value.split(',').map(v=>v.trim()).filter(Boolean).map(Number).filter(Number.isFinite) })}/></label>
    </>}
    {['boxplot','ridgeline'].includes(kind) && <>
      {numeric('bandwidth','Dichteglättung',1,.1,5,.1)}
      {select('densityNormalization','Normalisierung',[['area','Gleiche Fläche'],['peak','Gleiche Spitzenbreite'],['hours','Nach gültiger Dauer']], 'area')}
      {check('showWhiskers','Whisker',true)}{check('showOutliers','Ausreißer',true)}
    </>}
    {['histogram','ramp','correlationScatter','quadrant'].includes(kind) && numeric('bins','Klassen / Dichteauflösung',40,5,200)}
    {kind==='fan' && <>
      {select('profile','Zeitprofil',[['day','Typischer Tag'],['week','Typische Woche'],['year','Typisches Jahr']], 'day')}
      <label className="chart-option"><span>Perzentile (0–100)</span><input className={control} defaultValue={(config.percentiles ?? [5,25,50,75,95]).join(', ')}
        onBlur={e => { const p=e.target.value.split(',').map(Number).filter(v=>Number.isFinite(v)&&v>=0&&v<=100).slice(0,9); if (p.length) patch({percentiles:p}); }}/></label>
    </>}
    {['correlationScatter','correlationMatrix'].includes(kind) && select('correlationMethod','Korrelationsmaß',[['pearson','Pearson (linear)'],['spearman','Spearman (Ränge)'],['kendall','Kendall τ-b (gewichtete Paare)']], 'pearson')}
    {kind==='correlationScatter' && check('regression','Regressionslinie')}
    {kind==='frontier'&&<fieldset className="chart-option"><legend>Vergleichskriterien (mindestens zwei)</legend>
      {(['cost','loading','voltage','critical'] as const).map(k=><label className="chart-check" key={k}><input type="checkbox" checked={(config.frontierCriteria??['cost','loading','voltage']).includes(k)}
        onChange={e=>{const keys=config.frontierCriteria??['cost','loading','voltage'];const next=e.target.checked?[...keys,k]:keys.filter(v=>v!==k);if(next.length>=2)patch({frontierCriteria:next});}}/>
        {{cost:'Kosten (EUR)',loading:'Auslastungsintensität (pp·h)',voltage:'Spannungsintensität (p.u.·h)',critical:'Kritische Studienzeitpunkte'}[k]}</label>)}
    </fieldset>}
    {['episodes','exceedance'].includes(kind) && numeric('threshold','Oberer Grenzwert',config.metric==='voltage'?1.1:100,-1e9,1e9,.1)}
    {numeric('width','Kartenbreite (px)',900,320,2400,20)}
    {numeric('height','Kartenhöhe (px)',620,360,1800,20)}
    {check('showInterpretation','Datenabhängige Interpretation')}
  </div></details>;
}
