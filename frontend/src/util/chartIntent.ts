import type { DashboardChartConfig } from "./dynamicCharts";

const KEY = "gridlens-chart-intent";
export interface ChartIntent {
  version: 1;
  token: string;
  analysis: string | null;
  elements: string[];
  scenarios: string[];
  metric: "loading" | "voltage";
}
export function chartIntentHref(
  search: string,
  analysis: string | null,
  elements: string[],
  scenarios: string[],
  metric: ChartIntent["metric"],
): string | null {
  const uniqueElements = [...new Set(elements)],
    uniqueScenarios = [...new Set(scenarios)];
  if (
    !uniqueElements.length ||
    uniqueElements.length > 64 ||
    uniqueScenarios.length > 64
  )
    return null;
  const intent: ChartIntent = {
    version: 1,
    token: crypto.randomUUID(),
    analysis,
    elements: uniqueElements,
    scenarios: uniqueScenarios,
    metric,
  };
  try {
    sessionStorage.setItem(KEY, JSON.stringify(intent));
  } catch {
    return null;
  }
  const query = new URLSearchParams(search);
  query.set("view", "charts");
  query.set("chart_request", intent.token);
  if (intent.scenarios.length)
    query.set("comparisons", JSON.stringify(intent.scenarios));
  return `/charts?${query}`;
}
export function consumeChartIntent(
  token: string | null,
  analysis: string | null,
): DashboardChartConfig | null {
  if (!token) return null;
  try {
    const intent = JSON.parse(
      sessionStorage.getItem(KEY) ?? "null",
    ) as ChartIntent | null;
    if (
      !intent ||
      intent.version !== 1 ||
      intent.token !== token ||
      intent.analysis !== analysis ||
      !Array.isArray(intent.elements) ||
      !intent.elements.length ||
      intent.elements.length > 64 ||
      !intent.elements.every((id) => typeof id === "string") ||
      !Array.isArray(intent.scenarios) ||
      intent.scenarios.length > 64 ||
      !intent.scenarios.every((id) => typeof id === "string") ||
      !["loading", "voltage"].includes(intent.metric)
    )
      return null;
    sessionStorage.removeItem(KEY);
    return {
      id: `intelligence-${intent.token}`,
      templateId: "scenario-timeseries",
      config: {
        sourceKeys: [],
        elementMode: "selected",
        elementIds: intent.elements,
        scenarioIds: intent.scenarios,
        metric: intent.metric,
        highlightViolations: true,
      },
    };
  } catch {
    return null;
  }
}
