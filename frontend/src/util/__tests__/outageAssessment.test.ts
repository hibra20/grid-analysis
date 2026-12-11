import test from 'node:test';
import assert from 'node:assert/strict';

import {
  assessScenario,
  causeCounts,
  causeOf,
  convergenceOf,
  equipmentKind,
  verdictCounts,
  voltageResult,
} from '../outageAssessment.ts';
import type { AcrossBus, AcrossBusCell, AcrossCell, AcrossLine, AcrossScenario } from '../across/acrossScenarios.ts';

const quality = (notConverged: number | null, missing = 0) => ({
  steps: 10, converged: notConverged === null ? null : 10 - notConverged, not_converged: notConverged, not_converged_times: [],
  steps_with_missing: missing, step_seconds: 3600, first: 0, last: 9 * 3600, convergence_source: 'solver' as const,
});
// Fully converged REF and OUTAGE runs: the precondition of any positive verdict.
const scenario: AcrossScenario = {
  id: 's', name: 'S', outages: [], outaged_element_ids: [], has_lodf: false, quality: { REF: quality(0), OUTAGE: quality(0) },
};
const cell = (value: number | null, base: number | null, outaged = false): AcrossCell => ({
  outaged, value, window_base: base, delta: value === null || base === null ? null : value - base, lodf: null, hours_over: null,
});
const line = (name: string, c: AcrossCell, type = 'line'): AcrossLine => ({ id: name, name, class_name: null, type, base: null, cells: { s: c } });
const bus = (limits: [number, number] | null, ref: [number, number], out: [number, number], unit = 'p.u.'): AcrossBus => ({
  id: 'b', name: 'SS', class_name: null, type: 'bus', unit, limits,
  cells: { s: { outaged: false, ref, out, hours_outside: null } as AcrossBusCell },
});

test('cause: new, aggravated and unchanged overloads are told apart', () => {
  assert.equal(causeOf(cell(95, 60)), null);
  assert.equal(causeOf(cell(105, 90)), 'caused');
  assert.equal(causeOf(cell(118, 104)), 'aggravated');
  assert.equal(causeOf(cell(104.5, 104)), 'preexisting');
  assert.equal(causeOf(cell(100, 60)), null); // exactly 100 % is not an overload
  assert.equal(causeOf(cell(130, 60, true)), null); // switched-off equipment has no verdict
  assert.equal(causeOf(cell(120, null)), 'unknown'); // no REF value: overload stands, cause is not known
  assert.equal(causeOf(cell(90, null)), null);
});

test('an overload without a REF value is never reported as caused by the outage nor as permissible', () => {
  const a = assessScenario(scenario, [line('L1', cell(120, null)), line('L2', cell(50, 50))]);
  assert.equal(a.verdict, 'unknown');
  assert.equal(a.caused, 0);
  assert.equal(a.unknownCause, 1);
  assert.match(a.reasons[0], /cause unknown/);
  // A proven caused overload elsewhere still decides the verdict.
  assert.equal(assessScenario(scenario, [line('L1', cell(120, null)), line('L2', cell(110, 60))]).verdict, 'not-permissible');
  const v = bus(null, [0.99, 1.02], [0.88, 1.02]);
  v.cells.s = { outaged: false, ref: null, out: [0.88, 1.02], hours_outside: null } as AcrossBusCell;
  assert.equal(voltageResult(v, v.cells.s).cause, 'unknown');
  assert.equal(assessScenario(scenario, [line('L1', cell(50, 50))], [v]).verdict, 'unknown');
});

test('equipment kinds cover lines, transformers and everything else', () => {
  assert.equal(equipmentKind('line'), 'line');
  assert.equal(equipmentKind('transformer'), 'transformer');
  assert.equal(equipmentKind('coupler'), 'other');
});

test('voltage in p.u. is judged against the configured band 0.90 to 1.10, whatever limits were stored', () => {
  const stored: [number, number] = [0.95, 1.05]; // must be ignored for p.u. results
  assert.equal(voltageResult(bus(stored, [0.99, 1.02], [0.98, 1.02]), undefined).state, 'unknown');
  const b1 = bus(stored, [0.99, 1.02], [0.93, 1.02]); // outside 0.95 but inside 0.90
  assert.equal(voltageResult(b1, b1.cells.s).state, 'ok');
  const b2 = bus(stored, [0.99, 1.02], [0.91, 1.02]);
  assert.equal(voltageResult(b2, b2.cells.s).state, 'near');
  const b3 = bus(stored, [0.99, 1.02], [0.88, 1.02]);
  assert.deepEqual([voltageResult(b3, b3.cells.s).state, voltageResult(b3, b3.cells.s).cause], ['violated', 'caused']);
  const b3o = bus(stored, [1.0, 1.04], [1.0, 1.107]); // overvoltage
  assert.equal(voltageResult(b3o, b3o.cells.s).state, 'violated');
  const b4 = bus(stored, [0.898, 1.02], [0.898, 1.02]);
  assert.equal(voltageResult(b4, b4.cells.s).cause, 'preexisting');
  const b5 = bus(stored, [0.898, 1.02], [0.87, 1.02]);
  assert.equal(voltageResult(b5, b5.cells.s).cause, 'aggravated');
});

test('voltage in kV uses the stored limits; without limits nothing is derived', () => {
  const kv = bus([360, 420], [380, 400], [350, 400], 'kV');
  assert.deepEqual([voltageResult(kv, kv.cells.s).state, voltageResult(kv, kv.cells.s).cause], ['violated', 'caused']);
  const none = bus(null, [380, 400], [300, 500], 'kV');
  assert.equal(voltageResult(none, none.cells.s).state, 'unknown');
});

test('verdict: not permissible when the outage causes an overload, naming the worst element', () => {
  const a = assessScenario(scenario, [line('L1', cell(128, 70)), line('L2', cell(60, 58))]);
  assert.equal(a.verdict, 'not-permissible');
  assert.equal(a.caused, 1);
  assert.match(a.reasons[0], /L1 128\.0 %/);
});

test('verdict: a pre-existing overload alone is only conditional', () => {
  const a = assessScenario(scenario, [line('L1', cell(104.5, 104)), line('L2', cell(50, 50))]);
  assert.equal(a.verdict, 'conditional');
  assert.equal(a.preexisting, 1);
});

test('verdict: pushed into the warning range is conditional, calm scenarios are permissible', () => {
  assert.equal(assessScenario(scenario, [line('L1', cell(85, 60))]).verdict, 'conditional');
  const calm = assessScenario(scenario, [line('L1', cell(70, 65)), line('T1', cell(40, 40), 'transformer')]);
  assert.equal(calm.verdict, 'permissible');
  assert.equal(calm.worst?.name, 'L1');
  assert.ok(Math.abs((calm.worst?.reserve ?? 0) - 30) < 1e-9);
});

test('verdict: voltage violation caused by the outage makes the scenario not permissible, transformers count like lines', () => {
  const v = assessScenario(scenario, [line('L1', cell(50, 50))], [bus([0.95, 1.05], [0.99, 1.02], [0.89, 1.02])]);
  assert.equal(v.verdict, 'not-permissible');
  assert.equal(v.voltageViolations, 1);
  const t = assessScenario(scenario, [line('T1', cell(112, 80), 'transformer')]);
  assert.equal(t.verdict, 'not-permissible');
});

test('the outaged equipment itself is never judged; a scenario without values is not assessable', () => {
  assert.equal(assessScenario(scenario, [line('L1', cell(null, null, true))]).verdict, 'unknown');
  const counts = verdictCounts([assessScenario(scenario, [line('L', cell(50, 50))]), assessScenario(scenario, [line('L', cell(120, 50))])]);
  assert.deepEqual(counts, { permissible: 1, conditional: 0, 'not-permissible': 1, unknown: 0 });
});

test('verdict: little thermal reserve left by the outage is conditional, but only when the outage causes it', () => {
  const pushedUp = assessScenario(scenario, [line('L1', cell(97, 60))]);
  assert.equal(pushedUp.verdict, 'conditional');
  assert.equal(pushedUp.lowReserve, 1);
  assert.match(pushedUp.reasons[0], /reserve < 5 pp/);
  // Already that high without the outage: not attributable to it.
  assert.equal(assessScenario(scenario, [line('L1', cell(97, 96))]).verdict, 'permissible');
});

test('high load without a REF value is reported as known load of unknown origin, not as an outage effect', () => {
  const high = assessScenario(scenario, [line('L1', cell(97, null))]);
  assert.deepEqual([high.lowReserve, high.pushedIntoWarning, high.highLoadUnknownCause], [0, 0, 1]);
  assert.equal(high.verdict, 'unknown');
  assert.match(high.reasons[0], /effect of the outage unknown/);
  assert.equal(assessScenario(scenario, [line('L1', cell(85, null))]).highLoadUnknownCause, 1);
  // A proven outage effect elsewhere still makes the scenario conditional.
  assert.equal(assessScenario(scenario, [line('L1', cell(97, null)), line('L2', cell(97, 60))]).verdict, 'conditional');
  assert.equal(assessScenario(scenario, [line('L1', cell(60, null))]).verdict, 'permissible');
});

test('cause counts tell outage-caused overloads from the load a branch already carried', () => {
  const l = line('L', cell(0, 0));
  l.cells = { a: cell(105, 90), b: cell(118, 104), c: cell(104.5, 104), d: cell(60, 60), e: cell(null, null, true) };
  assert.deepEqual(causeCounts(l, ['a', 'b', 'c', 'd', 'e', 'missing']), { caused: 2, preexisting: 1 });
  assert.deepEqual(causeCounts(l, []), { caused: 0, preexisting: 0 });
});

test('non-converged or incomplete results are never reported as permissible; real violations stay visible', () => {
  const calm = [line('L1', cell(50, 50))];
  assert.equal(assessScenario({ ...scenario, quality: { REF: quality(0), OUTAGE: quality(0) } }, calm).verdict, 'permissible');
  assert.equal(assessScenario({ ...scenario, quality: { REF: quality(0), OUTAGE: quality(3) } }, calm).verdict, 'unknown');
  assert.equal(assessScenario({ ...scenario, quality: { REF: quality(0, 2), OUTAGE: quality(0) } }, calm).verdict, 'unknown');
  assert.equal(assessScenario({ ...scenario, status: 'not_converged' }, calm).verdict, 'unknown');
  // Convergence not proven: no quality record, an older server, or a run without branch loading.
  for (const unproven of [
    { ...scenario, quality: undefined },
    { ...scenario, quality: { REF: null, OUTAGE: quality(0) } },
    { ...scenario, quality: { REF: quality(0), OUTAGE: quality(null) } },
  ]) {
    const a = assessScenario(unproven, calm);
    assert.equal(a.verdict, 'unknown');
    assert.equal(a.convergence, 'unassessable');
    assert.ok(a.reasons.some((r) => r.includes('Convergence not proven')));
  }
  assert.equal(assessScenario({ ...scenario, quality: undefined }, [line('L1', cell(120, 60))]).verdict, 'not-permissible');
  // A violation caused by the outage is a finding on its own, whatever else is missing.
  const overloaded = assessScenario({ ...scenario, quality: { REF: quality(0), OUTAGE: quality(3) } }, [line('L1', cell(120, 60))]);
  assert.equal(overloaded.verdict, 'not-permissible');
  assert.ok(overloaded.reasons.some((r) => r.includes('non-converged')));
});

test('without PowerFactory\'s convergence flag a calm scenario is not assessable; violations still count', () => {
  const derived = { ...quality(0), convergence_source: 'derived' as const };
  const unflagged = { ...scenario, quality: { REF: quality(0), OUTAGE: derived } };
  const a = assessScenario(unflagged, [line('L1', cell(50, 50))]);
  assert.equal(a.verdict, 'unknown');
  assert.equal(a.convergence, 'unassessable');
  assert.ok(a.reasons.some((r) => r.includes('not confirmed by PowerFactory')));
  // Older servers send no source at all: not proven either.
  const old = { ...quality(0), convergence_source: undefined };
  assert.equal(assessScenario({ ...scenario, quality: { REF: old, OUTAGE: old } }, [line('L1', cell(50, 50))]).verdict, 'unknown');
  assert.equal(assessScenario(unflagged, [line('L1', cell(120, 60))]).verdict, 'not-permissible');
  assert.equal(assessScenario(scenario, [line('L1', cell(50, 50))]).verdict, 'permissible');
});

test('cause: aggravation needs a coincident increase, not a larger maximum at another time', () => {
  // The window maximum rises from 104 to 118 %, but at the same time step the case is never higher than REF.
  const notAtTheSameTime: AcrossCell = { ...cell(118, 104), delta: -3, delta_up: 0, maxima_delta: 14 };
  assert.equal(causeOf(notAtTheSameTime), 'preexisting');
  // The maxima differ by 1 pp only, at the same time step the case is 12 pp higher.
  const atTheSameTime: AcrossCell = { ...cell(105, 104), delta: 12, delta_up: 12, maxima_delta: 1 };
  assert.equal(causeOf(atTheSameTime), 'aggravated');
});

test('voltage: aggravation needs a coincident drop below the band, not a lower minimum at another time', () => {
  const lowBus = (deltaDown: number | null): AcrossBus => {
    const b = bus([0.9, 1.1], [0.88, 1.0], [0.86, 1.0]);
    b.cells.s = { ...b.cells.s, delta_down: deltaDown, delta_up: 0 };
    return b;
  };
  // The minimum fell from 0.88 to 0.86, but at the same time step the case is never lower than REF.
  const same = lowBus(0);
  assert.equal(voltageResult(same, same.cells.s).cause, 'preexisting');
  // 0.03 p.u. lower than REF at the same time step: aggravated.
  const lower = lowBus(-0.03);
  assert.equal(voltageResult(lower, lower.cells.s).cause, 'aggravated');
});

test('quality: a time step the study expects but the run has no row for leaves the result incomplete', () => {
  const gap = { ...quality(0), expected_steps: 12, missing_steps: 2 };
  const withGap: AcrossScenario = { ...scenario, quality: { REF: quality(0), OUTAGE: gap } };
  assert.equal(convergenceOf(withGap), 'not-converged');
  assert.equal(convergenceOf({ ...scenario, quality: { REF: quality(0), OUTAGE: { ...gap, missing_steps: 0 } } }), 'converged');
});
