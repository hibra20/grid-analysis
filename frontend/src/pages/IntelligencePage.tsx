import {
  lazy,
  Suspense,
  useCallback,
  useDeferredValue,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type MouseEvent,
} from "react";
import {
  Activity,
  ArrowDownWideNarrow,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Download,
  Filter,
  Grid2X2,
  Maximize2,
  Minimize2,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import WorkspaceRail from "../components/WorkspaceRail";
import AnalysisPicker from "../components/AnalysisPicker";
import DatabasePicker from "../components/DatabasePicker";
import EvaluationScopeBar from "../components/EvaluationScopeBar";
import { ValidationGate } from "../components/ValidationDetails";
import {
  LiquidGlassButton,
  LiquidGlassSurface,
  LiquidGlassToolbar,
} from "../components/liquid/LiquidGlass";
import { useAcrossData } from "../hooks/useAcrossData";
import { useAnalysis } from "../hooks/useAnalysis";
import { useDataValidation } from "../hooks/useDataValidation";
import { useScenarioSelection } from "../hooks/useScenarioSelection";
import { useSimulationTime } from "../hooks/useSimulationTime";
import { useThemeMode } from "../hooks/useThemeMode";
import { useVirtualRows } from "../hooks/useVirtualRows";
import { useGridFilter } from "../hooks/useGridFilter";
import { useTimeRange } from "../hooks/useTimeRange";
import { scopeParams } from "../util/grids";
import {
  INTELLIGENCE_LAYERS,
  criticalEntries,
  intelligenceCell,
  intelligenceLayer,
  intelligenceRows,
  type CriticalEntry,
  type Economics,
  type IntelligenceLayer,
  type IntelligenceRow,
} from "../util/scenarioIntelligence";
import { LOADING_BANDS } from "../config/loadingBands";
import { activeCriteria } from "../config/criteria";
import type { AcrossScenario } from "../util/acrossScenarios";
import { downloadText, toCsv } from "../util/csv";
import { chartIntentHref } from "../util/chartIntent";
import api from "../api/client";
import CoffeeLoader from "../components/ui/CoffeeLoader";
const EquipmentInspector = lazy(
  () => import("../components/intelligence/EquipmentInspector"),
);

interface MatrixView {
  complete: boolean;
  layer: IntelligenceLayer;
  query: string;
  type: string;
  group: string;
  sort: string;
  onlyCritical: boolean;
  zoom: number;
  selected: string[];
  inspected: { row: string; scenario: string } | null;
  scenarios: string[] | null;
  scrollTop: number;
  scrollLeft: number;
}
const defaultView: MatrixView = {
  complete: false,
  layer: "loading",
  query: "",
  type: "all",
  group: "none",
  sort: "critical",
  onlyCritical: false,
  zoom: 100,
  selected: [],
  inspected: null,
  scenarios: null,
  scrollTop: 0,
  scrollLeft: 0,
};
function loadView(key: string): MatrixView {
  try {
    const saved = JSON.parse(
      sessionStorage.getItem(key) ?? "null",
    ) as Partial<MatrixView> | null;
    if (!saved) return { ...defaultView };
    return {
      ...defaultView,
      complete: saved.complete === true,
      layer: INTELLIGENCE_LAYERS.some((l) => l.id === saved.layer)
        ? saved.layer!
        : "loading",
      query: typeof saved.query === "string" ? saved.query : "",
      type: typeof saved.type === "string" ? saved.type : "all",
      group: ["none", "grid", "kv", "type"].includes(saved.group ?? "")
        ? saved.group!
        : "none",
      sort: saved.sort === "name" ? "name" : "critical",
      onlyCritical: saved.onlyCritical === true,
      zoom:
        typeof saved.zoom === "number"
          ? Math.max(70, Math.min(160, saved.zoom))
          : 100,
      selected: Array.isArray(saved.selected)
        ? saved.selected.filter((v) => typeof v === "string").slice(0, 256)
        : [],
      inspected:
        saved.inspected &&
        typeof saved.inspected.row === "string" &&
        typeof saved.inspected.scenario === "string"
          ? saved.inspected
          : null,
      scenarios: Array.isArray(saved.scenarios)
        ? saved.scenarios.filter((v) => typeof v === "string")
        : null,
      scrollTop: Number.isFinite(saved.scrollTop)
        ? Math.max(0, saved.scrollTop!)
        : 0,
      scrollLeft: Number.isFinite(saved.scrollLeft)
        ? Math.max(0, saved.scrollLeft!)
        : 0,
    };
  } catch {
    return { ...defaultView };
  }
}
const cellKey = (row: string, scenario: string) =>
  JSON.stringify([row, scenario]);

export default function IntelligencePage() {
  useThemeMode();
  const [revision, setRevision] = useState(0),
    { analysis } = useAnalysis(),
    validation = useDataValidation();
  return (
    <div className="grid-theme-scope across-scope lp-shell">
      <a className="lp-skip" href="#scenario-intelligence">
        Zum Analyseinhalt
      </a>
      <WorkspaceRail page="intelligence" value="intelligence" />
      <main className="lp-shell__main" id="scenario-intelligence">
        <header className="lp-page-head">
          <div>
            <span className="lp-eyebrow">
              <Grid2X2 size={13} />
              Liquid Precision / Analyse
            </span>
            <h1>Scenario Intelligence</h1>
            <p>Zusammenhänge erkennen. Kritische Ergebnisse nachvollziehen.</p>
          </div>
          <div className="lp-page-head__actions">
            <DatabasePicker refreshKey={revision} />
            <AnalysisPicker refreshKey={revision} />
            <LiquidGlassButton
              aria-label="Ergebnisse aktualisieren"
              onClick={() => {
                setRevision((v) => v + 1);
                validation.refresh();
              }}
            >
              <Activity size={16} />
            </LiquidGlassButton>
          </div>
        </header>
        <LiquidGlassSurface className="lp-context">
          <EvaluationScopeBar refreshKey={revision} />
          <span>Gespeicherte Simulation · keine Live-Netzüberwachung</span>
        </LiquidGlassSurface>
        <ValidationGate refreshKey={revision}>
          <IntelligenceWorkspace
            key={`${analysis}|${validation.report?.analysis}|${validation.report?.source}`}
            revision={revision}
          />
        </ValidationGate>
      </main>
    </div>
  );
}

function IntelligenceWorkspace({ revision }: { revision: number }) {
  const { analysis } = useAnalysis(),
    validation = useDataValidation(),
    selection = useScenarioSelection(),
    simulation = useSimulationTime();
  const header = useGridFilter(),
    range = useTimeRange();
  const storageKey = `gridlens-intelligence:${validation.report?.source}|${validation.report?.analysis ?? analysis}`;
  const [initial] = useState(() => loadView(storageKey));
  const [view, setView] = useState(initial),
    [notice, setNotice] = useState(""),
    [navigator, setNavigator] = useState(false);
  const load = useAcrossData(revision, {
    full: view.complete,
    scenarioIds: view.scenarios ?? selection.comparisons,
  });
  const [focus, setFocus] = useState(false);
  useEffect(() => {
    if (!focus) return;
    const close = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") setFocus(false);
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [focus]);
  const [economics, setEconomics] = useState<{
      key: string;
      data: Economics;
    } | null>(null),
    [economicError, setEconomicError] = useState("");
  const deferredQuery = useDeferredValue(view.query);
  const scroll = useRef<HTMLDivElement>(null),
    positions = useRef({ top: initial.scrollTop, left: initial.scrollLeft }),
    latest = useRef(view),
    restored = useRef(false);
  const [columns, setColumns] = useState({ start: 0, end: 12 });
  const [headerWidth, setHeaderWidth] = useState(() =>
    window.innerWidth <= 760 ? 164 : 244,
  );
  useEffect(() => {
    const media = window.matchMedia("(max-width:760px)"),
      update = () => setHeaderWidth(media.matches ? 164 : 244);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  const [hover, setHover] = useState<{
    entry: CriticalEntry;
    x: number;
    y: number;
  } | null>(null);
  const meta = intelligenceLayer(view.layer),
    width = (104 * view.zoom) / 100;
  const allScenarios = load.scenarios;
  const scenarios = useMemo(() => {
    const ids = view.scenarios ?? selection.comparisons;
    return ids === null
      ? allScenarios
      : allScenarios.filter((s) => ids.includes(s.id));
  }, [allScenarios, view.scenarios, selection.comparisons]);
  const allRows = useMemo(
    () => (load.data ? intelligenceRows(load.data, view.layer) : []),
    [load.data, view.layer],
  );
  const allCritical = useMemo(
    () => criticalEntries(allRows, scenarios, view.layer),
    [allRows, scenarios, view.layer],
  );
  const ranking = useMemo(() => {
    const map = new Map<string, number>();
    for (const e of allCritical)
      map.set(
        e.row.id,
        Math.max(map.get(e.row.id) ?? 0, e.cell.excess ?? e.cell.value ?? 0),
      );
    return map;
  }, [allCritical]);
  const rows = useMemo(() => {
    const query = deferredQuery.trim().toLocaleLowerCase("de");
    const result = allRows.filter(
      (row) =>
        (view.type === "all" || row.type === view.type) &&
        (!query ||
          `${row.name} ${row.grid} ${row.kv ?? ""}`
            .toLocaleLowerCase("de")
            .includes(query)) &&
        (!view.onlyCritical || ranking.has(row.id)),
    );
    const group = (row: IntelligenceRow) =>
      view.group === "grid"
        ? row.grid
        : view.group === "kv"
          ? String(row.kv ?? "Unbekannt")
          : view.group === "type"
            ? row.type
            : "";
    result.sort(
      (a, b) =>
        (a.bus?.unit ?? "").localeCompare(b.bus?.unit ?? "") ||
        group(a).localeCompare(group(b), "de", { numeric: true }) ||
        (view.sort === "critical"
          ? (ranking.get(b.id) ?? -1) - (ranking.get(a.id) ?? -1)
          : 0) ||
        a.name.localeCompare(b.name, "de", { numeric: true }),
    );
    return result;
  }, [
    allRows,
    deferredQuery,
    view.type,
    view.onlyCritical,
    view.group,
    view.sort,
    ranking,
  ]);
  const rowSet = useMemo(() => new Set(rows.map((row) => row.id)), [rows]);
  const critical = useMemo(
    () => allCritical.filter((e) => rowSet.has(e.row.id)),
    [allCritical, rowSet],
  );
  const types = useMemo(
    () => [...new Set(allRows.map((row) => row.type))],
    [allRows],
  );
  const rowById = useMemo(
    () => new Map(allRows.map((row) => [row.id, row])),
    [allRows],
  );
  const scenarioById = useMemo(
    () => new Map(allScenarios.map((scenario) => [scenario.id, scenario])),
    [allScenarios],
  );
  const selected = useMemo(() => new Set(view.selected), [view.selected]);
  const rowKeys = useMemo(() => rows.map((row) => row.id), [rows]);
  const { bodyRef, start, end, padTop, padBottom } = useVirtualRows(
    rowKeys,
    54,
  );
  const scenariosKey = scenarios.map((s) => s.id).join("|");
  const economicsParams = useMemo(
    () => ({
      analysis,
      grid: header.grid,
      kv: header.kv,
      ...scopeParams(header.scope),
      start: range.from,
      end: range.to,
    }),
    [analysis, header.grid, header.kv, header.scope, range],
  );
  const economicsKey = JSON.stringify([economicsParams, revision]);
  useEffect(() => {
    if (view.layer !== "cost" && view.layer !== "energy") return;
    const controller = new AbortController();
    setEconomicError("");
    api
      .get<Economics>("/redispatch/comparison", {
        params: economicsParams,
        signal: controller.signal,
      })
      .then(({ data }) => {
        if (!controller.signal.aborted)
          setEconomics({ key: economicsKey, data });
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setEconomicError("Redispatch-Daten konnten nicht gelesen werden.");
      });
    return () => controller.abort();
  }, [economicsKey, economicsParams, view.layer]);
  const economicData = economics?.key === economicsKey ? economics.data : null;
  useEffect(() => {
    latest.current = view;
    try {
      sessionStorage.setItem(
        storageKey,
        JSON.stringify({
          ...view,
          scrollTop: positions.current.top,
          scrollLeft: positions.current.left,
        }),
      );
    } catch {
      /* session only */
    }
  }, [view, storageKey]);
  useEffect(() => {
    const save = () => {
      try {
        sessionStorage.setItem(
          storageKey,
          JSON.stringify({
            ...latest.current,
            scrollTop: positions.current.top,
            scrollLeft: positions.current.left,
          }),
        );
      } catch {
        /* session only */
      }
    };
    window.addEventListener("pagehide", save);
    return () => {
      save();
      window.removeEventListener("pagehide", save);
    };
  }, [storageKey]);
  useLayoutEffect(() => {
    const node = scroll.current;
    if (!node) return;
    const update = () => {
      positions.current = { top: node.scrollTop, left: node.scrollLeft };
      const start = Math.max(
          0,
          Math.floor((node.scrollLeft - headerWidth) / width) - 2,
        ),
        end = Math.min(
          scenarios.length,
          Math.ceil(
            (node.scrollLeft + node.clientWidth - headerWidth) / width,
          ) + 2,
        );
      setColumns((old) =>
        old.start === start && old.end === end ? old : { start, end },
      );
      setHover(null);
    };
    if (load.settled && !restored.current) {
      restored.current = true;
      node.scrollTop = initial.scrollTop;
      node.scrollLeft = initial.scrollLeft;
    }
    let frame = 0;
    const schedule = () => {
      if (!frame)
        frame = requestAnimationFrame(() => {
          frame = 0;
          update();
        });
    };
    const observer = new ResizeObserver(schedule);
    observer.observe(node);
    node.addEventListener("scroll", schedule, { passive: true });
    update();
    return () => {
      observer.disconnect();
      node.removeEventListener("scroll", schedule);
      cancelAnimationFrame(frame);
    };
  }, [
    width,
    headerWidth,
    scenarios.length,
    scenariosKey,
    load.settled,
    initial.scrollLeft,
    initial.scrollTop,
  ]);
  const inspectedRow = view.inspected ? rowById.get(view.inspected.row) : null,
    inspectedScenario = view.inspected
      ? scenarioById.get(view.inspected.scenario)
      : null;
  const inspected =
    inspectedRow && inspectedScenario
      ? {
          row: inspectedRow,
          scenario: inspectedScenario,
          cell: intelligenceCell(
            inspectedRow,
            inspectedScenario,
            view.layer,
            selection.reference,
            economicData,
          ),
        }
      : null;
  const pick = useCallback(
    (row: IntelligenceRow, scenario: AcrossScenario, add = false) => {
      const key = cellKey(row.id, scenario.id);
      setHover(null);
      selection.setScenario(scenario.id);
      setView((old) => {
        const cells = new Set(add ? old.selected : []);
        if (add && cells.has(key)) cells.delete(key);
        else if (cells.size < 256) cells.add(key);
        return {
          ...old,
          selected: [...cells],
          inspected: { row: row.id, scenario: scenario.id },
        };
      });
    },
    [selection],
  );
  function keyboard(
    event: KeyboardEvent<HTMLButtonElement>,
    rowIndex: number,
    columnIndex: number,
  ) {
    const delta =
      event.key === "ArrowRight"
        ? [0, 1]
        : event.key === "ArrowLeft"
          ? [0, -1]
          : event.key === "ArrowDown"
            ? [1, 0]
            : event.key === "ArrowUp"
              ? [-1, 0]
              : null;
    if (!delta) return;
    event.preventDefault();
    const r = Math.max(0, Math.min(rows.length - 1, rowIndex + delta[0])),
      c = Math.max(0, Math.min(scenarios.length - 1, columnIndex + delta[1]));
    if (event.shiftKey) pick(rows[r], scenarios[c], true);
    const node = scroll.current;
    if (!node) return;
    node.scrollTop = Math.max(0, r * 54 - node.clientHeight / 2);
    node.scrollLeft = Math.max(
      0,
      c * width - node.clientWidth / 2 + headerWidth,
    );
    requestAnimationFrame(() =>
      requestAnimationFrame(() =>
        node
          .querySelector<HTMLElement>(
            `[data-matrix-r="${r}"][data-matrix-c="${c}"]`,
          )
          ?.focus({ preventScroll: true }),
      ),
    );
  }
  function charts() {
    const entries = view.selected.flatMap((key) => {
      try {
        const [row, scenario] = JSON.parse(key) as [string, string];
        return rowById.get(row)?.summary
          ? []
          : rowById.has(row) && scenarioById.has(scenario)
            ? [{ row, scenario }]
            : [];
      } catch {
        return [];
      }
    });
    if (!entries.length) {
      setNotice("Zuerst Betriebsmittelzellen auswählen.");
      return;
    }
    const elements = [...new Set(entries.map((e) => e.row))],
      ids = [...new Set(entries.map((e) => e.scenario))];
    if (elements.length > 64 || ids.length > 64) {
      setNotice(
        "Chart Studio übernimmt höchstens 64 Betriebsmittel und 64 Szenarien je Auswahl. Bitte Auswahl eingrenzen.",
      );
      return;
    }
    const href = chartIntentHref(
      window.location.search,
      analysis,
      elements,
      ids,
      view.layer.startsWith("voltage") ? "voltage" : "loading",
    );
    if (href) window.location.assign(href);
    else setNotice("Die Auswahl konnte nicht lokal gespeichert werden.");
  }
  function exportCsv() {
    if (rows.length * scenarios.length > 250000) {
      setNotice(
        "Der Browserexport ist auf 250.000 Matrixzellen begrenzt. Bitte Betriebsmittel oder Szenarien filtern.",
      );
      return;
    }
    downloadText(
      "gridlens-scenario-intelligence.csv",
      toCsv(
        [
          "Betriebsmittel-ID",
          "Betriebsmittel",
          "Netzgebiet",
          "kV",
          "Szenario-ID",
          "Szenario",
          "Analyseebene",
          "Wert",
          "Einheit",
          "Referenz",
          "Einheit Referenz",
          "Status",
          "Qualität eingeschränkt",
          "Geplante Freischaltung",
          "Begründung",
        ],
        rows.flatMap((row) =>
          scenarios.map((scenario) => {
            const cell = intelligenceCell(
              row,
              scenario,
              view.layer,
              selection.reference,
              economicData,
            );
            return [
              row.id,
              row.name,
              row.grid,
              row.kv,
              scenario.id,
              scenario.name,
              meta.label,
              cell.raw ?? cell.value,
              cell.unit,
              cell.reference,
              cell.referenceUnit,
              cell.tone,
              cell.partial,
              cell.planned,
              cell.reason,
            ];
          }),
        ),
      ),
    );
  }
  const slice = scenarios.slice(columns.start, columns.end),
    padColumns =
      1 +
      slice.length +
      (columns.start > 0 ? 1 : 0) +
      (columns.end < scenarios.length ? 1 : 0);
  const groupLabel = (row: IntelligenceRow) =>
    view.group === "grid"
      ? row.grid || "Ohne Netzgebiet"
      : view.group === "kv"
        ? row.kv === null
          ? "Spannungsebene unbekannt"
          : `${row.kv} kV`
        : view.group === "type"
          ? row.type
          : null;
  return (
    <>
      <section
        className={`lp-intelligence${focus ? " lp-intelligence--focus" : ""}`}
        aria-label="Interaktive Szenario-Matrix"
      >
        <div className="lp-analysis-heading">
          <div>
            <span className="lp-eyebrow">Szenario × Betriebsmittel</span>
            <h2>Das Netz im Vergleich.</h2>
          </div>
          <div className="lp-analysis-meta">
            <span>
              <b>{rows.length.toLocaleString("de")}</b>{" "}
              {meta.scope === "scenario"
                ? "Analysezeilen"
                : "gelistete Betriebsmittel"}
            </span>
            <i />
            <span>
              <b>{scenarios.length}</b> Szenarien
            </span>
            <i />
            <span>
              Grenzwerte · {activeCriteria()?.current.name ?? "aktives Profil"}
            </span>
          </div>
        </div>
        <LiquidGlassToolbar
          className="lp-matrix-tools"
          aria-label="Matrixsteuerung"
        >
          <label>
            <SlidersHorizontal size={15} />
            <select
              aria-label="Analyseebene"
              value={view.layer}
              onChange={(e) =>
                setView((old) => ({
                  ...old,
                  layer: e.target.value as IntelligenceLayer,
                  type: "all",
                  onlyCritical: false,
                  inspected: null,
                }))
              }
            >
              {INTELLIGENCE_LAYERS.map((layer) => (
                <option key={layer.id} value={layer.id}>
                  {layer.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            <Search size={15} />
            <input
              type="search"
              aria-label="Betriebsmittel filtern"
              placeholder="Betriebsmittel, Netzgebiet …"
              value={view.query}
              onChange={(e) =>
                setView((old) => ({ ...old, query: e.target.value }))
              }
            />
          </label>
          <label>
            <Filter size={14} />
            <select
              aria-label="Betriebsmitteltyp"
              value={view.type}
              onChange={(e) =>
                setView((old) => ({ ...old, type: e.target.value }))
              }
            >
              <option value="all">Alle Typen</option>
              {types.map((type) => (
                <option key={type}>{type}</option>
              ))}
            </select>
          </label>
          <details className="lp-scenario-picker">
            <summary>{scenarios.length} Szenarien</summary>
            <LiquidGlassSurface>
              <div>
                <LiquidGlassButton
                  onClick={() =>
                    setView((old) => ({ ...old, scenarios: null }))
                  }
                >
                  Alle
                </LiquidGlassButton>
                <LiquidGlassButton
                  onClick={() => setView((old) => ({ ...old, scenarios: [] }))}
                >
                  Keine
                </LiquidGlassButton>
              </div>
              {allScenarios.map((scenario, index) => (
                <label key={scenario.id}>
                  <input
                    type="checkbox"
                    checked={scenarios.some((s) => s.id === scenario.id)}
                    onChange={(e) => {
                      const set = new Set(scenarios.map((s) => s.id));
                      if (e.target.checked) set.add(scenario.id);
                      else set.delete(scenario.id);
                      setView((old) => ({ ...old, scenarios: [...set] }));
                    }}
                  />
                  <span>
                    S{String(index + 1).padStart(2, "0")} · {scenario.name}
                  </span>
                </label>
              ))}
            </LiquidGlassSurface>
          </details>
          <LiquidGlassButton
            aria-label={
              focus ? "Matrix-Fokusmodus schließen" : "Matrix im Fokusmodus"
            }
            aria-pressed={focus}
            onClick={() => setFocus((old) => !old)}
          >
            {focus ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
          </LiquidGlassButton>
          <LiquidGlassButton
            onClick={exportCsv}
            disabled={!rows.length || !scenarios.length}
            title="Gefilterte Matrix mit Status und Metadaten exportieren"
          >
            <Download size={15} />
            CSV
          </LiquidGlassButton>
        </LiquidGlassToolbar>
        <div className="lp-matrix-options">
          <label>
            Gruppieren{" "}
            <select
              aria-label="Matrixgruppierung"
              value={view.group}
              onChange={(e) =>
                setView((old) => ({ ...old, group: e.target.value }))
              }
            >
              <option value="none">Ohne Gruppierung</option>
              <option value="grid">Netzgebiet</option>
              <option value="kv">Spannungsebene</option>
              <option value="type">Betriebsmitteltyp</option>
            </select>
          </label>
          <label>
            <ArrowDownWideNarrow size={13} />
            <select
              aria-label="Matrixsortierung"
              value={view.sort}
              onChange={(e) =>
                setView((old) => ({ ...old, sort: e.target.value }))
              }
            >
              <option value="critical">Grenzübertritt, dann Name</option>
              <option value="name">Name</option>
            </select>
          </label>
          <label>
            Vergleich{" "}
            <select
              aria-label="Referenzszenario der Matrix"
              value={selection.reference ?? ""}
              onChange={(e) => selection.setReference(e.target.value || null)}
            >
              <option value="">Verknüpfte REF</option>
              {allScenarios
                .filter((s) => s.qds !== false)
                .map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} · Fensterextremum
                  </option>
                ))}
            </select>
          </label>
          {meta.scope === "equipment" && (
            <label>
              <input
                type="checkbox"
                checked={view.onlyCritical}
                onChange={(e) =>
                  setView((old) => ({ ...old, onlyCritical: e.target.checked }))
                }
              />
              Nur Grenzverletzungen
            </label>
          )}
          <label>
            <input
              type="checkbox"
              checked={view.complete}
              onChange={(e) =>
                setView((old) => ({ ...old, complete: e.target.checked }))
              }
            />
            Gesamter Bestand
          </label>
          <label className="lp-matrix-zoom">
            Zoom{" "}
            <input
              type="range"
              min={70}
              max={160}
              step={10}
              aria-label="Matrixzoom"
              value={view.zoom}
              onChange={(e) =>
                setView((old) => ({ ...old, zoom: Number(e.target.value) }))
              }
            />
            <span>{view.zoom}%</span>
          </label>
        </div>
        <p className="lp-matrix-context">
          {meta.note}{" "}
          {selection.reference && view.layer === "delta"
            ? "Aktiv: Differenz von Fenstermaxima zum ausgewählten Vergleichsfall."
            : ""}
        </p>
        {load.data?.listing && (
          <p className="lp-matrix-warning">
            Große Analyse: {load.data.listing.listed_lines} /{" "}
            {load.data.listing.lines} Zweige und{" "}
            {load.data.listing.listed_buses} / {load.data.listing.buses}{" "}
            Sammelschienen aus der Relevanzauswahl vor Ansichtsfiltern. Nicht
            gelistete Ergebnisse sind nicht als unkritisch bewertet.{" "}
            {view.complete ? (
              "Vollständige Überblickswerte werden seitenweise gelesen."
            ) : (
              <button
                onClick={() => setView((old) => ({ ...old, complete: true }))}
              >
                Gesamten Bestand seitenweise laden
              </button>
            )}
          </p>
        )}
        {load.error && (
          <p role="alert" className="lp-matrix-warning">
            {load.error}
          </p>
        )}
        {economicError && <p role="alert">{economicError}</p>}
        {load.loading && (
          <p className="lp-matrix-progress" role="status">
            {load.shown} / {load.total} QDS-Szenarien gelesen
            {load.shown ? " · Teilbestand" : ""} …
          </p>
        )}
        <div
          ref={scroll}
          className="lp-matrix-scroll"
          tabIndex={0}
          aria-label="Matrix mit fixierten Überschriften; Pfeiltasten in den Zellen zur Navigation"
          style={
            {
              "--lp-col-width": `${width}px`,
              "--lp-row-width": `${headerWidth}px`,
            } as CSSProperties
          }
        >
          {!load.data && !load.settled ? (
            <CoffeeLoader
              minHeight={330}
              label="Gespeicherte Szenarien werden gelesen …"
            />
          ) : !rows.length || !scenarios.length ? (
            <div className="lp-matrix-empty">
              <Grid2X2 size={28} />
              <h3>Keine Matrixzellen für diese Auswahl.</h3>
              <p>
                Filter oder Analyseebene ändern. Nicht vorhandene Ergebnisse
                werden nicht als Null ergänzt.
              </p>
              <LiquidGlassButton
                onClick={() =>
                  setView((old) => ({
                    ...old,
                    query: "",
                    type: "all",
                    onlyCritical: false,
                    scenarios: null,
                  }))
                }
              >
                Ansichtsfilter zurücksetzen
              </LiquidGlassButton>
            </div>
          ) : (
            <table
              className="lp-matrix"
              aria-label={`${meta.label} je Szenario`}
              aria-rowcount={rows.length + 1}
              aria-colcount={scenarios.length + 1}
              style={{ width: headerWidth + scenarios.length * width }}
            >
              <colgroup>
                <col style={{ width: headerWidth }} />
                {columns.start > 0 && (
                  <col style={{ width: columns.start * width }} />
                )}
                {slice.map((s) => (
                  <col key={s.id} style={{ width }} />
                ))}
                {columns.end < scenarios.length && (
                  <col
                    style={{ width: (scenarios.length - columns.end) * width }}
                  />
                )}
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">
                    <span>
                      {meta.scope === "scenario"
                        ? "Kennzahl · Szenarioebene"
                        : "Betriebsmittel"}
                    </span>
                    <small>
                      {meta.scope === "scenario"
                        ? "Keine künstliche Anlagenzuordnung"
                        : "Netzgebiet / Spannungsebene"}
                    </small>
                  </th>
                  {columns.start > 0 && <th aria-hidden />}
                  {slice.map((scenario, i) => (
                    <th
                      key={scenario.id}
                      scope="col"
                      aria-colindex={columns.start + i + 2}
                    >
                      <button
                        onClick={() => selection.setScenario(scenario.id)}
                        aria-pressed={selection.scenario === scenario.id}
                        title={scenario.name}
                      >
                        <b>
                          S
                          {String(allScenarios.indexOf(scenario) + 1).padStart(
                            2,
                            "0",
                          )}
                        </b>
                        <span>{scenario.name}</span>
                        {scenario.qds === false && <small>n-1 ohne QDS</small>}
                      </button>
                    </th>
                  ))}
                  {columns.end < scenarios.length && <th aria-hidden />}
                </tr>
              </thead>
              <tbody ref={bodyRef}>
                {padTop > 0 && (
                  <tr aria-hidden>
                    <td
                      colSpan={padColumns}
                      style={{ height: padTop, padding: 0 }}
                    />
                  </tr>
                )}
                {rows.slice(start, end).map((row, index) => {
                  const ri = start + index,
                    label = groupLabel(row),
                    first =
                      label && (ri === 0 || label !== groupLabel(rows[ri - 1]));
                  return (
                    <tr
                      key={row.id}
                      data-row={row.id}
                      aria-rowindex={ri + 2}
                      data-group-first={!!first}
                    >
                      <th scope="row" title={row.name}>
                        {first && <em>{label}</em>}
                        <span>{row.name}</span>
                        <small>
                          {row.summary
                            ? "Szenario-/Laufebene"
                            : `${row.type} · ${row.grid || "Netzgebiet unbekannt"} · ${row.kv === null ? "kV unbekannt" : row.kv + " kV"}`}
                        </small>
                      </th>
                      {columns.start > 0 && <td aria-hidden />}
                      {slice.map((scenario, i) => {
                        const ci = columns.start + i,
                          cell = intelligenceCell(
                            row,
                            scenario,
                            view.layer,
                            selection.reference,
                            economicData,
                          ),
                          key = cellKey(row.id, scenario.id),
                          entry = { row, scenario, cell };
                        return (
                          <td key={scenario.id} aria-colindex={ci + 2}>
                            <button
                              className={`lp-matrix-cell lp-result--${cell.tone}`}
                              aria-label={`${row.name}, ${scenario.name}, ${cell.label} ${cell.value === null ? "" : cell.unit}. ${cell.reason}`}
                              aria-pressed={selected.has(key)}
                              data-matrix-r={ri}
                              data-matrix-c={ci}
                              onKeyDown={(e) => keyboard(e, ri, ci)}
                              onClick={(e) =>
                                pick(
                                  row,
                                  scenario,
                                  (e as MouseEvent).metaKey ||
                                    e.ctrlKey ||
                                    e.shiftKey,
                                )
                              }
                              onPointerEnter={(e) => {
                                if (e.pointerType === "mouse")
                                  setHover({
                                    entry,
                                    x: e.clientX,
                                    y: e.clientY,
                                  });
                              }}
                              onPointerLeave={() => setHover(null)}
                            >
                              <span>{cell.label}</span>
                              {cell.value !== null && cell.unit && (
                                <small>{cell.unit}</small>
                              )}
                              {cell.partial && (
                                <i title="Konvergenz oder Vollständigkeit unbelegt">
                                  !
                                </i>
                              )}
                              {cell.planned && (
                                <b title="Geplante Freischaltung">P</b>
                              )}
                            </button>
                          </td>
                        );
                      })}
                      {columns.end < scenarios.length && <td aria-hidden />}
                    </tr>
                  );
                })}
                {padBottom > 0 && (
                  <tr aria-hidden>
                    <td
                      colSpan={padColumns}
                      style={{ height: padBottom, padding: 0 }}
                    />
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </div>
        <footer className="lp-matrix-footer">
          <div className="lp-matrix-legend">
            {view.layer === "loading" ? (
              LOADING_BANDS.map((band) => (
                <span key={band.id}>
                  <i className={`lp-result--${band.id}`} />
                  {band.range}
                </span>
              ))
            ) : (
              <span>
                {meta.scope === "scenario"
                  ? "Status nach gespeichertem Nachweis"
                  : "Farbskala nach gültiger Grenze und Einheit"}
              </span>
            )}
            <span>
              <i className="lp-result--missing" />
              Fehlend
            </span>
            <span>
              <i className="lp-result--partial" />! Unvollständig / unbelegt
            </span>
            <span>P Geplant</span>
          </div>
          <span>Klick: Inspector · ⌘/Strg/Shift + Klick: Mehrfachauswahl</span>
        </footer>
        <div className="lp-analysis-actions">
          <LiquidGlassButton
            className="lp-button--primary"
            onClick={() => setNavigator((old) => !old)}
            aria-expanded={navigator}
          >
            <Activity size={15} />
            {critical.length.toLocaleString("de")} belegte Grenzverletzungen
          </LiquidGlassButton>
          {view.selected.length > 0 && (
            <>
              <span>{view.selected.length} Zellen ausgewählt</span>
              <LiquidGlassButton onClick={charts}>
                In Chart Studio vergleichen
                <ArrowUpRight size={14} />
              </LiquidGlassButton>
              <LiquidGlassButton
                aria-label="Matrixauswahl aufheben"
                onClick={() =>
                  setView((old) => ({ ...old, selected: [], inspected: null }))
                }
              >
                <X size={15} />
              </LiquidGlassButton>
            </>
          )}
        </div>
        {notice && (
          <p className="lp-matrix-warning" role="status">
            {notice}
          </p>
        )}
        {load.failed > 0 && (
          <details className="lp-matrix-warning" open>
            <summary>
              {load.failed} Szenarien konnten nicht vollständig gelesen werden.
              Fehlende Zellen sind kein Entlastungsnachweis.
            </summary>
            {load.failures.map((failure) => (
              <p key={failure}>{failure}</p>
            ))}
          </details>
        )}
      </section>
      {navigator && (
        <CriticalityNavigator
          entries={critical}
          active={view.inspected}
          onPick={(entry) => pick(entry.row, entry.scenario)}
          onClose={() => setNavigator(false)}
        />
      )}
      {hover && !inspected && (
        <div
          className="lp-cell-tooltip"
          role="tooltip"
          style={{
            left: Math.min(window.innerWidth - 294, Math.max(8, hover.x + 14)),
            top: Math.min(window.innerHeight - 185, Math.max(8, hover.y + 12)),
          }}
        >
          <LiquidGlassSurface>
            <strong>{hover.entry.row.name}</strong>
            <span>{hover.entry.scenario.name}</span>
            <b>
              {hover.entry.cell.label} {hover.entry.cell.unit}
            </b>
            <p>{hover.entry.cell.reason}</p>
            <small>Klicken für Zeitreihe und Begründung</small>
          </LiquidGlassSurface>
        </div>
      )}
      {inspected && (
        <Suspense fallback={null}>
          <EquipmentInspector
            entry={inspected}
            minimum={view.layer === "voltage_min"}
            referenceId={selection.reference}
            onClose={() => {
              setView((old) => ({ ...old, inspected: null }));
              requestAnimationFrame(() =>
                scroll.current?.focus({ preventScroll: true }),
              );
            }}
          />
        </Suspense>
      )}
      <span className="sr-only" role="status">
        {simulation.time === null
          ? ""
          : `Ausgewählter Simulationszeitpunkt: ${new Date(simulation.time * 1000).toISOString()}`}
      </span>
    </>
  );
}

function CriticalityNavigator({
  entries,
  active,
  onPick,
  onClose,
}: {
  entries: CriticalEntry[];
  active: MatrixView["inspected"];
  onPick: (entry: CriticalEntry) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState(""),
    [mode, setMode] = useState("events");
  const filtered = useMemo(
    () =>
      entries.filter((e) =>
        `${e.row.name} ${e.row.grid} ${e.row.kv ?? ""} ${e.scenario.name}`
          .toLocaleLowerCase("de")
          .includes(query.toLocaleLowerCase("de")),
      ),
    [entries, query],
  );
  const ranked = useMemo(() => {
    if (mode === "events")
      return filtered.map((entry) => ({ entry, count: 1 }));
    const groups = new Map<string, { entry: CriticalEntry; count: number }>();
    for (const entry of filtered) {
      const key = mode === "scenarios" ? entry.scenario.id : entry.row.id,
        old = groups.get(key);
      if (old) old.count++;
      else groups.set(key, { entry, count: 1 });
    }
    return [...groups.values()].sort(
      (a, b) =>
        b.count - a.count ||
        (mode === "scenarios"
          ? a.entry.scenario.name.localeCompare(b.entry.scenario.name)
          : a.entry.row.name.localeCompare(b.entry.row.name)),
    );
  }, [filtered, mode]);
  const current = ranked.findIndex(({ entry: e }) =>
    mode === "scenarios"
      ? e.scenario.id === active?.scenario
      : mode === "equipment"
        ? e.row.id === active?.row
        : e.row.id === active?.row && e.scenario.id === active?.scenario,
  );
  return (
    <div className="lp-criticality">
      <LiquidGlassSurface>
        <header>
          <div>
            <span className="lp-eyebrow">Criticality Navigator</span>
            <h2>Belegte Grenzverletzungen</h2>
          </div>
          <LiquidGlassButton
            aria-label="Criticality Navigator schließen"
            onClick={onClose}
          >
            <X size={16} />
          </LiquidGlassButton>
        </header>
        <select
          className="ab-control"
          aria-label="Rangfolge kritischer Ergebnisse"
          value={mode}
          onChange={(e) => setMode(e.target.value)}
        >
          <option value="events">Einzelbefunde</option>
          <option value="equipment">
            Betriebsmittel · betroffene Szenarien
          </option>
          <option value="scenarios">
            Szenarien · betroffene Betriebsmittel
          </option>
        </select>
        <p>
          {mode === "events"
            ? "Nach Einheit gruppiert, dann Grenzübertritt und gespeicherter Überlastungsdauer."
            : "Sortiert nach Anzahl belegter Grenzverletzungen im aktuellen Filter; ein Klick öffnet einen konkreten Befund."}{" "}
          Keine zusammengesetzte Risikozahl.
        </p>
        <div className="lp-criticality__steps">
          <LiquidGlassButton
            aria-label="Vorherige Grenzverletzung"
            disabled={current <= 0}
            onClick={() => onPick(ranked[current - 1].entry)}
          >
            <ArrowLeft size={15} />
          </LiquidGlassButton>
          <span>
            {ranked.length
              ? `${Math.max(0, current + 1)} / ${ranked.length}`
              : "Keine belegten Verletzungen"}
          </span>
          <LiquidGlassButton
            aria-label="Nächste Grenzverletzung"
            disabled={!ranked.length || current >= ranked.length - 1}
            onClick={() => onPick(ranked[Math.max(0, current + 1)].entry)}
          >
            <ArrowRight size={15} />
          </LiquidGlassButton>
        </div>
        <label>
          <Search size={14} />
          <input
            type="search"
            aria-label="Kritische Befunde filtern"
            placeholder="Betriebsmittel, Netz, kV oder Szenario"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <ol>
          {ranked.slice(0, 100).map(({ entry, count }) => (
            <li key={cellKey(entry.row.id, entry.scenario.id)}>
              <button
                onClick={() => onPick(entry)}
                aria-pressed={
                  active?.row === entry.row.id &&
                  active.scenario === entry.scenario.id
                }
              >
                <span>
                  {mode === "scenarios" ? entry.scenario.name : entry.row.name}
                  <small>
                    {mode === "scenarios"
                      ? entry.row.name
                      : entry.scenario.name}{" "}
                    · {entry.row.grid} · {entry.row.kv ?? "—"} kV
                  </small>
                </span>
                <strong>
                  {mode === "events" ? entry.cell.label : count}
                  <small>
                    {mode === "events"
                      ? entry.cell.unit
                      : mode === "scenarios"
                        ? "Betriebsmittel"
                        : "Szenarien"}
                  </small>
                </strong>
              </button>
            </li>
          ))}
        </ol>
        {ranked.length > 100 && (
          <p>
            100 von {ranked.length} Treffern. Suche und Schrittsteuerung
            berücksichtigen alle Treffer.
          </p>
        )}
        {!entries.length && (
          <p>
            Keine belegten numerischen Grenzverletzungen für diese Analyseebene
            und Filter. Datenqualität separat prüfen.
          </p>
        )}
      </LiquidGlassSurface>
    </div>
  );
}
