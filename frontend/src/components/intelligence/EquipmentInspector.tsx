import { useEffect, useMemo, useState } from "react";
import * as echarts from "echarts/core";
import { LineChart } from "echarts/charts";
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { ArrowUpRight, BarChart3, Map, ShieldAlert } from "lucide-react";
import { views, utc, type Asset } from "../../api/views";
import { getRawTimeseries, type TimeseriesData } from "../../api/client";
import { gridlens, type SweepIndex } from "../../api/gridlens";
import { useAnalysis } from "../../hooks/useAnalysis";
import { useChartTheme } from "../../hooks/useChartTheme";
import { useTimeRange } from "../../hooks/useTimeRange";
import { useSimulationTime } from "../../hooks/useSimulationTime";
import { LOADING_LIMITS } from "../../config/loadingBands";
import { busBand } from "../../util/outageAssessment";
import { mapLink } from "../../util/pageView";
import { workspaceHref } from "../../util/workspaces";
import { chartIntentHref } from "../../util/chartIntent";
import {
  seriesEvidence,
  type CriticalEntry,
} from "../../util/scenarioIntelligence";
import { LiquidGlassButton, LiquidGlassInspector } from "../liquid/LiquidGlass";
import ReactECharts from "../charts/ReactECharts";

echarts.use([
  LineChart,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
  CanvasRenderer,
]);
const number = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 3 });
const num = (value: number | null | undefined, unit = "") =>
  value == null
    ? "Nicht verfügbar"
    : `${number.format(value)}${unit ? " " + unit : ""}`;

export default function EquipmentInspector({
  entry,
  referenceId,
  onClose,
  minimum = false,
}: {
  entry: CriticalEntry;
  referenceId: string | null;
  onClose: () => void;
  minimum?: boolean;
}) {
  const { analysis } = useAnalysis(),
    range = useTimeRange(),
    theme = useChartTheme(),
    simulation = useSimulationTime();
  const { row, scenario, cell } = entry;
  const key = JSON.stringify([
    analysis,
    row.id,
    scenario.id,
    referenceId,
    range,
  ]);
  const assetKey = JSON.stringify([analysis, row.id]);
  const [asset, setAsset] = useState<{
    key: string;
    data: Asset;
    sweeps: SweepIndex;
  } | null>(null);
  const [series, setSeries] = useState<{
    key: string;
    out: TimeseriesData | null;
    ref: TimeseriesData | null;
    error: string;
  } | null>(null);
  const [error, setError] = useState(""),
    [actionError, setActionError] = useState("");
  useEffect(() => {
    if (row.summary) return;
    const controller = new AbortController();
    setError("");
    Promise.all([
      views.asset(row.id, analysis, controller.signal),
      gridlens.sweeps(analysis, controller.signal),
    ])
      .then(([data, sweeps]) => {
        if (!controller.signal.aborted)
          setAsset({ key: assetKey, data, sweeps });
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setError("Betriebsmitteldetails konnten nicht geladen werden.");
      });
    return () => controller.abort();
  }, [analysis, row.id, row.summary, assetKey]);
  const shown = asset?.key === assetKey ? asset : null;
  const selected = shown?.data.scenarios.find(
    (s) => s.scenario_id === scenario.id,
  );
  const source = selected?.components.OUTAGE,
    reference = referenceId
      ? shown?.data.scenarios.find((s) => s.scenario_id === referenceId)
          ?.components.OUTAGE
      : selected?.components.REF;
  const metric = row.bus ? "U" : "L";
  useEffect(() => {
    if (!selected || row.summary) return;
    const controller = new AbortController();
    const iso = (t: number | null) =>
      t === null ? undefined : new Date(t * 1000).toISOString();
    const load = (component: string | undefined) =>
      component
        ? getRawTimeseries(component, metric, iso(range.from), iso(range.to), {
            signal: controller.signal,
          })
        : Promise.resolve(null);
    Promise.allSettled([load(source), load(reference)]).then(([out, ref]) => {
      if (controller.signal.aborted) return;
      setSeries({
        key,
        out: out.status === "fulfilled" ? out.value : null,
        ref: ref.status === "fulfilled" ? ref.value : null,
        error: [out, ref].some((r) => r.status === "rejected")
          ? "Mindestens eine Zeitreihe konnte nicht vollständig gelesen werden."
          : "",
      });
    });
    return () => controller.abort();
  }, [key, source, reference, selected, row.summary, metric, range]);
  const course = series?.key === key ? series : null;
  const limits = row.bus ? busBand(row.bus) : [null, LOADING_LIMITS.overload];
  const lower = limits?.[0] ?? null,
    upper = limits?.[1] ?? null;
  const step = scenario.quality?.OUTAGE?.step_seconds ?? null;
  const evidence = useMemo(
    () => seriesEvidence(course?.out?.data ?? [], lower, upper, step),
    [course, lower, upper, step],
  );
  const peak = useMemo(() => {
    let best: { t: number; value: number } | null = null;
    for (const point of course?.out?.data ?? []) {
      if (point.value === null || !Number.isFinite(point.value)) continue;
      const t = Date.parse(point.timestamp) / 1000;
      const windows = scenario.outages.filter(
        (o) => o.start !== null && o.end !== null,
      );
      if (windows.length && !windows.some((o) => t >= o.start! && t <= o.end!))
        continue;
      if (
        !best ||
        (minimum ? point.value < best.value : point.value > best.value)
      )
        best = { t, value: point.value };
    }
    return best;
  }, [course, scenario.outages, minimum]);
  const referenceAtPeak = useMemo(() => {
    if (!peak) return null;
    const value = course?.ref?.data.find(
      (p) => Date.parse(p.timestamp) / 1000 === peak.t,
    )?.value;
    return value ?? null;
  }, [course, peak]);
  const currentTime = simulation.time ?? peak?.t ?? null;
  const absolute =
    peak && referenceAtPeak !== null ? peak.value - referenceAtPeak : null;
  const relative =
    absolute !== null && referenceAtPeak !== null && referenceAtPeak !== 0
      ? (absolute / Math.abs(referenceAtPeak)) * 100
      : null;
  const timeSeries = useMemo(() => {
    const points = course?.out?.data ?? [];
    if (!points.length) return null;
    const line = (
      name: string,
      data: TimeseriesData | null | undefined,
      color: string,
      dashed = false,
    ) => ({
      type: "line" as const,
      name,
      showSymbol: false,
      connectNulls: false,
      data: (data?.data ?? []).map((p) => [Date.parse(p.timestamp), p.value]),
      lineStyle: {
        color,
        width: dashed ? 1.4 : 2,
        type: dashed ? ("dashed" as const) : ("solid" as const),
      },
      itemStyle: { color },
    });
    return {
      animation: false,
      useUTC: true,
      backgroundColor: "transparent",
      textStyle: { color: theme.text, fontSize: 10 },
      legend: { top: 0, textStyle: { color: theme.mutedText, fontSize: 10 } },
      tooltip: {
        trigger: "axis",
        backgroundColor: theme.tooltipBg,
        borderColor: theme.tooltipBorder,
        textStyle: { color: theme.text, fontSize: 11 },
      },
      grid: { left: 8, right: 10, top: 32, bottom: 38, outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const },
      xAxis: {
        type: "time",
        axisLabel: { color: theme.mutedText, fontSize: 9 },
        axisLine: { lineStyle: { color: theme.axis } },
      },
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { color: theme.mutedText, fontSize: 9 },
        splitLine: { lineStyle: { color: theme.grid } },
      },
      dataZoom: [
        { type: "inside", filterMode: "none" },
        { type: "slider", height: 12, bottom: 2 },
      ],
      series: [
        {
          ...line("Szenario", course?.out, theme.primary),
          markLine: {
            silent: true,
            symbol: "none",
            label: {
              fontSize: 9,
              color: theme.mutedText,
              position: "insideEndTop",
            },
            lineStyle: { color: theme.danger, type: "dashed" },
            data: [
              ...(lower === null
                ? []
                : [
                    {
                      yAxis: lower,
                      name: "Untere Grenze",
                      label: { formatter: `Grenze ${num(lower)}` },
                    },
                  ]),
              ...(upper === null
                ? []
                : [
                    {
                      yAxis: upper,
                      name: "Obere Grenze",
                      label: { formatter: `Grenze ${num(upper)}` },
                    },
                  ]),
              ...(currentTime === null
                ? []
                : [
                    {
                      xAxis: currentTime * 1000,
                      name: "Auswahl",
                      label: { formatter: "Auswahl · UTC" },
                      lineStyle: { color: theme.primary },
                    },
                  ]),
            ],
          },
          markPoint: {
            symbolSize: 20,
            label: { show: false },
            data: [{ type: minimum ? "min" : "max", name: "Extremum" }],
          },
          markArea: {
            silent: true,
            itemStyle: {
              color: theme.danger,
              opacity: 0.1,
            },
            data: evidence.episodes.map((event) => [
              { xAxis: event.start * 1000 },
              { xAxis: (event.end + (step ?? 0)) * 1000 },
            ]),
          },
        },
        line(
          referenceId ? "Vergleichsfall" : "REF",
          course?.ref,
          theme.mutedText,
          true,
        ),
      ],
    };
  }, [
    course,
    theme,
    lower,
    upper,
    currentTime,
    minimum,
    evidence,
    step,
    referenceId,
  ]);
  const caseId = shown?.sweeps.scenarios.find(
    (s) => s.id === scenario.id,
  )?.case_id;
  const n1 = shown?.data.n1.filter((item) => item.case_id === caseId) ?? [];
  function toCharts() {
    const href = chartIntentHref(
      window.location.search,
      analysis,
      [row.id],
      [scenario.id],
      row.bus ? "voltage" : "loading",
    );
    if (href) window.location.assign(href);
    else
      setActionError(
        "Die Auswahl konnte nicht lokal für Chart Studio gespeichert werden.",
      );
  }
  return (
    <LiquidGlassInspector
      title={`${row.name} · ${scenario.name}`}
      onClose={onClose}
    >
      <span className="lp-eyebrow">
        {row.summary ? "Szenarioebene" : row.type}
      </span>
      <h2>{row.name}</h2>
      <p>{scenario.name}</p>
      {!row.summary && (
        <p>
          {row.grid || "Netzgebiet nicht gespeichert"} ·{" "}
          {row.kv === null ? "Spannungsebene unbekannt" : `${row.kv} kV`}
        </p>
      )}
      <div className={`lp-inspector__metric lp-result--${cell.tone}`}>
        {cell.label}
        <small>{cell.value === null ? "" : cell.unit}</small>
      </div>
      <p className="lp-evidence-reason">
        <ShieldAlert size={14} />
        {cell.reason}
      </p>
      <dl className="lp-facts">
        <div>
          <dt>Referenz der Matrix</dt>
          <dd>{num(cell.reference, cell.referenceUnit)}</dd>
        </div>
        <div>
          <dt>
            {cell.deltaKind === "extrema"
              ? "Δ Fensterextrema · nicht zeitgleich"
              : "Native zeitgleiche Änderung zu REF"}
          </dt>
          <dd>{num(cell.delta, row.bus ? cell.unit : "pp")}</dd>
        </div>
        <div>
          <dt>Gültiges Grenzband</dt>
          <dd>
            {row.summary
              ? "Nicht betriebsmittelbezogen"
              : `${lower === null ? "—" : num(lower)} … ${upper === null ? "—" : num(upper)} ${row.bus ? (row.bus.unit ?? "") : "%"}`}
          </dd>
        </div>
        <div>
          <dt>Grenzübertritt im Fenster</dt>
          <dd>{num(cell.excess, row.bus ? cell.unit : "pp")}</dd>
        </div>
        <div>
          <dt>Dauer über Grenze · Zeitraum</dt>
          <dd>
            {num(
              row.line?.cells[scenario.id]?.hours_over?.[0] ??
                row.bus?.cells[scenario.id]?.hours_outside,
              "h",
            )}
          </dd>
        </div>
        <div>
          <dt>Qualität</dt>
          <dd>
            {cell.partial
              ? "Nicht vollständig belegt"
              : "Siehe gespeicherten Status"}
          </dd>
        </div>
      </dl>
      {!row.summary && (
        <>
          <h3>Zeitreihe · {course?.out?.unit ?? cell.unit} · UTC</h3>
          {timeSeries ? (
            <ReactECharts
              echarts={echarts}
              option={timeSeries}
              style={{ height: 220 }}
              exportName="betriebsmittel-verlauf"
              onEvents={{
                click: (event) => {
                  const value = (event as { value?: unknown }).value;
                  if (
                    Array.isArray(value) &&
                    typeof value[0] === "number" &&
                    Number.isSafeInteger(value[0] / 1000)
                  )
                    simulation.setTime(value[0] / 1000);
                },
              }}
            />
          ) : (
            <p className="lp-inspector__empty">
              {error ||
                course?.error ||
                (shown
                  ? "Keine verfügbare Zeitreihe."
                  : "Ergebniszeitreihen werden gelesen …")}
            </p>
          )}
          {course?.error && <p role="alert">{course.error}</p>}
          <dl className="lp-facts">
            <div>
              <dt>Extremum im Fenster</dt>
              <dd>
                {peak ? num(peak.value, course?.out?.unit) : "Nicht verfügbar"}
              </dd>
            </div>
            <div>
              <dt>Zeitpunkt des Extremums</dt>
              <dd>{peak ? utc(peak.t) + " UTC" : "Nicht verfügbar"}</dd>
            </div>
            <div>
              <dt>Zeitgleicher Vergleich am Extremum</dt>
              <dd>{num(referenceAtPeak, course?.out?.unit)}</dd>
            </div>
            <div>
              <dt>Änderung absolut / relativ</dt>
              <dd>
                {num(absolute, course?.out?.unit)} / {num(relative, "%")}
              </dd>
            </div>
          </dl>
          {peak && (
            <LiquidGlassButton
              className="lp-button--primary"
              onClick={() => simulation.setTime(peak.t)}
            >
              Zum Extremum springen
              <ArrowUpRight size={14} />
            </LiquidGlassButton>
          )}
          <h3>Zusammenhängende Grenzverletzungen</h3>
          {evidence.episodes.length ? (
            <ul className="lp-episode-list">
              {evidence.episodes.slice(0, 12).map((event) => (
                <li key={event.start}>
                  <button onClick={() => simulation.setTime(event.start)}>
                    {utc(event.start)} – {utc(event.end)} UTC
                    <span>{event.points} gespeicherte Schritte</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p>
              {course
                ? "Keine Grenzverletzung in den gelesenen gültigen Punkten. Fehlstellen sind kein Entlastungsnachweis."
                : "Noch keine Zeitreihenprüfung verfügbar."}
            </p>
          )}
          {evidence.episodes.length > 12 && (
            <p>
              {evidence.episodes.length} Intervalle im Verlauf markiert; die
              ersten zwölf sind hier aufgeführt.
            </p>
          )}
          <h3>N-1-Befunde dieses Falls</h3>
          {n1.length ? (
            <ul className="lp-episode-list">
              {n1.slice(0, 6).map((item, i) => (
                <li key={i}>
                  {item.kind} ·{" "}
                  {item.contingency_name ?? "Kontingenz nicht gespeichert"}
                  <span>
                    {num(item.high)} · Grenze {num(item.upper)} ·{" "}
                    {item.violation_times} Verletzungszeitpunkte
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p>
              Keine eindeutig zugeordneten nativen N-1-Befunde für diese Auswahl
              verfügbar.
            </p>
          )}
        </>
      )}
      <div className="lp-inspector__links">
        {!row.summary && (
          <>
            <a
              className="lp-button lp-button--primary"
              href={mapLink(window.location.search, "intelligence", {
                scenario: scenario.id,
                element: row.id,
                t: currentTime === null ? null : String(currentTime),
              })}
            >
              <Map size={15} />
              Auf der Netzkarte
            </a>
            <LiquidGlassButton onClick={toCharts}>
              <BarChart3 size={15} />
              In Chart Studio
            </LiquidGlassButton>
          </>
        )}
        <a
          className="lp-button"
          href={workspaceHref(
            "contingencies",
            `?${new URLSearchParams({ ...Object.fromEntries(new URLSearchParams(window.location.search)), scenario: scenario.id })}`,
          )}
        >
          N-1-Ergebnisse
          <ArrowUpRight size={14} />
        </a>
      </div>
      {actionError && <p role="alert">{actionError}</p>}
      <h3>Datenherkunft</h3>
      <p>
        Gespeicherte Berechnungsergebnisse dieser Analyse.{" "}
        {shown?.data.element.path ?? ""}{" "}
        {row.summary
          ? "Die Kennzahl ist nur auf Szenario-/Laufebene verfügbar."
          : "Native Werte und Fehlstellen bleiben erhalten. Der elektrische Zustand wird aus geplanten Freischaltungen nicht abgeleitet."}
      </p>
    </LiquidGlassInspector>
  );
}
