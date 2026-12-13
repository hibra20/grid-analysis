import test from "node:test";
import assert from "node:assert/strict";
import {
  criticalEntries,
  intelligenceCell,
  nextStudyTime,
  seriesEvidence,
  timeConfidence,
  type IntelligenceRow,
} from "../scenarioIntelligence.ts";
import type { AcrossCell, AcrossScenario } from "../across/acrossScenarios.ts";
import { mapVoltageBounds } from "../map/mapHeat.ts";

const scenario: AcrossScenario = {
  id: "case-a",
  name: "Case A",
  outages: [],
  outaged_element_ids: [],
  has_lodf: false,
  status: "completed",
};
const native = (patch: Partial<AcrossCell> = {}): AcrossCell => ({
  value: 0,
  window_base: 0,
  delta: 0,
  outaged: false,
  lodf: null,
  hours_over: [0],
  ...patch,
});
const row = (cell: AcrossCell): IntelligenceRow => ({
  id: "line",
  name: "Line",
  type: "Leitung",
  grid: "North",
  kv: 110,
  line: {
    id: "line",
    name: "Line",
    type: "line",
    class_name: "ElmLne",
    base: 0,
    cells: { "case-a": cell, "case-b": native({ value: 70 }) },
  },
});

test("a measured zero, missing data and a planned switching flag remain independent", () => {
  const zero = intelligenceCell(
    row(native({ outaged: true })),
    scenario,
    "loading",
  );
  assert.equal(zero.value, 0);
  assert.equal(zero.planned, true);
  assert.equal(zero.partial, true);
  assert.notEqual(zero.tone, "ok");
  assert.notEqual(zero.label, "Geplant");
  const missing = intelligenceCell(
    row(native({ value: null })),
    scenario,
    "loading",
  );
  assert.equal(missing.value, null);
  assert.equal(missing.tone, "missing");
});

test("known limit violations remain visible despite incomplete convergence and planned switching", () => {
  const equipment = row(native({ value: 135, outaged: true }));
  const bad = { ...scenario, status: "not_converged" };
  const cell = intelligenceCell(equipment, bad, "loading");
  assert.equal(cell.tone, "severe");
  assert.equal(cell.excess, 35);
  assert.equal(cell.partial, true);
  assert.equal(criticalEntries([equipment], [bad], "loading").length, 1);
});

test("coincident native deltas are not replaced by a difference of maxima", () => {
  const equipment = row(
    native({
      value: 130,
      window_base: 90,
      delta: 12,
      maxima_delta: 40,
      delta_time: "2025-01-01T00:00:00Z",
    }),
  );
  assert.equal(intelligenceCell(equipment, scenario, "delta").value, 12);
  const comparison = intelligenceCell(equipment, scenario, "delta", "case-b");
  assert.equal(comparison.value, 60);
  assert.match(comparison.reason, /verschiedene Zeitpunkte/);
  assert.equal(comparison.referenceUnit, "%");
  const duration = intelligenceCell(equipment, scenario, "duration");
  assert.equal(duration.reference, null);
  assert.equal(duration.referenceUnit, "h");
});

test("voltage differences of extrema are never labelled as coincident differences", () => {
  const bus: IntelligenceRow = {
    id: "bus",
    name: "Bus",
    type: "Sammelschiene",
    grid: "North",
    kv: 110,
    bus: {
      id: "bus",
      name: "Bus",
      type: "bus",
      class_name: "ElmTerm",
      unit: "p.u.",
      limits: [0.9, 1.1],
      cells: {
        "case-a": {
          outaged: false,
          ref: [0.98, 1.02],
          out: [0.92, 1.08],
          hours_outside: 0,
          delta_down: -0.08,
        },
        "case-b": {
          outaged: false,
          ref: [0.98, 1.02],
          out: [0.95, 1.07],
          hours_outside: 0,
        },
      },
    },
  };
  const native = intelligenceCell(bus, scenario, "voltage_min");
  assert.equal(native.delta, -0.08);
  assert.equal(native.deltaKind, "coincident");
  const other = intelligenceCell(bus, scenario, "voltage_min", "case-b");
  assert.ok(Math.abs(other.delta! + 0.03) < 1e-12);
  assert.equal(other.deltaKind, "extrema");
});

test("complete N-1 recording is labelled as coverage and never as a safety verdict", () => {
  const sweep = {
    ...scenario,
    n1_quality: {
      "n-1": {
        status: "completed",
        reason: null,
        requested: 24,
        calculated: 24,
        missing: 0,
        unreadable_cells: 0,
        recording_limits: null,
      },
    },
  };
  const cell = intelligenceCell(
    {
      id: "n1",
      name: "N-1",
      type: "Szenario",
      grid: "",
      kv: null,
      summary: "n1",
    },
    sweep,
    "n1",
  );
  assert.equal(cell.tone, "info");
  assert.equal(cell.label, "24/24");
  assert.match(cell.reason, /kein Sicherheitsurteil/);
  assert.equal(
    intelligenceCell(
      {
        id: "n1",
        name: "N-1",
        type: "Szenario",
        grid: "",
        kv: null,
        summary: "n1",
      },
      scenario,
      "n1",
    ).value,
    null,
  );
});

test("economic native decimals and directional absolute energy remain separate from a safety colour", () => {
  const economics = {
    delivery: { source: "Stored CSV", quantity_kind: "delivered" },
    scenarios: [
      {
        id: scenario.id,
        scenario_eur: "-12.345678901",
        ref_eur: null,
        scenario_rows: 2,
        matched_rows: 0,
        scenario_energy: {
          absolute_mwh: "20",
          net_mwh: "0",
          up_mwh: "10",
          down_mwh: "10",
        },
      },
    ],
  };
  const total: IntelligenceRow = {
    id: "energy",
    name: "Energy",
    type: "Szenario",
    grid: "",
    kv: null,
    summary: "energy",
  };
  const energy = intelligenceCell(total, scenario, "energy", null, economics);
  assert.equal(energy.value, 20);
  assert.equal(energy.tone, "info");
  const cost = intelligenceCell(
    { ...total, summary: "cost" },
    scenario,
    "cost",
    null,
    economics,
  );
  assert.equal(cost.raw, "-12.345678901");
  assert.equal(cost.reference, null);
});

test("missing points and clock gaps split critical intervals; unknown steps do not create durations", () => {
  const points = [0, 900, 1800, 2700, 5400].map((t, i) => ({
    timestamp: new Date(t * 1000).toISOString(),
    value: [120, 130, null, 125, 140][i],
  }));
  const evidence = seriesEvidence(points, null, 100, 900);
  assert.deepEqual(
    evidence.episodes.map((e) => [e.start, e.end, e.points, e.hours]),
    [
      [0, 900, 2, 0.5],
      [2700, 2700, 1, 0.25],
      [5400, 5400, 1, 0.25],
    ],
  );
  assert.deepEqual(evidence.peak, { t: 5400, value: 140 });
  assert.ok(
    seriesEvidence(points, null, 100, null).episodes.every(
      (e) => e.hours === null,
    ),
  );
});

test("navigation uses stored steps, including sub-hour resolution and irregular gaps", () => {
  const times = [0, 900, 1800, 7200];
  assert.equal(nextStudyTime(times, 0, 1), 900);
  assert.equal(nextStudyTime(times, 1800, 1), 7200);
  assert.equal(nextStudyTime(times, 1500, -1), 900);
  assert.equal(nextStudyTime(times, 900, -1), 0);
  assert.equal(nextStudyTime(times, 7200, 1), null);
  assert.equal(nextStudyTime([], 0, 1), null);
});

test("kV and missing units never inherit a per-unit voltage band", () => {
  assert.deepEqual(mapVoltageBounds("kV", 210, 245), {
    lower: 210,
    upper: 245,
    margin: 0,
  });
  assert.deepEqual(mapVoltageBounds(null, null, null), {
    lower: null,
    upper: null,
    margin: 0,
  });
  const pu = mapVoltageBounds("p.u.", null, null);
  assert.ok(pu.lower !== null && pu.upper !== null && pu.lower < pu.upper);
});

test("a simulated time requires native solver evidence; finite values alone cannot confirm convergence", () => {
  const q = {
    run_id: "run",
    convergence_source: "solver" as const,
    steps: 3,
    converged: 2,
    not_converged: 1,
    not_converged_times: [900],
    steps_with_missing: 0,
    step_seconds: 900,
    first: 0,
    last: 1800,
  };
  const original = {
    ...scenario,
    quality: {
      REF: q,
      OUTAGE: { ...q, not_converged: 0, not_converged_times: [] },
    },
  };
  assert.equal(timeConfidence(original, 0), "confirmed");
  assert.equal(timeConfidence(original, 900), "not-converged");
  assert.equal(timeConfidence(original, 3600), "unconfirmed");
  assert.equal(timeConfidence(scenario, 0), "unconfirmed");
  assert.equal(
    timeConfidence(
      {
        ...original,
        quality: { REF: { ...q, convergence_source: "none" }, OUTAGE: q },
      },
      0,
    ),
    "unconfirmed",
  );
});

test("a quality cell without PowerFactory's convergence flag says that the flag is missing", () => {
  const q = {
    convergence_source: "none" as const,
    steps: 3,
    converged: null,
    not_converged: null,
    not_converged_times: [],
    steps_with_missing: 0,
    step_seconds: 900,
    first: 0,
    last: 1800,
  };
  const cell = intelligenceCell(
    { id: "q", name: "Konvergenz", type: "Netz", grid: "", kv: null, summary: "quality" },
    { ...scenario, quality: { REF: q, OUTAGE: q } },
    "quality",
  );
  assert.match(cell.reason, /kein Konvergenz-Flag \(b:noconv\)/);
});
