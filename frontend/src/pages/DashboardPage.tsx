// @refresh reset  ← force full remount on hot reload so stale React state
// (e.g. resolutions carrying a non-array HMR-preserved value) never leaks into
// child components.
import { Activity, useId, useEffect, useState, useCallback, useMemo, useRef, lazy, Suspense } from 'react';
import {
  getFacilities,
  searchComponents,
  getMeasurementTypes,
  getTimeseries,
  getResolutions,
  clearCache,
  RawRangeTooLargeError,
  type Facility,
  type GridComponent,
  type MeasurementTypeInfo,
  type ResolutionInfo,
  type TimeseriesData,
} from '../api/client';
// Chart components are lazy-loaded. Each one pulls in its slice of ECharts
// (~150-300 KB) as a separate chunk, so the dashboard's first paint only
// downloads the bare frame + dropdowns. Charts then stream in as the user
// scrolls / switches tabs.
const TimeseriesChart          = lazy(() => import('../components/charts/TimeseriesChart'));
import ErrorBoundary from '../components/ErrorBoundary';
import SearchableDropdown from '../components/SearchableDropdown';
import { ValidationGate } from '../components/ValidationDetails';
import { loadError } from '../util/loadError';
import AnalysisPicker from '../components/AnalysisPicker';
import ShareLink from '../components/ShareLink';
import LimitsDialog from '../components/LimitsDialog';
import Bookmarks from '../components/Bookmarks';
import CompareDialog from '../components/CompareDialog';
import DatabaseGraphDialog from '../components/DatabaseGraphDialog';
import { useCollapsible } from '../hooks/useCollapsible';
import { useAnalysis } from '../hooks/useAnalysis';
import { GridFilterContext, useGridFilter } from '../hooks/useGridFilter';
import { inGrid, atVoltage } from '../util/grids';
import DynamicChartCard from '../components/DynamicChartCard';
import ChartFrame from '../components/charts/ChartFrame';
import ChartTemplatePicker from '../components/ChartTemplatePicker';
import { MTYPE_LABELS, type DashboardChartConfig, type DynamicChartConfig } from '../util/dynamicCharts';
import {
  saveLocalView,
  loadLocalView,
  clearLocalView,
  type SavedView,
} from '../util/savedView';
import { logError } from '../debug/debugLog';
import CinematicThemeSwitch from '../components/ui/cinematic-theme-switcher';
import { useThemeMode } from '../hooks/useThemeMode';
import { useSimulationTime } from '../hooks/useSimulationTime';
import { consumeChartIntent } from '../util/chartIntent';
import { LiquidGlassSurface } from '../components/liquid/LiquidGlass';
import AnimatedButton from '../components/ui/AnimatedButton';
import { RunProgressNotes } from '../components/OutageManagement';
import { useOutageManagement } from '../hooks/useOutageManagement';
import { CHART_TEMPLATES, getTemplate } from '../components/charts/chartTemplates';
import { SectionCard } from '../components/across/shared';
import AcrossScenarios from '../components/across/AcrossScenarios';
import DashboardSection from '../components/DashboardSection';
import { useWorkspaceScroll } from '../hooks/useWorkspaceScroll';
import DatabasePicker from '../components/DatabasePicker';
import DataQualityIndicator from '../components/DataQualityIndicator';
import NetworkMapOrb from '../components/ui/NetworkMapOrb';
import WorkspaceRail from '../components/WorkspaceRail';
import { PAGES, START_STATIONS, startHref, isWorkspaceId, workspaceDefinition, workspacesOf, type DashboardPageId, type WorkspaceId } from '../util/workspaces';
import EvaluationScopeBar from '../components/EvaluationScopeBar';
import { readParam, writeParam } from '../util/shareLink';
import { loadPageView, saveScroll } from '../util/pageView';
import { useScenarioSelection } from '../hooks/useScenarioSelection';
import { useTimeRange } from '../hooks/useTimeRange';
import CoffeeLoader from '../components/ui/CoffeeLoader';
import SectionToggle from '../components/ui/SectionToggle';
import { openSection } from '../util/across/acrossScenarios';
import { X } from 'lucide-react';

// Up to this many elements the equipment list is loaded whole and searched in the browser; a larger run is searched
// on the server, a page of SEARCH_PAGE matches at a time.
const COMPLETE_LIST_LIMIT = 2000;
const SEARCH_PAGE = 200;

/** Suspense fallback while a lazy chart chunk loads. Delegates to the shared loader. */
function ChartFallback({ height = 300 }: { height?: number }) {
  return <CoffeeLoader minHeight={height} label="Diagramm wird berechnet …" />;
}

function extractError(err: unknown): string {
  return loadError(err).message;
}

interface SelectedSeries {
  key: string;
  facilityName: string;
  facilityId: string;
  componentId: string;
  componentName: string;
  measurementType: string;
  grid?: string | null;
  nominalKv?: number | null;
  className?: string | null;
}

const APP_NAME = 'Multi-Source Intelligence Dashboard';

const CHART_HINTS = {
  timeseries: 'Complete simulation series of the selected measurements.',
  custom: 'Additional charts of the selected signals or of all scenarios, with selectable aggregation and limits.',
} as const;

/** Optional views. Only the summary is standard; these appear when the user adds them. */
const REMOVABLE_PANEL_LABELS: Record<string, string> = {
  timeseries: 'Time series overlay',
};

/** Optional views offered under the summary. */
const OFFERED_PANELS = Object.entries(REMOVABLE_PANEL_LABELS);

/** Small "x" button on an optional view's header; removes it again. */
function RemovePanelButton({ onRemove, label }: { onRemove: () => void; label: string }) {
  return (
    <button
      type="button"
      onClick={onRemove}
      aria-label={`Remove ${label}`}
      title={`Remove ${label}`}
      className="ml-2 rounded px-1.5 py-0.5 text-gray-500 transition-colors hover:bg-red-900/30 hover:text-red-400"
    >
      ✕
    </button>
  );
}

export default function DashboardPage({ page = 'evaluation', section, onOpenSection, onClose }: {
  page?: DashboardPageId;
  /** Show this one section as a window over the start page: no navigation rail, a title bar with a close button. */
  section?: WorkspaceId;
  onOpenSection?: (id: WorkspaceId) => void;
  onClose?: () => void;
}) {
  // The charts page comes back as it was left (e.g. from the network map).
  const [leftAs] = useState(() => (page === 'charts' ? loadPageView(window.location.pathname) : null));
  const [contextOpen, setContextOpen] = useCollapsible(true, 'dashboard:filters');
  const contextBodyId = useId();
  // Links to a workspace open its owning page.
  useEffect(() => {
    const view = readParam('view');
    const home = isWorkspaceId(view) ? workspaceDefinition(view).page : page;
    if (home !== page) window.location.replace(`${PAGES.find((p) => p.id === home)!.path}${window.location.search}`);
  }, [page]);
  const [workspace, setWorkspaceState] = useState<WorkspaceId>(() => {
    const value = readParam('view');
    const own = workspacesOf(page);
    return isWorkspaceId(value) && own.some((w) => w.id === value) ? value : own[0].id;
  });
  const [needsSources, setNeedsSources] = useState(page === 'charts');
  const tabScrollRef = useRef<HTMLDivElement>(null);
  const activateWorkspace = useCallback((next: WorkspaceId) => {
    if (next === 'charts') setNeedsSources(true);
    setWorkspaceState(next);
    // In a window the address names the open section; the scroll position must not drop it.
    if (!section) writeParam('view', next === workspacesOf(page)[0].id ? null : next);
  }, [page, section]);
  const setWorkspace = useWorkspaceScroll(tabScrollRef, workspace, activateWorkspace, leftAs?.scroll);
  // A section collapsed on an earlier visit still opens in its window.
  useEffect(() => { if (section) openSection(`workspace-${section}`); }, [section]);
  useEffect(() => {
    if (page !== 'charts') return;
    const leave = () => { if (tabScrollRef.current) saveScroll(window.location.pathname, tabScrollRef.current.scrollTop); };
    window.addEventListener('pagehide', leave);
    return () => window.removeEventListener('pagehide', leave);
  }, [page]);
  // Scenario choice and time range are only recorded in the address; subscribing keeps the links below current.
  useScenarioSelection();
  useTimeRange();
  // Links between the pages keep the chosen calculation (and, on the evaluation page, its scope).
  const pageQuery = (() => {
    const query = new URLSearchParams();
    for (const key of ['analysis', 'scenario', 'reference', 'comparisons', 'from', 'to', 'resolution', 'grid', 'kv', 'xgrid', 'xkv', 'xcase']) { const value = readParam(key); if (value) query.set(key, value); }
    const text = query.toString();
    return text ? `?${text}` : '';
  })();
  // The map also gets the section shown now, so its back link returns to it.
  const mapHref = (() => { const query = new URLSearchParams(pageQuery); query.set('view', workspace); return `/network?${query}`; })();
  // Restore the locally persisted view once on mount, so a reload (or recovery after a dropped
  // connection) is lossless.
  const initialView = useMemo(() => loadLocalView(), []);
  // Selection to restore from localStorage. The facility ->
  // component -> measurement cascade effects below reset their child selection
  // whenever the parent changes; without this they would wipe a restored
  // selection on the first pass. Honored once, then cleared.
  const restoreRef = useRef<{ fac: string | null; cmp: string | null; mt: string } | null>(
    initialView ? { fac: initialView.fac, cmp: initialView.cmp, mt: initialView.mt } : null,
  );
  const [facilities, setFacilities] = useState<Facility[]>([]);
  const [selectedFacilityId, setSelectedFacilityId] = useState<string | null>(initialView?.fac ?? null);
  const [components, setComponents] = useState<GridComponent[]>([]);
  // null: `components` is the complete list of the run. A number: the run is too large for that and `components` is
  // one page of server matches for the search text (componentQuery), of `componentTotal` in all.
  const [componentTotal, setComponentTotal] = useState<number | null>(null);
  const [componentQuery, setComponentQuery] = useState('');
  // The chosen element, kept when a new search page no longer contains it.
  const [pinnedComponent, setPinnedComponent] = useState<GridComponent | null>(null);
  const headerFilter = useGridFilter();
  // The custom charts evaluate what each chart selects: the network-wide grid and voltage-level filter of the
  // evaluation page does not apply there (it stays in the address for the way back). Excluded cases still do.
  const chartsFilter = useMemo(() => ({
    grid: null, kv: null, setGrid: () => {}, setKv: () => {},
    scope: { grids: [], kvs: [], cases: headerFilter.scope.cases },
    // A change made here (cases) leaves the grid and voltage-level exclusions of the evaluation page untouched.
    setScope: (next: typeof headerFilter.scope) => headerFilter.setScope({ ...headerFilter.scope, cases: next.cases }),
  }), [headerFilter]);
  const pageFilter = page === 'charts' ? chartsFilter : headerFilter;
  const grid = pageFilter.grid;
  const kv = pageFilter.kv;
  // The equipment dropdown offers only the equipment of the chosen grid.
  const gridComponents = useMemo(() => components.filter((c) => inGrid(c, grid) && atVoltage(c, kv)), [components, grid, kv]);
  const listedComponents = useMemo(
    () => (pinnedComponent && !gridComponents.some((c) => c.id === pinnedComponent.id) ? [pinnedComponent, ...gridComponents] : gridComponents),
    [gridComponents, pinnedComponent]);
  const [selectedComponentId, setSelectedComponentId] = useState<string | null>(initialView?.cmp ?? null);
  const [measurementTypes, setMeasurementTypes] = useState<MeasurementTypeInfo[]>([]);
  const [selectedMtype, setSelectedMtype] = useState<string>(initialView?.mt ?? '');

  const [selectedSeriesList, setSelectedSeriesList] = useState<SelectedSeries[]>(initialView?.series ?? []);
  const [timeseriesDataMap, setTimeseriesDataMap] = useState<Record<string, TimeseriesData>>({});

  // Error tracking
  const [facilitiesError, setFacilitiesError] = useState<string | null>(null);
  const [timeseriesErrors, setTimeseriesErrors] = useState<Record<string, string>>({});

  const [loading, setLoading] = useState(false);
  const [facilitiesLoading, setFacilitiesLoading] = useState(false);
  const [componentsLoading, setComponentsLoading] = useState(false);
  const [measurementTypesLoading, setMeasurementTypesLoading] = useState(false);
  const [timeseriesLoadingKeys, setTimeseriesLoadingKeys] = useState<Set<string>>(() => new Set());
  const [themeMode, setThemeMode] = useThemeMode();
  const simulation = useSimulationTime();
  const [resolutions, setResolutions] = useState<ResolutionInfo[]>([
    { minutes: 60, label: '1 hour' },
    { minutes: 240, label: '4 hours' },
    { minutes: 1440, label: '1 day' },
  ]);
  // The overview always shows raw, native-resolution data. Aggregation is a
  // deliberate, separate action: the user adds a dedicated aggregated chart
  // via the chart picker — it is never applied to the raw overview.
  const [refreshNonce, setRefreshNonce] = useState(0);
  // Generic generated-chart state. Replaces the former aggregation-only list:
  // each entry is a fully self-describing DashboardChartConfig rendered by a
  // DynamicChartCard.
  const [dynamicCharts, setDynamicCharts] = useState<DashboardChartConfig[]>(initialView?.charts ?? []);
  const [chartPickerOpen, setChartPickerOpen] = useState(false);

  // Optional views (time series overlay). None is shown by default; the user adds them
  // explicitly and removes them again.
  const [activePanels, setActivePanels] = useState<Set<string>>(
    () => new Set(initialView?.panels ?? []),
  );
  const hidePanel = useCallback((id: string) => {
    setActivePanels((prev) => {
      const next = new Set(prev);
      next.delete(id);
      return next;
    });
  }, []);
  const showPanel = useCallback((id: string) => {
    setActivePanels((prev) => new Set(prev).add(id));
  }, []);

  const moveChart = useCallback((id: string, before?: string, direction?: number) => {
    setDynamicCharts(previous => {
      const from=previous.findIndex(c=>c.id===id);
      const target=direction!==undefined?Math.max(0,Math.min(previous.length-1,from+direction)):previous.findIndex(c=>c.id===before);
      if(from<0||target<0||from===target)return previous;
      const next=[...previous];const [item]=next.splice(from,1);next.splice(target,0,item);return next;
    });
  }, []);
  const addDynamicChart = useCallback((templateId: string, config: DynamicChartConfig) => {
    setDynamicCharts((prev) => [
      ...prev,
      { id: `chart-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, templateId, config },
    ]);
  }, []);

  const removeDynamicChart = useCallback((id: string) => {
    setDynamicCharts((prev) => prev.filter((c) => c.id !== id));
  }, []);

  const clearAllDynamicCharts = useCallback(() => {
    setDynamicCharts((prev) => {
      if (prev.length === 0) return prev;
      const confirmed = window.confirm(
        `Really remove ${prev.length} chart${prev.length === 1 ? '' : 's'}? This cannot be undone.`,
      );
      return confirmed ? [] : prev;
    });
  }, []);

  const updateDynamicChartConfig = useCallback((id: string, config: DynamicChartConfig) => {
    setDynamicCharts((prev) => prev.map((chart) => (
      chart.id === id ? { ...chart, config } : chart
    )));
  }, []);

  // The current view as a serialisable snapshot.
  const currentView = useMemo<SavedView>(() => ({
    v: 1,
    fac: selectedFacilityId,
    cmp: selectedComponentId,
    mt: selectedMtype,
    series: selectedSeriesList,
    charts: dynamicCharts,
    panels: [...activePanels],
  }), [selectedFacilityId, selectedComponentId, selectedMtype, selectedSeriesList, dynamicCharts, activePanels]);

  // Persist the view locally so a reload (or recovery after a dropped
  // connection) restores it. localStorage has no length limit, so the view
  // can hold any number of charts. Debounced to avoid thrashing.
  useEffect(() => {
    const t = setTimeout(() => {
      // Persist any meaningful state — including a bare facility/component
      // selection — so a reload restores the picker, not just added charts.
      const hasContent = currentView.series.length > 0
        || currentView.charts.length > 0
        || !!currentView.fac
        || !!currentView.cmp
        || !!currentView.panels?.length;
      if (hasContent) {
        saveLocalView(currentView);
      } else {
        clearLocalView();
      }
    }, 400);
    return () => clearTimeout(t);
  }, [currentView]);

  // Track the previous component key so we can distinguish a component change
  // (clear stale data) from a date-range change (keep old data visible while
  // re-fetching — optimistic display).
  const timeseriesScopeByKeyRef = useRef<Record<string, string>>({});

  // null means the n-1 availability check has not completed yet.

  const { analysis } = useAnalysis();
  useEffect(()=>{
    if(page!=='charts')return;
    const token=readParam('chart_request'),intent=consumeChartIntent(token,analysis);
    if(intent){setDynamicCharts(old=>old.some(chart=>chart.id===intent.id)?old:[...old,intent]);writeParam('chart_request',null);}
  },[page,analysis]);
  const facilityRequest = useRef(0);
  const lastFacilityRefreshRef = useRef(0);
  const refreshFacilities = useCallback(() => {
    if (!needsSources) return;
    const request = ++facilityRequest.current;
    setFacilitiesLoading(true);
    return getFacilities(undefined, analysis)
      .then((data) => {
        if (request !== facilityRequest.current) return;
        setFacilities(data);
        setFacilitiesError(null);
        lastFacilityRefreshRef.current = Date.now();
      })
      .catch((err) => {
        if (request !== facilityRequest.current) return;
        const msg = extractError(err);
        setFacilities([]);
        setFacilitiesError(msg);
        logError('Dashboard', 'Scenarios could not be loaded', msg);
      })
      .finally(() => { if (request === facilityRequest.current) setFacilitiesLoading(false); });
  }, [analysis, needsSources]);

  useEffect(() => {
    refreshFacilities();
    // A request counter, not a DOM ref: bumping it on cleanup makes the pending answer stale.
    const requests = facilityRequest;
    return () => { requests.current++; };
  }, [refreshFacilities]);


  // Re-fetch facilities when the user returns to the tab — catches new
  // facilities added in another client. Throttled to once per 10 s.
  useEffect(() => {
    const onFocus = () => {
      if (Date.now() - lastFacilityRefreshRef.current < 10_000) return;
      refreshFacilities();
    };
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, [refreshFacilities]);

  useEffect(() => {
    if (!needsSources) return;
    getResolutions()
      .then((data) => { if (Array.isArray(data)) setResolutions(data); })
      .catch(() => { /* keep the hard-coded fallback */ });
  }, [needsSources]);

  // Auto-select first facility once facilities are loaded (helps UX and makes
  // it obvious data is present).
  // A run of another analysis is not offered: fall back to the first run of the chosen one.
  useEffect(() => {
    if (facilities.length > 0 && (!selectedFacilityId || !facilities.some((f) => f.id === selectedFacilityId))) {
      setSelectedFacilityId(facilities[0].id);
    }
  }, [facilities, selectedFacilityId]);

  // No dashboard date filter: every signal loads its complete simulation.
  const startIso = undefined;
  const endIso = undefined;

  useEffect(() => {
    if (!needsSources) return;
    if (!selectedFacilityId) {
      setComponents([]);
      setSelectedComponentId(null);
      setComponentsLoading(false);
      return;
    }
    let active = true;
    setComponentsLoading(true);
    // Keep a restored component (and its measurement) on the first pass after a
    // share/reload; only reset to defaults for a genuine facility change.
    const restoreCmp = restoreRef.current?.fac === selectedFacilityId
      ? restoreRef.current?.cmp ?? null
      : null;
    if (!restoreCmp) {
      setSelectedComponentId(null);
      setMeasurementTypes([]);
      setMeasurementTypesLoading(false);
      setSelectedMtype('');
    }
    searchComponents(selectedFacilityId, { limit: COMPLETE_LIST_LIMIT })
      .then(({ items: data, total }) => {
        if (!active) return;
        setComponents(data);
        setComponentTotal(total > data.length ? total : null);
        if (restoreCmp) {
          if (data.some((c) => c.id === restoreCmp)) {
            setSelectedComponentId(restoreCmp);
          } else {
            // Restored component no longer exists — drop the restore.
            setSelectedComponentId(null);
            restoreRef.current = null;
          }
        }
      })
      .catch((err) => {
        if (!active) return;
        setComponents([]);
        logError('Dashboard', 'Equipment could not be loaded', extractError(err));
      })
      .finally(() => { if (active) setComponentsLoading(false); });
    return () => { active = false; };
  }, [selectedFacilityId, needsSources]);

  useEffect(() => {
    if (!needsSources) return;
    if (!selectedComponentId) {
      setMeasurementTypes([]);
      setSelectedMtype('');
      setMeasurementTypesLoading(false);
      restoreRef.current = null;
      return;
    }
    let active = true;
    setMeasurementTypesLoading(true);
    // Keep a restored measurement on the first pass; otherwise default to first.
    const restoreMt = restoreRef.current?.cmp === selectedComponentId
      ? restoreRef.current?.mt ?? ''
      : '';
    if (!restoreMt) setSelectedMtype('');
    getMeasurementTypes(selectedComponentId)
      .then((data) => {
        if (!active) return;
        setMeasurementTypes(data);
        if (restoreMt && data.some((t) => t.type === restoreMt)) {
          setSelectedMtype(restoreMt);
        } else if (data.length > 0) {
          setSelectedMtype(data[0].type);
        }
        // Restore fully consumed once the measurement is resolved.
        restoreRef.current = null;
      })
      .catch((err) => {
        if (!active) return;
        setMeasurementTypes([]);
        logError('Dashboard', 'Measurements could not be loaded', extractError(err));
      })
      .finally(() => { if (active) setMeasurementTypesLoading(false); });
    return () => { active = false; };
  }, [selectedComponentId, needsSources]);

  // A large run: every change of the search text, grid or voltage level asks the server for the matching page.
  const serverSearch = componentTotal !== null;
  useEffect(() => {
    if (!serverSearch || !selectedFacilityId) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      searchComponents(selectedFacilityId, { q: componentQuery, grid, kv, limit: SEARCH_PAGE }, controller.signal)
        .then(({ items, total }) => { setComponents(items); setComponentTotal(total); })
        .catch(() => { /* aborted by a newer search, or kept the previous page */ });
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [serverSearch, componentQuery, grid, kv, selectedFacilityId]);

  useEffect(() => {
    const found = components.find((c) => c.id === selectedComponentId);
    if (found) setPinnedComponent(found);
    else if (!selectedComponentId) setPinnedComponent(null);
  }, [components, selectedComponentId]);

  // Choosing another grid drops an equipment selection that is not part of it (complete lists only: a search page
  // of a large run need not contain the chosen element).
  useEffect(() => {
    if (!needsSources || restoreRef.current?.cmp === selectedComponentId || componentsLoading || !selectedComponentId || componentTotal !== null) return;
    if (!gridComponents.some((c) => c.id === selectedComponentId)) setSelectedComponentId(null);
  }, [gridComponents, selectedComponentId, componentsLoading, componentTotal, needsSources]);

  const addSeries = useCallback(() => {
    if (!selectedComponentId || !selectedMtype || !selectedFacilityId) return;
    const comp = components.find((c) => c.id === selectedComponentId) ?? pinnedComponent ?? undefined;
    const fac = facilities.find((f) => f.id === selectedFacilityId);
    if (!comp || !fac) return;
    const key = `${selectedComponentId}-${selectedMtype}`;
    if (selectedSeriesList.some((s) => s.key === key)) return;
    setSelectedSeriesList((prev) => [
      ...prev,
      {
        key,
        facilityName: fac.name,
        facilityId: fac.id,
        componentId: selectedComponentId,
        componentName: comp.name,
        measurementType: selectedMtype,
        grid: comp.grid ?? null,
        nominalKv: comp.nominal_kv ?? null,
        className: comp.class_name ?? null,
      },
    ]);
  }, [selectedComponentId, selectedMtype, selectedFacilityId, components, pinnedComponent, facilities, selectedSeriesList]);

  // Views saved before plot-level filters did not carry equipment metadata. Enrich them from the
  // current component catalogue once it arrives, without changing their keys or source selection.
  useEffect(() => {
    if (components.length === 0) return;
    const byId = new Map(components.map((component) => [component.id, component]));
    setSelectedSeriesList((previous) => {
      let changed = false;
      const next = previous.map((series) => {
        const component = byId.get(series.componentId);
        if (!component || (series.grid !== undefined && series.nominalKv !== undefined && series.className !== undefined)) return series;
        changed = true;
        return {
          ...series,
          grid: component.grid ?? null,
          nominalKv: component.nominal_kv ?? null,
          className: component.class_name ?? null,
        };
      });
      return changed ? next : previous;
    });
  }, [components]);

  const removeSeries = useCallback((key: string) => {
    setSelectedSeriesList((prev) => prev.filter((s) => s.key !== key));
    setTimeseriesDataMap((prev) => { const next = { ...prev }; delete next[key]; return next; });
    setTimeseriesErrors((prev) => { const next = { ...prev }; delete next[key]; return next; });
    setTimeseriesLoadingKeys((prev) => { const next = new Set(prev); next.delete(key); return next; });
    delete timeseriesScopeByKeyRef.current[key];
  }, []);

  useEffect(() => {
    const selectedKeys = new Set(selectedSeriesList.map((s) => s.key));
    Object.keys(timeseriesScopeByKeyRef.current).forEach((key) => {
      if (!selectedKeys.has(key)) delete timeseriesScopeByKeyRef.current[key];
    });

    // Raw time-series reads can be large. They are only useful in the chart
    // workspace, so a restored view no longer starts them on the assessment.
    if (workspace !== 'charts' || !activePanels.has('timeseries')) {
      setTimeseriesLoadingKeys(new Set());
      setLoading(false);
      return;
    }

    if (selectedSeriesList.length === 0) {
      setTimeseriesDataMap({});
      setTimeseriesErrors({});
      setTimeseriesLoadingKeys(new Set());
      setLoading(false);
      timeseriesScopeByKeyRef.current = {};
      return;
    }

    setTimeseriesDataMap((prev) => {
      const next: Record<string, TimeseriesData> = {};
      selectedSeriesList.forEach((series) => {
        const data = prev[series.key];
        if (data) next[series.key] = data;
      });
      return next;
    });
    setTimeseriesErrors((prev) => {
      const next: Record<string, string> = {};
      selectedSeriesList.forEach((series) => {
        const error = prev[series.key];
        if (error) next[series.key] = error;
      });
      return next;
    });

    const scopeKey = `${startIso}|${endIso}|${refreshNonce}`;

    const seriesToFetch = selectedSeriesList.filter(
      (series) => timeseriesScopeByKeyRef.current[series.key] !== scopeKey,
    );

    if (seriesToFetch.length === 0) {
      setTimeseriesLoadingKeys(new Set());
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setTimeseriesLoadingKeys((prev) => {
      const next = new Set(prev);
      seriesToFetch.forEach((series) => next.add(series.key));
      return next;
    });
    setTimeseriesErrors((prev) => {
      const next = { ...prev };
      seriesToFetch.forEach((series) => delete next[series.key]);
      return next;
    });
    // Started at once: there is no date picker any more, so nothing has to settle first, and the server is on this PC.
    const timer = setTimeout(() => {
      // The overview is always raw (native resolution). No silent aggregation.
      // Four reads at a time: the database is a local file, and the results render progressively.
      const CONCURRENCY = 4;
      const queue = [...seriesToFetch];
      const runNext = async (): Promise<void> => {
        const s = queue.shift();
        if (!s || controller.signal.aborted) return;
        try {
          const data = await getTimeseries(
            s.componentId, s.measurementType, startIso, endIso, undefined, undefined, controller.signal,
          );
          if (controller.signal.aborted) return;
          timeseriesScopeByKeyRef.current[s.key] = scopeKey;
          setTimeseriesDataMap((prev) => ({ ...prev, [s.key]: data }));
          setTimeseriesErrors((prev) => {
            const next = { ...prev };
            delete next[s.key];
            return next;
          });
        } catch (err) {
          if (controller.signal.aborted) return;
          // Raw range too large: never auto-aggregate. Guide the user to
          // narrow the range or export, or add a dedicated aggregated chart.
          const msg =
            err instanceof RawRangeTooLargeError
              ? `Time range too large for raw data${err.estimatedPoints ? ` (~${err.estimatedPoints.toLocaleString()} points)` : ''}. Shorten the simulation or add an aggregated chart.`
              : extractError(err);
          setTimeseriesErrors((prev) => ({ ...prev, [s.key]: msg }));
        } finally {
          if (!controller.signal.aborted) {
            setTimeseriesLoadingKeys((prev) => {
              const next = new Set(prev);
              next.delete(s.key);
              return next;
            });
          }
        }
        return runNext();
      };
      Promise.all(
        Array.from({ length: Math.min(CONCURRENCY, queue.length) }, () => runNext())
      ).then(() => {
        if (controller.signal.aborted) return;
        setTimeseriesDataMap((prev) => {
          const next: Record<string, TimeseriesData> = {};
          selectedSeriesList.forEach((series) => {
            const data = prev[series.key];
            if (data) next[series.key] = data;
          });
          return next;
        });
        setTimeseriesErrors((prev) => {
          const next: Record<string, string> = {};
          selectedSeriesList.forEach((series) => {
            const error = prev[series.key];
            if (error) next[series.key] = error;
          });
          return next;
        });
        setLoading(false);
        setTimeseriesLoadingKeys((prev) => {
          const next = new Set(prev);
          seriesToFetch.forEach((series) => next.delete(series.key));
          return next;
        });
      });
    }, 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
      setTimeseriesLoadingKeys(new Set());
      setLoading(false);
    };
  }, [selectedSeriesList, startIso, endIso, refreshNonce, workspace, activePanels]);

  const seriesDataList = useMemo(
    () => selectedSeriesList.flatMap((s) => {
      const data = timeseriesDataMap[s.key];
      return data ? [{ ...data, component_name: `${s.facilityName} / ${s.componentName}` }] : [];
    }),
    [selectedSeriesList, timeseriesDataMap],
  );

  const timeseriesRefreshing = loading || timeseriesLoadingKeys.size > 0;
  const resultsChanged = useCallback(() => {
    clearCache(); refreshFacilities(); setRefreshNonce((n) => n + 1);
  }, [refreshFacilities]);
  // One poll of /outage-management feeds the progress notes (assessment) and the calculation context (scenarios).
  const outageOverview = useOutageManagement(resultsChanged);
  const progressNotes = useMemo(() => <RunProgressNotes {...outageOverview} />, [outageOverview]);

  // The signal selection (run → equipment → measurement → add). Shown on the charts page and inside the "Add chart"
  // dialog, so a chart that needs time series can get them without closing the dialog.
  const signalPicker = (
  <fieldset className="mb-3 rounded border border-gray-700 p-3">
    <legend className="px-1 text-sm font-semibold">Signals for individual charts</legend>
    <div className="flex flex-wrap items-start gap-3">
      <SearchableDropdown
        label="Simulation run"
        items={Array.isArray(facilities) ? facilities : []}
        idOf={(f) => f.id}
        labelOf={(f) => `${f.name}${f.project ? ` · ${f.project}` : ''}`}
        value={selectedFacilityId}
        onChange={setSelectedFacilityId}
        placeholder="Select a run"
        emptyHint="No calculated scenarios yet"
        loading={facilitiesLoading}
        loadingLabel="Loading runs"
        className="min-w-[200px]"
      />
      <SearchableDropdown
        label="Equipment"
        items={listedComponents}
        onQueryChange={componentTotal === null ? undefined : setComponentQuery}
        totalCount={componentTotal ?? undefined}
        idOf={(c) => c.id}
        labelOf={(c) => `${c.name}${c.class_name ? ` (${c.class_name})` : ''}${c.nominal_kv ? ` · ${c.nominal_kv} kV` : ''}`}
        searchOf={(c) => [c.name, c.id, c.class_name ?? '', c.nominal_kv ? `${c.nominal_kv} kV` : ''].join(' ')}
        value={selectedComponentId}
        onChange={setSelectedComponentId}
        placeholder="- Equipment - (name, ID, kV level)"
        emptyHint="No equipment"
        disabled={!selectedFacilityId}
        loading={componentsLoading}
        loadingLabel="Loading equipment"
        className="min-w-[240px]"
      />
      <SearchableDropdown
        label="Measurement"
        items={measurementTypes}
        idOf={(mt) => mt.type}
        labelOf={(mt) => `${MTYPE_LABELS[mt.type] || mt.type} (${mt.unit})`}
        value={selectedMtype || null}
        onChange={(v) => setSelectedMtype(v ?? '')}
        placeholder="- Measurement -"
        emptyHint="No measurements"
        disabled={!selectedComponentId}
        loading={measurementTypesLoading}
        loadingLabel="Loading measurements"
        className="min-w-[180px]"
      />
      <div className="flex flex-col">
        <span aria-hidden className="mb-1 block h-4 text-xs">&nbsp;</span>
        <AnimatedButton
          variant="primary"
          size="md"
          onClick={addSeries}
          disabled={!selectedComponentId || !selectedMtype}
          icon={<span aria-hidden>+</span>}
        >
          Add signal
        </AnimatedButton>
      </div>

    </div>

    {selectedSeriesList.length > 0 && (
      <div className="flex flex-wrap gap-1.5 mt-2 pt-2 border-t border-gray-700">
        {selectedSeriesList.map((s) => (
          <span
            key={s.key}
            className={`relative inline-flex items-center gap-1 overflow-hidden bg-gray-700 border text-xs text-gray-200 px-2 py-0.5 rounded-full ${
              timeseriesLoadingKeys.has(s.key) ? 'border-cyan-500/70' : 'border-gray-600'
            }`}
            aria-busy={timeseriesLoadingKeys.has(s.key)}
          >
            <span className="text-gray-400">{s.facilityName}/</span>
            {s.componentName} - {MTYPE_LABELS[s.measurementType]?.split(' ')[0] || s.measurementType}
            {timeseriesLoadingKeys.has(s.key) && (
              <span className="h-2.5 w-2.5 shrink-0 rounded-full border border-cyan-300/40 border-t-cyan-300 animate-spin" />
            )}
            <button onClick={() => removeSeries(s.key)} className="text-gray-400 hover:text-red-400 ml-0.5 font-bold">x</button>
            {timeseriesLoadingKeys.has(s.key) && (
              <span className="absolute inset-x-0 bottom-0 h-0.5 bg-gray-900/60">
                <span className="block h-full w-1/2 bg-gradient-to-r from-cyan-500 via-blue-400 to-cyan-500 animate-shimmer" />
              </span>
            )}
          </span>
        ))}
        <button
          type="button"
          onClick={() => {
            setSelectedSeriesList([]);
            setTimeseriesDataMap({});
            setTimeseriesErrors({});
            setTimeseriesLoadingKeys(new Set());
            timeseriesScopeByKeyRef.current = {};
          }}
          className="text-xs text-gray-500 hover:text-red-400 px-1"
        >
          Clear all
        </button>
      </div>
    )}
  </fieldset>
  );

  return (
    <GridFilterContext.Provider value={pageFilter}>
    <div className="grid-theme-scope dashboard-shell h-screen flex flex-col bg-[var(--grid-bg)] text-[var(--grid-text)] overflow-hidden">
      <header className="dashboard-topbar">
        <div className="dashboard-topbar__brand">
          {section && <h2 className="start-window__title">{START_STATIONS.find((station) => station.id === section)?.title}</h2>}
          {page === 'charts' && <a className="ab-chip" href={startHref(window.location.search)}>← Start</a>}
          {!section && <DatabasePicker refreshKey={refreshNonce} />}
          <DataQualityIndicator overview={outageOverview} page={page} search={pageQuery} onNavigate={onOpenSection ?? setWorkspace} />
          <h1 className="sr-only">{APP_NAME}</h1>
        </div>
        <div className="dashboard-topbar__actions">
          <SectionToggle className="ab-chip topbar-icon" />
          {/* Tools of the whole dashboard live on the start page; a window keeps only what acts on its section. */}
          {!section && <>
            <Bookmarks />
            <CompareDialog refreshKey={refreshNonce} />
            <ShareLink />
            <DatabaseGraphDialog refreshKey={refreshNonce} />
            <LimitsDialog />
            <CinematicThemeSwitch value={themeMode} onChange={setThemeMode} />
          </>}
          {onClose && <button type="button" className="ab-chip topbar-icon" onClick={onClose} aria-label="Fenster schließen" title="Schließen (Esc)"><X size={16} aria-hidden /></button>}
        </div>
      </header>


      <div className="dashboard-workbench">
        {!section && <WorkspaceRail page={page} value={workspace} onChange={setWorkspace} mapHref={mapHref} />}
        <main className="workspace-main">
          <section className="analysis-context-bar" aria-label={page === 'evaluation' ? 'What the evaluation covers' : 'Calculation'}>
            <button type="button" className="context-heading__toggle" aria-expanded={contextOpen} aria-controls={contextBodyId} onClick={() => setContextOpen(!contextOpen)}><span aria-hidden>⌄</span>Filter &amp; Berechnung</button>
            <div id={contextBodyId} hidden={!contextOpen}><Activity mode={contextOpen ? 'visible' : 'hidden'}>
            <div className="flex flex-wrap items-start gap-3">
              <AnalysisPicker refreshKey={refreshNonce} />
              <EvaluationScopeBar refreshKey={refreshNonce} networkFilters={page !== 'charts'} />
                <div className="flex flex-col">
                  <span aria-hidden className="mb-1 block h-4 text-xs">&nbsp;</span>
                  <button
                    type="button"
                    onClick={() => {
                      clearCache();
                      refreshFacilities();
                      setRefreshNonce((n) => n + 1);
                    }}
                    aria-label="Refresh analysis" title="Refresh analysis"
                    className={`flex h-10 w-10 items-center justify-center rounded border border-gray-600 bg-gray-700 text-sm text-gray-400 transition-colors hover:bg-gray-600 hover:text-white ${facilitiesLoading ? 'animate-pulse' : ''}`}
                  >
                    ↻
                  </button>
                </div>
            </div>            </Activity></div>
          </section>

          <div ref={tabScrollRef} className="relative flex-1 overflow-y-auto">
            <ValidationGate refreshKey={refreshNonce}>
            {page === 'evaluation' && (
              <AcrossScenarios page="evaluation" only={section} refreshKey={refreshNonce} progress={progressNotes}
                calculation={outageOverview} />
            )}
            {page === 'charts' && progressNotes}
            {page === 'charts' && <DashboardSection workspace="charts" lazy>
                <LiquidGlassSurface className="lp-studio-tools"><div><strong>Interactive Chart Studio</strong><p>Gespeicherte Ergebnisse · Diagramme anordnen, vergleichen und exportieren</p></div><label><input type="checkbox" checked={simulation.syncCharts} onChange={e=>simulation.setSyncCharts(e.target.checked)}/>UTC-Zeitachsen und Crosshair verbinden</label></LiquidGlassSurface>
                {needsSources && <section
                  className="charts-overlay"
                  aria-label="Time series charts"
                >
                  {signalPicker}
                  {facilitiesError && (
                    <div className="mx-4 mb-3 flex items-start gap-3 py-3 px-4 bg-red-900/20 rounded border border-red-800/40">
                      <span className="text-red-400 text-xl shrink-0">⚠</span>
                      <div>
                        <div className="text-sm text-red-300 font-medium">Scenarios could not be loaded</div>
                        <div className="text-xs text-red-400/80 mt-1 font-mono">{facilitiesError}</div>
                      </div>
                    </div>
                  )}

                  {/* Chart content */}
                  <div className="space-y-4 px-4 pb-16">
                    {activePanels.has('timeseries') && (
                    <SectionCard id="timeseries-panel" persistKey="timeseries-panel" title="Time series overlay" hint={CHART_HINTS.timeseries} actions={<RemovePanelButton onRemove={() => hidePanel('timeseries')} label={REMOVABLE_PANEL_LABELS.timeseries} />}>
                      <div id="timeseries-overview-panel">
                        <div className="flex items-center justify-between mb-2">
                          <div className="flex items-center">
                            {loading && <CoffeeLoader size="sm" label="Loading …" />}
                          </div>
                          <span className="text-xs text-gray-500">
                            {seriesDataList.reduce((sum, s) => sum + s.data.length, 0).toLocaleString()} points
                            <span className="ml-2 rounded-full bg-cyan-500/15 px-2 py-0.5 text-cyan-300">
                              ● Raw · native resolution
                            </span>
                            {Object.keys(timeseriesErrors).length > 0 && (
                              <span className="ml-2 text-red-400">
                                {Object.keys(timeseriesErrors).length} errors
                              </span>
                            )}
                          </span>
                        </div>
                        {timeseriesRefreshing && seriesDataList.length === 0 ? (
                          // First load: nothing to show yet.
                          <CoffeeLoader minHeight={400} label="Diagramm wird berechnet …" />
                        ) : (
                          // Refresh with data already present: keep the old chart
                          // visible under a thin progress bar for perceived speed,
                          // instead of blanking to a loader.
                          <div className="relative">
                            {timeseriesRefreshing && (
                              <div className="absolute inset-x-0 top-0 z-10 h-0.5 overflow-hidden">
                                <div className="h-full w-1/2 animate-shimmer bg-gradient-to-r from-cyan-500 via-blue-400 to-cyan-500" />
                              </div>
                            )}
                            <div className={timeseriesRefreshing ? 'opacity-60 transition-opacity' : 'transition-opacity'}>
                              <ErrorBoundary label="Time series chart">
                                <Suspense fallback={<ChartFallback height={400} />}>
                                  <TimeseriesChart seriesList={seriesDataList} exportBaseName="Time series overlay" />
                                </Suspense>
                              </ErrorBoundary>
                            </div>
                          </div>
                        )}
                        {Object.keys(timeseriesErrors).length > 0 && (
                          <div className="mt-3 space-y-1">
                            {Object.entries(timeseriesErrors).map(([key, msg]) => {
                              const s = selectedSeriesList.find((x) => x.key === key);
                              return (
                                <div key={key} className="flex items-start gap-2 py-1.5 px-3 bg-red-900/20 rounded border border-red-800/40 text-xs">
                                  <span className="text-red-400 shrink-0">⚠</span>
                                  <span className="text-red-300">{s ? `${s.componentName} – ${s.measurementType}` : key}:</span>
                                  <span className="text-red-400/80 font-mono">{msg}</span>
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    </SectionCard>
                    )}

                    {OFFERED_PANELS.some(([id]) => !activePanels.has(id)) && (
                      <div className="flex flex-wrap items-center gap-2 text-xs text-gray-500">
                        <span>Add more views:</span>
                        {OFFERED_PANELS.filter(([id]) => !activePanels.has(id)).map(([id, label]) => (
                          <button
                            key={id}
                            type="button"
                            onClick={() => showPanel(id)}
                            className="rounded-full border border-gray-600 px-2.5 py-0.5 transition-colors hover:border-cyan-500 hover:text-cyan-300"
                          >
                            + {label}
                          </button>
                        ))}
                      </div>
                    )}

                    <SectionCard id="custom-charts-panel" persistKey="custom-charts-panel" className="custom-charts-panel" title="Added charts" hint={CHART_HINTS.custom} actions={dynamicCharts.length > 0 ? (
                      <button type="button" onClick={clearAllDynamicCharts} className="text-xs text-gray-400 transition-colors hover:text-red-400">Delete all charts</button>
                    ) : undefined}>
                      {dynamicCharts.length > 0 && (
                        <div className="custom-chart-layout">
                          {dynamicCharts.map((chart) => (
                            <ChartFrame key={chart.id} chart={chart} onMove={moveChart} resizableHeight={!!getTemplate(chart.templateId)?.analytical} onResize={size=>updateDynamicChartConfig(chart.id,{...chart.config,...size})}>
                            <DynamicChartCard
                              key={chart.id}
                              instance={chart}
                              availableSeries={selectedSeriesList}
                              dataMap={timeseriesDataMap}
                              startIso={startIso}
                              endIso={endIso}
                              onRemove={removeDynamicChart}
                              onUpdateConfig={updateDynamicChartConfig}
                              resolutions={resolutions}
                            />
                            </ChartFrame>
                          ))}
                        </div>
                      )}

                      <button
                        type="button"
                        onClick={() => setChartPickerOpen(true)}
                        className="add-chart-empty-card"
                        aria-label="Add chart"
                      >
                        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <circle cx="12" cy="12" r="9" />
                          <path d="M12 8v8M8 12h8" />
                        </svg>
                        <span className="text-sm font-semibold">Add chart</span>
                        <span className="text-xs opacity-60">{CHART_TEMPLATES.length} chart templates in {new Set(CHART_TEMPLATES.map((t) => t.category)).size} categories</span>
                      </button>

                    </SectionCard>
                  </div>
                </section>}
            </DashboardSection>}


            </ValidationGate>
          </div>
        </main>
      </div>
    </div>
    {!section && <div className="map-entry"><NetworkMapOrb href={mapHref} /></div>}
    <ChartTemplatePicker
      open={chartPickerOpen}
      onClose={() => setChartPickerOpen(false)}
      availableSeries={selectedSeriesList}
      resolutions={resolutions}
      startIso={startIso}
      endIso={endIso}
      onGenerate={addDynamicChart}
      signalPicker={signalPicker}
    />
    </GridFilterContext.Provider>
  );
}
