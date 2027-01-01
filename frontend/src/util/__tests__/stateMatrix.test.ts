import test from 'node:test';
import assert from 'node:assert/strict';

import { stateMatrix, type ChangeStatus, type N1Change, type N1States } from '../stateMatrix.ts';
import type { AcrossCell, AcrossLine } from '../across/acrossScenarios.ts';

const cell = (value: number, base: number): AcrossCell => ({ outaged: false, value, window_base: base, delta: value - base, delta_up: value - base, lodf: null, hours_over: null,
  exceedance: value > 100 ? { new: base > 100 ? null : value - 100, worse: base > 100 ? value - base : null, unreferenced: 0, ref_beyond: base > 100 } : null });
const line = (id: string, c: AcrossCell): AcrossLine => ({ id, name: id, class_name: null, type: 'line', grid: 'G', base: null, cells: { s: c } });
const counts = { new: 0, worsened: 0, not_comparable: 0, pre_existing: 0, improved: 0, resolved: 0 };
const change = (name: string, status: ChangeStatus, before: number | null, after: number | null): N1Change =>
  ({ name, grid: 'G', status, contingency: 'K', t: 0, before, after, limit: 100, counts: { ...counts, [status]: 1 } });
const changes = (...found: N1Change[]) => Object.fromEntries(found.map((c) => [c.name, c]));
const n1 = (posts: Record<string, number>) => ({
  available: true,
  elements: Object.fromEntries(Object.entries(posts).map(([id, post]) => [id, { name: id, grid: 'G', post, limit: 100, contingency: 'K', t: 0 }])),
});

test('state matrix: each state on its own, the arrows compare the same element', () => {
  const lines = [line('A', cell(120, 90)), line('B', cell(105, 105)), line('C', cell(80, 110))];
  const states: N1States = { 'n-1': n1({ B: 115, C: 112 }), "(n-1)'": n1({ A: 130, B: 125 }),
    changes: changes(change('A', 'new', null, 130), change('B', 'worsened', 115, 125), change('C', 'resolved', 112, null)) };
  const { states: s, comparisons: c } = stateMatrix('s', lines, [], states);
  assert.deepEqual(s.ref.entries.map((e) => e.id), ['B', 'C']);
  assert.deepEqual(s.planning.entries.map((e) => e.id), ['A', 'B']);
  assert.deepEqual(c.outage.worse.map((e) => e.id), ['A'], 'A caused; B not worse at the same time');
  assert.deepEqual(c.outage.better.map((e) => e.id), ['C']);
  assert.deepEqual(c.contingency.worse.map((e) => e.id).sort(), ['A', 'B'], 'A new, B 115 → 125');
  assert.deepEqual(c.contingency.better.map((e) => e.id), ['C'], 'C resolved');
  assert.deepEqual(c.refVertical.worse.map((e) => e.id), [], 'B and C are critical in n-0 already');
  assert.deepEqual(c.planningVertical.worse.map((e) => e.id), []);
});

test('state matrix: a sweep that was not calculated is not comparable, never within limits', () => {
  const { states, comparisons } = stateMatrix('s', [line('A', cell(50, 50))], [], null);
  assert.equal(states.n1.available, false);
  assert.equal(comparisons.contingency.available, false);
});

test('state matrix: equipment the scenario switches off is no n-1 finding', () => {
  const states: N1States = { 'n-1': n1({ X: 140, B: 115 }), "(n-1)'": n1({ B: 115 }),
    changes: changes(change('X', 'resolved', 140, null), change('B', 'pre_existing', 115, 115)) };
  const { comparisons } = stateMatrix('s', [line('B', cell(90, 90))], [], states, ['X']);
  assert.deepEqual(comparisons.contingency.better.map((e) => e.id), [], 'X is out of service, not resolved');
  assert.deepEqual(comparisons.contingency.worse, [], 'B is unchanged');
});

test('state matrix: contingency figures of the server reach the row; an older server leaves them empty', () => {
  const states: N1States = { 'n-1': n1({ B: 115 }), "(n-1)'": n1({}), changes: {} };
  states['n-1'].elements.B = { ...states['n-1'].elements.B, pre: 80, hours_over: 4, contingencies: 3 };
  const [row] = stateMatrix('s', [], [], states).states.n1.entries;
  assert.deepEqual([row.figures!.pre, row.figures!.contingencyHours, row.figures!.contingencyCount], [80, 4, 3]);
  const [older] = stateMatrix('s', [], [], { 'n-1': n1({ B: 115 }), "(n-1)'": n1({}), changes: {} }).states.n1.entries;
  assert.deepEqual([older.figures!.pre, older.figures!.contingencyHours, older.figures!.contingencyCount], [null, null, null]);
});

test('state matrix: every listed equipment carries the figures of its table row', () => {
  const states: N1States = { 'n-1': n1({ B: 115 }), "(n-1)'": n1({ B: 125 }), changes: changes(change('B', 'worsened', 115, 125)) };
  const { comparisons: c, states: s } = stateMatrix('s', [line('A', cell(120, 90)), line('B', cell(90, 90))], [], states);
  const [caused] = c.outage.worse;
  assert.deepEqual([caused.kind, caused.grid, caused.before, caused.after, caused.unit, caused.finding], ['Line', 'G', 90, 120, '%', 'caused']);
  const [worse] = c.contingency.worse;
  assert.deepEqual([worse.before, worse.after, worse.contingency, worse.finding], [115, 125, 'K', 'worse']);
  assert.deepEqual([s.n1.entries[0].before, s.n1.entries[0].after], [null, 115]);
  const runs = caused.figures!;
  assert.deepEqual([runs.refMax, runs.outMax, runs.excess, runs.limit, runs.delta], [90, 120, 20, '100.0 %', 30]);
  assert.deepEqual([worse.figures!.limit, worse.figures!.excess, worse.figures!.time], ['100.0 %', 25, 0]);
});

test('state matrix: the sweeps are compared pair by pair, not by their highest values', () => {
  // The highest loading is the same in both sweeps, but another contingency overloads the branch only in (n-1)'.
  const states: N1States = { 'n-1': n1({ B: 130 }), "(n-1)'": n1({ B: 130 }),
    changes: changes({ ...change('B', 'new', null, 110), contingency: 'K2', t: 3600 }, change('D', 'not_comparable', null, 120)) };
  const { contingency } = stateMatrix('s', [], [], states).comparisons;
  const [row] = contingency.worse;
  assert.deepEqual([row.id, row.contingency, row.before, row.after, row.figures!.time], ['B', 'K2', null, 110, 3600]);
  assert.equal(row.figures!.pre, null, 'the loading before belongs to the other pair');
  assert.deepEqual(contingency.open.map((e) => e.id), ['D']);
  assert.equal(stateMatrix('s', [], [], { ...states, changes: null }).comparisons.contingency.available, false);
});
