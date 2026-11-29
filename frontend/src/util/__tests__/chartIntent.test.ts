import test from "node:test";
import assert from "node:assert/strict";
import { chartIntentHref, consumeChartIntent } from "../chartIntent.ts";
import { workspaceHref } from "../workspaces.ts";

test("matrix chart handoff is local, scoped to its analysis, and consumed once", () => {
  const values = new Map<string, string>();
  Object.defineProperty(globalThis, "sessionStorage", {
    value: {
      getItem: (k: string) => values.get(k) ?? null,
      setItem: (k: string, v: string) => values.set(k, v),
      removeItem: (k: string) => values.delete(k),
    },
    configurable: true,
  });
  const href = chartIntentHref(
    "?analysis=analysis-a&view=intelligence&t=900",
    "analysis-a",
    ["element-a", "element-a"],
    ["case-a", "case-b"],
    "loading",
  );
  assert.ok(href);
  const url = new URL(href, "http://localhost"),
    token = url.searchParams.get("chart_request");
  assert.equal(url.pathname, "/charts");
  assert.equal(url.searchParams.get("t"), "900");
  assert.equal(consumeChartIntent(token, "analysis-b"), null);
  const chart = consumeChartIntent(token, "analysis-a");
  assert.equal(chart?.templateId, "scenario-timeseries");
  assert.deepEqual(chart?.config.elementIds, ["element-a"]);
  assert.deepEqual(chart?.config.scenarioIds, ["case-a", "case-b"]);
  assert.equal(chart?.config.elementMode, "selected");
  assert.equal(consumeChartIntent(token, "analysis-a"), null);
});

test("chart handoff rejects oversized selections instead of silently dropping equipment", () => {
  assert.equal(
    chartIntentHref(
      "",
      null,
      Array.from({ length: 65 }, (_, i) => String(i)),
      ["case"],
      "loading",
    ),
    null,
  );
  assert.equal(chartIntentHref("", null, [], ["case"], "loading"), null);
});

test("all entry points use the central route configuration and preserve simulation context", () => {
  const query = "?analysis=a&scenario=s&t=900&element=e";
  assert.ok(workspaceHref("intelligence", query).startsWith("/intelligence?"));
  assert.ok(workspaceHref("network", query).startsWith("/network?"));
  assert.ok(workspaceHref("charts", query).startsWith("/charts?"));
  assert.ok(workspaceHref("contingencies", query).startsWith("/?"));
  assert.equal(
    new URL(
      workspaceHref("network", query),
      "http://localhost",
    ).searchParams.get("t"),
    "900",
  );
});
