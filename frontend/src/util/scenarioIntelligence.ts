/** Read-only projections of stored summaries. A quality flag never turns a missing result into zero. */
import type {
  AcrossBus,
  AcrossData,
  AcrossLine,
  AcrossScenario,
} from "./across/acrossScenarios.ts";
import { bandOf, LOADING_LIMITS } from "../config/loadingBands.ts";
import { busBand, convergenceOf } from "./outageAssessment.ts";
import type { TimeseriesPoint } from "../api/client";

export type IntelligenceLayer =
  | "loading"
  | "voltage_min"
  | "voltage_max"
  | "excess"
  | "duration"
  | "delta"
  | "n1"
  | "islands"
  | "energy"
  | "cost"
  | "quality";
export const INTELLIGENCE_LAYERS: {
  id: IntelligenceLayer;
  label: string;
  unit: string;
  scope: "equipment" | "scenario";
  note: string;
}[] = [
  {
    id: "loading",
    label: "Maximale Auslastung",
    unit: "%",
    scope: "equipment",
    note: "Maximum innerhalb der gespeicherten Freischaltungsfenster; keine Einzelstundenwerte.",
  },
  {
    id: "voltage_min",
    label: "Minimale Spannung",
    unit: "",
    scope: "equipment",
    note: "Minimum im Freischaltungsfenster, in der gespeicherten Einheit; Grenzband aus den Bewertungsregeln.",
  },
  {
    id: "voltage_max",
    label: "Maximale Spannung",
    unit: "",
    scope: "equipment",
    note: "Maximum im Freischaltungsfenster. Unterschiedliche Spannungseinheiten werden nicht ineinander umgerechnet.",
  },
  {
    id: "excess",
    label: "Grenzwertüberschreitung",
    unit: "pp",
    scope: "equipment",
    note: "Auslastungsmaximum im Fenster minus gültiger Auslastungsgrenze; negative Differenzen werden als 0 pp gezeigt.",
  },
  {
    id: "duration",
    label: "Überlastungsdauer",
    unit: "h",
    scope: "equipment",
    note: "Gespeicherte Stunden oberhalb der Auslastungsgrenze über den gesamten ausgewählten Simulationszeitraum.",
  },
  {
    id: "delta",
    label: "Abweichung zu REF",
    unit: "pp",
    scope: "equipment",
    note: "Betragsgrößte zeitgleiche Differenz OUTAGE(t) − REF(t) im Freischaltungsfenster. Ein anderer Vergleichsfall zeigt ausdrücklich eine Differenz von Fenstermaxima.",
  },
  {
    id: "n1",
    label: "N-1 & Kontingenzen",
    unit: "",
    scope: "scenario",
    note: "Prüfumfang und fehlende Kontingenz-Zeitpunkt-Paare je Sweep. Vollständige Abdeckung beweist keine N-1-Sicherheit; technische Verstöße im N-1-Drill-down prüfen.",
  },
  {
    id: "islands",
    label: "Inselnetz-Hinweise",
    unit: "",
    scope: "scenario",
    note: "Nur gespeicherte Hinweise werden angezeigt. Aus fehlender LODF oder einer Nullspannung wird kein Inselnetz abgeleitet.",
  },
  {
    id: "energy",
    label: "Redispatch-Energie",
    unit: "MWh",
    scope: "scenario",
    note: "Summe der Beträge gelieferter Energiemengen im Filterkontext; Erhöhung und Absenkung heben sich hier nicht gegenseitig auf.",
  },
  {
    id: "cost",
    label: "Redispatch-Kosten",
    unit: "€",
    scope: "scenario",
    note: "Vorzeichengetreue bekannte Kosten gelieferter Kraftwerksstunden. Teilsummen sind keine vollständigen Netzkosten.",
  },
  {
    id: "quality",
    label: "Qualität & Konvergenz",
    unit: "",
    scope: "scenario",
    note: "Native Konvergenz getrennt von einer nur aus Werten abgeleiteten Plausibilitätsprüfung. Fehlende Solverflags sind kein Konvergenznachweis.",
  },
];
export interface IntelligenceRow {
  id: string;
  name: string;
  type: string;
  grid: string;
  kv: number | null;
  line?: AcrossLine;
  bus?: AcrossBus;
  summary?: "quality" | "n1" | "prime" | "islands" | "cost" | "energy";
}
export interface IntelligenceCell {
  value: number | null;
  raw?: string;
  reference: number | null;
  referenceUnit: string;
  delta: number | null;
  deltaKind: "coincident" | "extrema" | null;
  unit: string;
  tone: string;
  label: string;
  reason: string;
  partial: boolean;
  planned: boolean;
  excess: number | null;
  time: number | null;
}
export interface Economics {
  delivery: { source: string; quantity_kind: string } | null;
  scenarios: {
    id: string;
    scenario_eur: string | null;
    ref_eur: string | null;
    scenario_rows: number;
    matched_rows: number;
    scenario_energy?: {
      absolute_mwh: string;
      net_mwh: string;
      up_mwh: string;
      down_mwh: string;
    } | null;
  }[];
}
const finite = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);
const formatOne = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 1 });
const formatThree = new Intl.NumberFormat("de-DE", {
  maximumFractionDigits: 3,
});
export const intelligenceLayer = (id: IntelligenceLayer) =>
  INTELLIGENCE_LAYERS.find((layer) => layer.id === id)!;

export function intelligenceRows(
  data: AcrossData,
  layer: IntelligenceLayer,
): IntelligenceRow[] {
  const summary = (
    id: NonNullable<IntelligenceRow["summary"]>,
    name: string,
  ): IntelligenceRow => ({
    id: `summary:${id}`,
    name,
    type: "Szenario",
    grid: "",
    kv: null,
    summary: id,
  });
  if (layer === "n1")
    return [
      summary("n1", "N-1 · Referenzkonfiguration"),
      summary("prime", "(N-1)′ · Freischaltung"),
    ];
  if (["quality", "islands", "energy", "cost"].includes(layer))
    return [
      summary(
        layer as "quality" | "islands" | "energy" | "cost",
        intelligenceLayer(layer).label,
      ),
    ];
  if (layer.startsWith("voltage"))
    return (data.buses ?? []).map((bus) => ({
      id: bus.id,
      name: bus.name,
      type: "Sammelschiene",
      grid: bus.grid ?? "",
      kv: bus.nominal_kv ?? null,
      bus,
    }));
  return data.lines.map((line) => ({
    id: line.id,
    name: line.name,
    type:
      line.type === "transformer"
        ? "Transformator"
        : line.type === "line"
          ? "Leitung"
          : line.type,
    grid: line.grid ?? "",
    kv: line.nominal_kv ?? null,
    line,
  }));
}

export function intelligenceCell(
  row: IntelligenceRow,
  scenario: AcrossScenario,
  layer: IntelligenceLayer,
  referenceId: string | null = null,
  economics: Economics | null = null,
): IntelligenceCell {
  const result: IntelligenceCell = {
    value: null,
    reference: null,
    referenceUnit: intelligenceLayer(layer).unit,
    delta: null,
    deltaKind: null,
    unit: intelligenceLayer(layer).unit,
    tone: "missing",
    label: "—",
    reason: "Kein gespeicherter Ergebniswert.",
    partial: false,
    planned: false,
    excess: null,
    time: null,
  };
  if (row.summary === "quality") {
    const convergence = convergenceOf(scenario),
      q = scenario.quality?.OUTAGE;
    result.value = q?.not_converged ?? null;
    result.unit = "Schritte";
    result.partial = convergence !== "converged";
    result.tone =
      convergence === "converged"
        ? "ok"
        : convergence === "not-converged"
          ? "partial"
          : "unavailable";
    result.label =
      convergence === "converged"
        ? "Konvergiert"
        : convergence === "not-converged"
          ? "Unvollständig"
          : "Unbelegt";
    result.reason =
      convergence === "converged"
        ? "Native Solverflags von REF und OUTAGE bestätigen die Konvergenz."
        : `Kein vollständiger Konvergenznachweis. ${q && q.convergence_source !== "solver" ? "PowerFactory hat kein Konvergenz-Flag (b:noconv) geliefert." : ""} ${q?.not_converged ?? "Unbekannt"} nicht konvergierte Schritte.`;
    return result;
  }
  if (row.summary === "n1" || row.summary === "prime") {
    const q = scenario.n1_quality?.[row.summary === "n1" ? "n-1" : "(n-1)'"];
    if (!q)
      return {
        ...result,
        tone: "unavailable",
        label: "Nicht berechnet",
        reason: "Für diesen Sweep ist kein Prüfumfang gespeichert.",
      };
    const failed = q.not_converged_loadflows ?? 0;
    const partial = !!(q.missing || q.unreadable_cells || failed || q.status !== "completed");
    return {
      ...result,
      value: q.missing,
      unit: "fehlende Studienzeitpunkte",
      tone: partial ? "partial" : "info",
      label: `${q.calculated}/${q.requested}`,
      partial,
      reason: `${q.calculated} von ${q.requested} Studienzeitpunkten berechnet${q.left_out ? `, ${q.left_out} von der Methode bewusst ausgelassen` : ""}; ${failed} Lastflüsse ohne Lösung; ${q.unreadable_cells} unlesbare Zellen. ${q.reason ?? ""} Dies ist eine Abdeckungsangabe, kein Sicherheitsurteil.`,
    };
  }
  if (row.summary === "islands")
    return {
      ...result,
      tone: "unavailable",
      label: scenario.lodf_note ? "Hinweis" : "Nicht belegt",
      reason:
        scenario.lodf_note ??
        "Kein expliziter Inselnetznachweis in diesem Datenvertrag.",
    };
  if (row.summary === "cost" || row.summary === "energy") {
    const cost = economics?.scenarios.find((s) => s.id === scenario.id),
      raw =
        row.summary === "cost"
          ? cost?.scenario_eur
          : cost?.scenario_energy?.absolute_mwh;
    if (raw == null || !finite(Number(raw)))
      return {
        ...result,
        tone: "unavailable",
        reason: "Keine entsprechende Redispatch-Lieferung vorhanden.",
      };
    return {
      ...result,
      value: Number(raw),
      raw,
      reference:
        row.summary === "cost" && cost?.ref_eur != null
          ? Number(cost.ref_eur)
          : null,
      tone: "info",
      label: raw,
      reason: `Bekannte ${row.summary === "cost" ? "Kosten" : "Energiemenge"} aus ${economics?.delivery?.source ?? "gespeicherter Lieferung"}; ${cost?.scenario_rows ?? 0} gelieferte Kraftwerksstunden. Mengenart: ${economics?.delivery?.quantity_kind ?? "nicht angegeben"}. Abdeckung nicht als vollständig nachgewiesen.`,
    };
  }
  result.partial = convergenceOf(scenario) !== "converged";
  if (row.bus) {
    const cell = row.bus.cells[scenario.id],
      bound = layer === "voltage_min" ? 0 : 1,
      limits = busBand(row.bus);
    result.planned = (cell?.outaged || cell?.outaged_partly) ?? false;
    result.unit = row.bus.unit ?? "";
    result.referenceUnit = result.unit;
    const value = cell?.out?.[bound],
      ref = referenceId
        ? row.bus.cells[referenceId]?.out?.[bound]
        : cell?.ref?.[bound];
    if (finite(value)) {
      result.value = value;
      result.reference = finite(ref) ? ref : null;
      const coincident = bound ? cell?.delta_up : cell?.delta_down;
      result.delta =
        referenceId && result.reference !== null
          ? value - result.reference
          : !referenceId && finite(coincident)
            ? coincident
            : null;
      result.deltaKind =
        result.delta === null ? null : referenceId ? "extrema" : "coincident";
      const limit = limits?.[bound];
      result.excess = finite(limit)
        ? Math.max(0, bound ? value - limit : limit - value)
        : null;
      result.tone =
        result.excess === null
          ? "unavailable"
          : result.excess > 0
            ? "clear"
            : result.partial
              ? "partial"
              : "ok";
      result.reason = `${bound ? "Maximum" : "Minimum"} im Freischaltungsfenster; Grenzband ${limits?.map((v) => v ?? "unbekannt").join(" … ") ?? "unbekannt"} ${result.unit}.`;
    }
  } else if (row.line) {
    const cell = row.line.cells[scenario.id];
    result.planned = (cell?.outaged || cell?.outaged_partly) ?? false;
    const ref = referenceId
      ? row.line.cells[referenceId]?.value
      : cell?.window_base;
    result.reference = finite(ref) ? ref : null;
    result.referenceUnit = "%";
    const peak = cell?.value;
    if (layer === "delta") {
      result.value =
        referenceId && finite(peak) && result.reference !== null
          ? peak - result.reference
          : !referenceId && finite(cell?.delta)
            ? cell.delta
            : null;
      result.time =
        !referenceId && cell?.delta_time
          ? Date.parse(cell.delta_time) / 1000
          : null;
      result.reason = referenceId
        ? "Differenz der Fenstermaxima; möglicherweise verschiedene Zeitpunkte und Freischaltungsfenster."
        : "Betragsgrößte gespeicherte zeitgleiche Änderung zu REF im Freischaltungsfenster.";
    } else if (layer === "duration") {
      result.value = finite(cell?.hours_over?.[0]) ? cell.hours_over[0] : null;
      const hours = referenceId
        ? row.line.cells[referenceId]?.hours_over?.[0]
        : null;
      result.reference = finite(hours) ? hours : null;
      result.referenceUnit = "h";
      result.reason = `Gespeicherte Dauer > ${LOADING_LIMITS.overload} % im gesamten ausgewählten Zeitraum.`;
    } else if (finite(peak)) {
      result.value =
        layer === "excess" ? Math.max(0, peak - LOADING_LIMITS.overload) : peak;
      result.reason = `Maximum im Freischaltungsfenster; Auslastungsgrenze ${LOADING_LIMITS.overload} %.`;
    }
    result.delta = finite(cell?.delta) ? cell.delta : null;
    result.excess = finite(peak)
      ? Math.max(0, peak - LOADING_LIMITS.overload)
      : null;
    result.deltaKind = result.delta === null ? null : "coincident";
    if (result.value !== null)
      result.tone =
        layer === "delta"
          ? "info"
          : layer === "duration" || layer === "excess"
            ? result.value > 0
              ? "clear"
              : result.partial
                ? "partial"
                : "ok"
            : (result.excess ?? 0) > 0
              ? bandOf(peak!).id
              : result.partial
                ? "partial"
                : bandOf(peak!).id;
  }
  if (result.value === null) {
    result.label = result.planned ? "Geplant" : "—";
    result.tone = result.planned
      ? "planned"
      : scenario.qds === false
        ? "unavailable"
        : "missing";
  } else
    result.label = (result.unit === "p.u." ? formatThree : formatOne).format(
      result.value,
    );
  if (result.partial)
    result.reason +=
      " Konvergenz oder Vollständigkeit ist nicht vollständig belegt.";
  const dark = row.bus?.cells[scenario.id]?.deenergised_hours;
  if (dark) {
    if (result.value === null) {
      result.label = "Spannungslos";
      result.reason = "";
    }
    result.reason += ` Spannungslos für ${formatOne.format(dark)} h, in denen REF Spannung hat; keine Unterspannung.`;
  }
  if (result.planned)
    result.reason +=
      (row.bus ?? row.line)?.cells[scenario.id]?.outaged_partly
        ? " Zeitweise geplant freigeschaltet; bewertet sind die Zeitschritte, in denen das Betriebsmittel in Betrieb ist."
        : " Geplante Freischaltung; der tatsächliche elektrische Zustand wird daraus nicht abgeleitet.";
  return result;
}

export interface CriticalEntry {
  row: IntelligenceRow;
  scenario: AcrossScenario;
  cell: IntelligenceCell;
}
/** Explicit lexicographic order: limit excess, duration, equipment name. No synthetic risk score. */
export function criticalEntries(
  rows: IntelligenceRow[],
  scenarios: AcrossScenario[],
  layer: IntelligenceLayer,
): CriticalEntry[] {
  if (
    !["loading", "voltage_min", "voltage_max", "excess", "duration"].includes(
      layer,
    )
  )
    return [];
  const entries: CriticalEntry[] = [];
  for (const row of rows)
    for (const scenario of scenarios) {
      if (row.line) {
        const raw = row.line.cells[scenario.id];
        if (
          layer === "duration"
            ? (raw?.hours_over?.[0] ?? 0) <= 0
            : !finite(raw?.value) || raw.value <= LOADING_LIMITS.overload
        )
          continue;
      }
      if (row.bus) {
        const i = layer === "voltage_min" ? 0 : 1,
          raw = row.bus.cells[scenario.id]?.out?.[i],
          limit = busBand(row.bus)?.[i];
        if (!finite(raw) || !finite(limit) || (i ? raw <= limit : raw >= limit))
          continue;
      }
      const cell = intelligenceCell(row, scenario, layer);
      if (
        cell.value !== null &&
        (layer === "duration" ? cell.value > 0 : (cell.excess ?? 0) > 0)
      )
        entries.push({ row, scenario, cell });
    }
  return entries.sort(
    (a, b) =>
      a.cell.unit.localeCompare(b.cell.unit) ||
      (b.cell.excess ?? 0) - (a.cell.excess ?? 0) ||
      (b.row.line?.cells[b.scenario.id]?.hours_over?.[0] ?? 0) -
        (a.row.line?.cells[a.scenario.id]?.hours_over?.[0] ?? 0) ||
      a.row.name.localeCompare(b.row.name),
  );
}

export interface SeriesEpisode {
  start: number;
  end: number;
  points: number;
  hours: number | null;
  extreme: number;
}
/** Gaps and invalid points break an event; no duration is invented when the stored step is unknown. */
export function seriesEvidence(
  points: TimeseriesPoint[],
  lower: number | null,
  upper: number | null,
  step: number | null,
) {
  const episodes: SeriesEpisode[] = [];
  let current: SeriesEpisode | null = null;
  let peak: { t: number; value: number } | null = null;
  for (const point of points) {
    const t = Date.parse(point.timestamp) / 1000,
      v = point.value;
    if (!finite(t) || !finite(v)) {
      current = null;
      continue;
    }
    if (!peak || v > peak.value) peak = { t, value: v };
    const violates =
      (lower !== null && v < lower) || (upper !== null && v > upper);
    if (!violates) {
      current = null;
      continue;
    }
    if (!current || step === null || t !== current.end + step) {
      current = {
        start: t,
        end: t,
        points: 1,
        hours: step === null ? null : step / 3600,
        extreme: v,
      };
      episodes.push(current);
    } else {
      current.end = t;
      current.points++;
      current.hours = (current.points * step!) / 3600;
      current.extreme = Math.max(current.extreme, v);
    }
  }
  return { episodes, peak };
}

export function nextStudyTime(
  times: readonly number[],
  current: number | null,
  direction: 1 | -1,
): number | null {
  if (!times.length) return null;
  if (current === null)
    return direction > 0 ? times[0] : times[times.length - 1];
  let low = 0,
    high = times.length;
  while (low < high) {
    const mid = (low + high) >>> 1;
    if (times[mid] <= current) low = mid + 1;
    else high = mid;
  }
  if (direction > 0) return times[low] ?? null;
  return times[times[low - 1] === current ? low - 2 : low - 1] ?? null;
}

export function timeConfidence(
  scenario: AcrossScenario | undefined,
  time: number | null,
): "confirmed" | "not-converged" | "unconfirmed" {
  if (!scenario || time === null) return "unconfirmed";
  const runs = [scenario.quality?.REF, scenario.quality?.OUTAGE];
  if (runs.some((run) => run?.not_converged_times?.includes(time)))
    return "not-converged";
  if (
    scenario.status !== "completed" ||
    runs.some(
      (run) =>
        !run ||
        run.convergence_source !== "solver" ||
        typeof run.not_converged !== "number" ||
        !Number.isFinite(run.first) ||
        !Number.isFinite(run.last) ||
        time < run.first ||
        time > run.last,
    )
  )
    return "unconfirmed";
  return "confirmed";
}
