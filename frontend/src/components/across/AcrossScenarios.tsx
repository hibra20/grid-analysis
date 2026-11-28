import { useScenarioSelection } from '../../hooks/useScenarioSelection';
import { ElementComparison } from '../CompareDialog';
import RedispatchComparison from '../network/RedispatchComparison';
import RedispatchProfile from '../network/RedispatchProfile';
import TechnicalEconomicTable from '../network/TechnicalEconomicTable';
import { Suspense, lazy, memo, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import TimeRangeControl from '../TimeRangeControl';
import { useAcrossData } from '../../hooks/useAcrossData';
import { useGridFilter } from '../../hooks/useGridFilter';
import { gridLabel } from '../../util/grids';
import { SUMMARY_IDS, analyse, compareScenarioCriticality, kpis, lineStats, summarySections, type SummarySection, byStatus, type StatusFilter } from '../../util/acrossScenarios';
import type { OutageOverview } from '../../hooks/useOutageManagement';
import { CalculationContext } from '../OutageManagement';
import { assessScenario, compareVerdict, equipmentKind, filterByEquipment, type EquipmentKind } from '../../util/outageAssessment';
import ErrorBoundary from '../ErrorBoundary';
import EquipmentFilter, { type EquipmentFilterValue } from './EquipmentFilter';
import AcrossKpis from './AcrossKpis';
import ScenarioDetails from './ScenarioDetails';
import ScenarioInfo from './ScenarioInfo';
import ResultQuality from './ResultQuality';
import { HelpContext } from './help';
import { SectionCard } from './shared';
import { readParam, writeParam } from '../../util/shareLink';
import { workspacesOf, type DashboardPageId, type WorkspaceId } from '../../util/workspaces';
import DashboardSection from '../DashboardSection';

const N1PairsChart = lazy(() => import('./N1PairsChart'));
const AcrossCharts = lazy(() => import('./AcrossCharts'));
const DistributionCharts = lazy(() => import('./DistributionCharts'));
const GridScenarioMatrix = lazy(() => import('./GridScenarioMatrix'));
const StateMatrix = lazy(() => import('./StateMatrix'));
const ChangeDistribution = lazy(() => import('./ChangeDistribution'));
const TimePointView = lazy(() => import('../views/TimePointView'));
const AssetExplorer = lazy(() => import('../views/AssetExplorer'));
const ScenarioVerdicts = lazy(() => import('./ScenarioVerdicts'));
const VoltageMatrix = lazy(() => import('./VoltageMatrix'));
const LineScenarioHeatmap = lazy(() => import('./LineScenarioHeatmap'));
const LineSummaryTable = lazy(() => import('./LineSummaryTable'));

const HELP_KEY = 'across-help';
const COMPARISON_SIZES = [12, 25, 50, 100];
const readHelp = (): boolean => {
  try { return localStorage.getItem(HELP_KEY) === '1'; } catch { return false; }
};

/**
 * Across-scenarios evaluation, ordered like an outage assessment: result and verdicts first (always
 * loaded), then the chosen scenario, voltage, loading matrix, comparison and the reference table.
 * Everything below the verdicts mounts only when it is scrolled near, and the data arrives scenario
 * by scenario, so a very large database never blocks the first view.
 * Memoised: the page re-renders on every section the user scrolls past (navigation highlight), and a
 * large evaluation takes over a second to render; it only has to follow its own props and data.
 */
function OnDemandPanel({ title, description, children }: {
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <SectionCard
      className="on-demand-section"
      title={title}
      summary={description}
      defaultOpen={false}
    >
      {children}
    </SectionCard>
  );
}

export default memo(function AcrossScenarios({ page = 'evaluation', refreshKey, progress, calculation, onWorkspaceChange, onSectionsChange }: {
  /** The sections of this page are rendered: the evaluation, or the asset view of the charts page. */
  page?: DashboardPageId;
  refreshKey: number;
  /** What the PowerFactory script is doing and runs with problems: top of the assessment. */
  progress?: ReactNode;
  /** Where the results come from (model, study case, version). */
  calculation?: OutageOverview;
  onWorkspaceChange?: (workspace: WorkspaceId) => void;
  /** Reports the sections currently on screen, for the navigation bar. */
  onSectionsChange?: (sections: SummarySection[]) => void;
}) {
  // `data` is already restricted to the grid chosen in the dashboard header.
  const { data: loaded, total, shown, failed, loading, error, failures } = useAcrossData(refreshKey);
  // Calculation-status filter (?status=…): all scenarios, only complete ones, or only those with a problem.
  const [status, setStatusState] = useState<StatusFilter>(() => {
    const value = readParam('status');
    return value === 'complete' || value === 'problems' ? value : 'all';
  });
  const setStatus = useCallback((value: StatusFilter) => {
    setStatusState(value);
    writeParam('status', value === 'all' ? null : value);
  }, []);
  const data = useMemo(
    () => (loaded && status !== 'all' ? { ...loaded, scenarios: byStatus(loaded.scenarios, status) } : loaded), [loaded, status]);
  // An element clicked on the network map, shown in the asset view.
  // An element to show in the asset view: from the address (?asset=…, a link from the evaluation) or a map click.
  const [assetRequest, setAssetRequest] = useState<{ id: string; at: number } | null>(() => {
    const id = readParam('asset');
    return id ? { id, at: 0 } : null;
  });
  const pickAsset = useCallback((id: string) => {
    if (page === 'charts') {
      // The asset view lives on the charts page: open the element there.
      const query = new URLSearchParams({ view: 'assets', asset: id });
      const analysisId = readParam('analysis');
      if (analysisId) query.set('analysis', analysisId);
      window.location.assign(`/?${query}`);
      return;
    }
    setAssetRequest({ id, at: Date.now() });
    onWorkspaceChange?.('assets');
  }, [page, onWorkspaceChange]);
  const problemCount = useMemo(() => byStatus(loaded?.scenarios ?? [], 'problems').length, [loaded]);
  const { grid, scope } = useGridFilter();
  const shows = useCallback((workspace: WorkspaceId) => workspacesOf(page).some((w) => w.id === workspace), [page]);
  // The chosen scenario travels in the address (?scenario=…), so a link or bookmark opens it again.
  const { scenario: selected, setScenario: setSelected, reference, comparisons } = useScenarioSelection();
  const [kind, setKind] = useState<EquipmentFilterValue>('all');
  const [comparisonSize, setComparisonSize] = useState(COMPARISON_SIZES[0]);
  const [help, setHelp] = useState(readHelp);
  const toggleHelp = useCallback(() => {
    setHelp((value) => {
      try { localStorage.setItem(HELP_KEY, value ? '0' : '1'); } catch { /* storage unavailable: keep it for this visit */ }
      return !value;
    });
  }, []);

  const buses = useMemo(() => data?.buses ?? [], [data]);
  // The assessment parts (key figures, verdicts, profile, details) always cover all equipment ...
  const full = useMemo(() => (data ? analyse(data) : null), [data]);
  // ... the comparison parts (matrix, charts, table) follow the equipment filter.
  const analysis = useMemo(() => {
    if (!data) return null;
    if (kind === 'all' && comparisons === null) return full;
    return analyse({ ...data, scenarios: comparisons !== null ? data.scenarios.filter(s => comparisons.includes(s.id)) : data.scenarios, lines: filterByEquipment(data.lines, kind) });
  }, [data, kind, full, comparisons]);
  const kindCounts = useMemo(() => {
    const counts: Record<EquipmentKind, number> = { line: 0, transformer: 0, other: 0 };
    for (const line of data?.lines ?? []) counts[equipmentKind(line.type)] += 1;
    return counts;
  }, [data]);
  // ... the verdict never does: it always considers all branches and all busbars.
  const assessments = useMemo(
    () => new Map((data?.scenarios ?? []).map((scenario) => [scenario.id, assessScenario(scenario, data?.lines ?? [], buses)])),
    [data, buses],
  );
  useEffect(() => {
    onSectionsChange?.(full && full.scenarios.length > 0 ? summarySections(full, buses.length) : []);
  }, [full, buses.length, onSectionsChange]);
  const defaultId = useMemo(
    () => (full
      ? [...full.scenarios].sort((a, b) => {
          const x = assessments.get(a.scenario.id);
          const y = assessments.get(b.scenario.id);
          return (x && y ? compareVerdict(x, y) : 0) || compareScenarioCriticality(a, b);
        })[0]?.scenario.id ?? null
      : null),
    [full, assessments],
  );
  const selectedId = selected && full?.scenarios.some((s) => s.scenario.id === selected) ? selected : defaultId;
  // The asset view: every branch and busbar of the analysis, starting with the branch of the highest loading.
  const assetItems = useMemo(() => [
    ...(full?.lines ?? []).map((s) => ({ id: s.line.id, name: s.line.name, class_name: s.line.class_name, type: s.line.type, nominal_kv: s.line.nominal_kv })),
    ...buses.map((b) => ({ id: b.id, name: b.name, class_name: b.class_name, type: b.type, nominal_kv: b.nominal_kv })),
  ].sort((a, b) => a.name.localeCompare(b.name, 'en')), [full, buses]);
  const worstBranch = useMemo(
    () => [...(full?.lines ?? [])].sort((a, b) => (b.max ?? -Infinity) - (a.max ?? -Infinity))[0]?.line.id ?? null, [full]);
  const scenarioCodes = useMemo(() => new Map((full?.scenarios ?? []).map((s) => [s.scenario.id, s.code])), [full]);
  const codeOf = useCallback((id: string) => scenarioCodes.get(id) ?? id, [scenarioCodes]);
  const scenarioList = useMemo(() => (full?.scenarios ?? []).map((s) => s.scenario), [full]);
  const overviewStats = useMemo(() => {
    if (!full || !data) return null;
    if (!selected) return { kpis: full.kpis, scenarios: full.scenarios, assessments };
    const scenario = full.scenarios.find(s => s.scenario.id === selected);
    const assessment = assessments.get(selected);
    if (!scenario || !assessment) return null;
    const scenarios = [scenario];
    const scoped = [scenario.scenario];
    const hours = scenario.scenario.period_hours ?? data.period_hours;
    const lines = data.lines.map(line => lineStats(line, scoped, hours));
    return { kpis: kpis(lines, scenarios, hours), scenarios, assessments: new Map([[selected, assessment]]) };
  }, [full, data, selected, assessments]);
  const contextIds = useMemo(() => {
    if (!selected) return scenarioList.map(scenario => scenario.id);
    const excluded = scope.cases.includes(selected) ||
      loaded?.scenarios.some(scenario => scenario.id === selected) && !scenarioCodes.has(selected);
    return excluded ? [] : [selected];
  }, [selected, scenarioCodes, loaded, scope.cases, scenarioList]);
  const costScenarioIds = useMemo(() => new Set(full?.scenarios.map(s => s.scenario.id)), [full]);
  const selectedScenario = full?.scenarios.find((s) => s.scenario.id === selectedId) ?? null;
  const n1Excluded = useMemo(() => status === 'all' ? scope.cases : [
    ...scope.cases,
    ...byStatus(loaded?.scenarios ?? [], status === 'complete' ? 'problems' : 'complete').map(s => s.id),
  ], [scope.cases, status, loaded]);
  const n1Selection = { preferred: selected, excludedScenarioIds: n1Excluded, refreshKey };

  if (error && !data || !analysis || !full || full.scenarios.length === 0) {
    const message = error && !data ? error : loading ? 'Loading evaluation …' : loaded && status !== 'all'
      ? 'No scenario matches the status filter.' : 'No calculated scenarios yet.';
    return <>{workspacesOf(page).map(meta => <DashboardSection key={meta.id} workspace={meta.id} lazy={meta.id !== 'assessment'}>
      {meta.id === 'quality' ? <ResultQuality scenarios={[]} codeOf={id => id} /> : <p role={error ? 'alert' : 'status'}>{message}</p>}
      {meta.id === 'assessment' && <>
        {progress}
        {calculation && <SectionCard id={SUMMARY_IDS.kpis} title="Assessment overview">
          <CalculationContext {...calculation} scenarioIds={contextIds} />
        </SectionCard>}
      </>}
      {meta.id === 'contingencies' && <Suspense fallback={<p>Kontingenzen werden geladen …</p>}><N1PairsChart kind="n1BeforeAfter" {...n1Selection} /><N1PairsChart kind="n1Flow" {...n1Selection} /></Suspense>}
      {loaded && status !== 'all' && <button type="button" className="ab-chip" onClick={() => setStatus('all')}>Show all scenarios</button>}
    </DashboardSection>)}</>;
  }
  const periodHours = data!.period_hours;
  return (
    <HelpContext.Provider value={help}>
      <div className="across-scope grid gap-3" aria-label="Across-scenarios evaluation">
        {shows('scenarios') && <DashboardSection workspace="scenarios" lazy>
          <ScenarioInfo scenarios={scenarioList} codeOf={codeOf} selectedId={selectedId} onSelect={setSelected} periodHours={periodHours} period={data!.period} />
        </DashboardSection>}
        {shows('assessment') && <DashboardSection workspace="assessment">
        {progress}
        {failures.length > 0 && <details open className="ab-progress" role="alert"><summary>Unvollständige Auswertung: {failed} Szenarien konnten nicht geladen werden.</summary><ul>{failures.map(message => <li key={message}>{message}</li>)}</ul></details>}
        <div className="ab-toolbar">
          {loading && shown < total ? (
            <div className="ab-progress" role="status" aria-live="polite">
              <span className="ab-progress__bar" aria-hidden><span style={{ width: `${(shown / Math.max(total, 1)) * 100}%` }} /></span>
              scenarios {shown} / {total}
            </div>
          ) : failed > 0 ? (
            <span className="ab-progress" role="status">{failed} of {total} scenarios could not be loaded.</span>
          ) : <span />}
          <div className="ab-chips">
            <label className="ab-sub" htmlFor="status-filter">Calculation status</label>
            <select id="status-filter" className="ab-control" value={status} onChange={(e) => setStatus(e.target.value as StatusFilter)}>
              <option value="all">All scenarios</option>
              <option value="complete">Complete only</option>
              <option value="problems">With problems ({problemCount})</option>
            </select>
            <button type="button" className="ab-chip" aria-pressed={help} onClick={toggleHelp} title="Show or hide the explanations of all sections">Explanations</button>
          </div>
        </div>
        {data!.listing && (
          <p className="ab-progress" role="note">
            Large analysis: {data!.listing.listed_lines.toLocaleString('en-GB')} of {data!.listing.lines.toLocaleString('en-GB')} branches
            and {data!.listing.listed_buses.toLocaleString('en-GB')} of {data!.listing.buses.toLocaleString('en-GB')} busbars are listed:
            every branch switched off, at or above {data!.listing.warning} % or above a limit at any time, every busbar
            outside or within {data!.listing.margin} p.u. of {data!.listing.band[0]}–{data!.listing.band[1]} p.u., and the
            {' '}{data!.listing.top} highest loadings, changes and voltage deviations per scenario. Verdicts and key figures are
            complete; an element not listed in a scenario stays below these values there (shown as –).
          </p>
        )}


          <SectionCard
            id={SUMMARY_IDS.kpis}
            title="Assessment overview"
            summary={`${overviewStats?.scenarios.length === 1 ? overviewStats.scenarios[0].scenario.name : `${overviewStats?.scenarios.length ?? 0} scenarios`} · ${grid === null ? 'all grids' : gridLabel(grid)}`}
            actions={<div className="ab-chips items-center">
              <label className="ab-sub" htmlFor="overview-scope">Overview scope</label>
              <select id="overview-scope" className="ab-control max-w-full" value={selected ?? ''} onChange={e => setSelected(e.target.value || null)}>
                <option value="">All scenarios</option>
                {selected && !scenarioCodes.has(selected) && <option value={selected}>{calculation?.overview?.scenarios.find(s => s.id === selected)?.name ?? 'Selected scenario'}</option>}
                {full.scenarios.map(({ code, scenario }) => <option key={scenario.id} value={scenario.id}>{code} · {scenario.name}</option>)}
              </select>
            </div>}
          >
            <div className="grid gap-3">
              {overviewStats ? <AcrossKpis {...overviewStats} /> : <p className="ab-empty" role="status">
                {loading ? 'Loading scenario assessment …' : 'No assessment results for this scenario within the current scope.'}
              </p>}
              {calculation && <CalculationContext {...calculation} scenarioIds={contextIds} />}
            </div>
          </SectionCard>
          {selectedScenario && <ErrorBoundary label="Network state matrix">
            <Suspense fallback={null}>
              <StateMatrix scenarioId={selectedScenario.scenario.id} label={`${selectedScenario.code} ${selectedScenario.scenario.name}`} lines={data!.lines} buses={buses}
                switchedOff={selectedScenario.scenario.outaged_element_ids} />
            </Suspense>
          </ErrorBoundary>}
          <ErrorBoundary label="Verdict per grid">
            <Suspense fallback={null}>
              <GridScenarioMatrix scenarios={scenarioList} lines={data!.lines} buses={buses} codeOf={codeOf} />
            </Suspense>
          </ErrorBoundary>

        </DashboardSection>}
        {shows('outages') && <DashboardSection workspace="outages" lazy>
          <ScenarioDetails scenarios={full.scenarios} selectedId={selectedId} onSelect={setSelected} />
        </DashboardSection>}
        {shows('loading') && <DashboardSection workspace="loading" lazy>
          <ErrorBoundary label="Verdict per scenario">
            <Suspense fallback={null}><ScenarioVerdicts scenarios={full.scenarios} assessments={assessments} /></Suspense>
          </ErrorBoundary>
          <ErrorBoundary label="Distribution">
            <Suspense fallback={<div className="ab-empty" aria-busy>Loading the distribution …</div>}>
              <DistributionCharts scenarioIds={scenarioList.map(scenario => scenario.id)} />
            </Suspense>
          </ErrorBoundary>
          <ErrorBoundary label="Change against REF">
            <Suspense fallback={null}>
              <ChangeDistribution scenarioIds={scenarioList.map(scenario => scenario.id)} />
            </Suspense>
          </ErrorBoundary>

          <p className="ab-sub">Matrizen, sortierbare Tabellen und Referenzdiagramme stehen im Szenariovergleich. Betriebsmitteldetails öffnen einzelne Zeitreihen.</p>
        </DashboardSection>}
        {shows('assets') && <DashboardSection workspace="assets" lazy>
          <ErrorBoundary label="Asset">
            <Suspense fallback={<div className="ab-empty" aria-busy>Loading asset view …</div>}>
              <AssetExplorer items={assetItems} defaultId={worstBranch} codes={scenarioCodes} requested={assetRequest} />
            </Suspense>
          </ErrorBoundary>
        </DashboardSection>}
        {shows('network') && <DashboardSection workspace="network" lazy>
          {selectedScenario && <>
            <div className="ab-toolbar">
              <label className="ab-chips">Scenario for network view
                <select className="ab-control" value={selectedScenario.scenario.id} onChange={e => setSelected(e.target.value)}>
                  {full.scenarios.map(({ code, scenario }) => <option key={scenario.id} value={scenario.id}>{code} {scenario.name}</option>)}
                </select>
              </label>
              <TimeRangeControl />
            </div>
            <ErrorBoundary label="Network at a time">
              <Suspense fallback={<div className="ab-empty" aria-busy>Loading network view …</div>}>
                <TimePointView scenarioId={selectedScenario.scenario.id} label={`${selectedScenario.code} ${selectedScenario.scenario.name}`} refreshKey={refreshKey} onPickAsset={pickAsset} />
              </Suspense>
            </ErrorBoundary>
          </>}
        </DashboardSection>}
        {shows('compare') && <DashboardSection workspace="compare" lazy>
            {reference && <><p className="ab-sub">Gewählte Referenz: {scenarioList.find(s => s.id === reference)?.name ?? reference}. Der technische Freischaltungsentscheid behält seine native REF-Basis.</p>{(comparisons ?? scenarioList.map(s => s.id)).filter(id => id !== reference).map(id => <SectionCard key={`${reference}|${id}`} title={`Referenzvergleich · ${scenarioList.find(s => s.id === id)?.name ?? id}`} defaultOpen={false}><ElementComparison a={reference} b={id} /></SectionCard>)}</>}

            <EquipmentFilter value={kind} onChange={setKind} counts={kindCounts} />
            <SectionCard id={SUMMARY_IDS.charts} title="Scenario comparison" summary={`${analysis.scenarios.length} scenarios · ${analysis.lines.length} equipment`}
              actions={<div className="ab-chips items-center">
                <label className="ab-sub" htmlFor="comparison-size">Equipment per plot</label>
                <select id="comparison-size" className="ab-control" value={comparisonSize} onChange={e => setComparisonSize(Number(e.target.value))}>
                  {COMPARISON_SIZES.map(size => <option key={size} value={size}>Top {size}</option>)}
                </select>
              </div>}
            >
              <ErrorBoundary label="Evaluation charts">
                <Suspense fallback={<div className="ab-empty" aria-busy>Loading charts …</div>}>
                  <AcrossCharts lines={analysis.lines} scenarios={analysis.scenarios} periodHours={periodHours} top={comparisonSize} />
                </Suspense>
              </ErrorBoundary>
            </SectionCard>
            <OnDemandPanel
              title="Equipment × scenario matrix"
              description={`${analysis.lines.length} equipment items across ${analysis.scenarios.length} scenarios.`}
            >
              <Suspense fallback={<div className="ab-empty" aria-busy>Loading equipment matrix …</div>}>
                <LineScenarioHeatmap lines={analysis.lines} scenarios={analysis.scenarios} selectedId={selectedId} onSelect={setSelected} />
              </Suspense>
            </OnDemandPanel>
            <OnDemandPanel
              title="Detailed equipment table"
              description="Every calculated value and scenario relationship for audit or export work."
            >
              <Suspense fallback={<div className="ab-empty" aria-busy>Loading detail table …</div>}>
                <LineSummaryTable lines={analysis.lines} scenarios={analysis.scenarios} hasLodf={data!.has_lodf} periodHours={periodHours} />
              </Suspense>
            </OnDemandPanel>
        </DashboardSection>}
        {shows('voltage') && <DashboardSection workspace="voltage" lazy>
            {buses.length > 0 && (
              <OnDemandPanel
                title="Busbar voltage matrix"
                description={`${buses.length} busbars across ${full.scenarios.length} scenarios. Expand for cell-level evidence.`}
              >
                <Suspense fallback={<div className="ab-empty" aria-busy>Loading voltage matrix …</div>}>
                  <VoltageMatrix buses={buses} scenarios={full.scenarios} selectedId={selectedId} onSelect={setSelected} />
                </Suspense>
              </OnDemandPanel>
            )}
          {!buses.length && <p className="ab-empty">Keine Spannungsmessungen in dieser Analyse gespeichert.</p>}
        </DashboardSection>}
        {shows('contingencies') && <DashboardSection workspace="contingencies" lazy>
          <p className="ab-sub">Inselnetz- und Berechnungsbefunde stammen aus den importierten Ergebnissen. Nichtkonvergenz allein ist kein Nachweis einer Inselbildung.</p>
          <div className="ab-scroll"><table className="ab-table"><caption>Berechnungs- und Inselnetzhinweise je Szenario</caption><thead><tr><th>Szenario</th><th>Berechnungsstatus</th><th>Importierter Hinweis</th></tr></thead><tbody>{scenarioList.map(s => <tr key={s.id}><td>{codeOf(s.id)} · {s.name}</td><td>{s.status ?? 'nicht aufgezeichnet'}</td><td>{s.lodf_note || 'Kein gesonderter Inselnetzhinweis gespeichert'}</td></tr>)}</tbody></table></div>
          <Suspense fallback={<p>N-1-Ergebnisse werden geladen …</p>}><N1PairsChart kind="n1BeforeAfter" {...n1Selection} /><N1PairsChart kind="n1Flow" {...n1Selection} /></Suspense>
        </DashboardSection>}
        {shows('redispatch') && <DashboardSection workspace="redispatch" lazy>
          <RedispatchComparison revision={refreshKey} visibleIds={costScenarioIds} />
          <ErrorBoundary label="Redispatch profile"><RedispatchProfile revision={refreshKey} /></ErrorBoundary>
          <ErrorBoundary label="Technical verdict and cost">
            <TechnicalEconomicTable scenarios={scenarioList} assessments={assessments} lines={data!.lines} codeOf={codeOf} revision={refreshKey} />
          </ErrorBoundary>
          <p className="ab-sub">Kosten beruhen ausschließlich auf explizit importierten Energiemengen und Preisen. Ohne Lieferung bleiben Mengen und Kosten unbekannt.</p>
          <a className="ab-chip" href={`/network?${new URLSearchParams({ analysis: readParam('analysis') ?? '', layer: 'cost', ...(selectedId ? { scenario: selectedId } : {}) })}`}>Stündliche Mengen, Kraftwerkstabelle und Redispatch-Import öffnen</a>
        </DashboardSection>}
        {shows('quality') && <DashboardSection workspace="quality" lazy><ResultQuality scenarios={scenarioList} codeOf={codeOf} /></DashboardSection>}
      </div>
    </HelpContext.Provider>
  );
});
