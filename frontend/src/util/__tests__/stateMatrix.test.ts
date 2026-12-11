import test from 'node:test';
import assert from 'node:assert/strict';

import { stateMatrix, type N1States } from '../stateMatrix.ts';
import type { AcrossCell, AcrossLine } from '../across/acrossScenarios.ts';

const cell = (value: number, base: number): AcrossCell => ({ outaged: false, value, window_base: base, delta: value - base, delta_up: value - base, lodf: null, hours_over: null });
const line = (id: string, c: AcrossCell): AcrossLine => ({ id, name: id, class_name: null, type: 'line', grid: 'G', base: null, cells: { s: c } });
const n1 = (posts: Record<string, number>) => ({
  available: true,
  elements: Object.fromEntries(Object.entries(posts).map(([id, post]) => [id, { name: id, grid: 'G', post, limit: 100, contingency: 'K', t: 0 }])),
});

test('state matrix: each state on its own, the arrows compare the same element', () => {
  const lines = [line('A', cell(120, 90)), line('B', cell(105, 104)), line('C', cell(80, 110))];
  const states: N1States = { 'n-1': n1({ B: 115, C: 112 }), "(n-1)'": n1({ A: 130, B: 125 }) };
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
  const states: N1States = { 'n-1': n1({ X: 140, B: 115 }), "(n-1)'": n1({ B: 115 }) };
  const { comparisons } = stateMatrix('s', [line('B', cell(90, 90))], [], states, ['X']);
  assert.deepEqual(comparisons.contingency.better.map((e) => e.id), [], 'X is out of service, not resolved');
});

test('state matrix: contingency figures of the server reach the row; an older server leaves them empty', () => {
  const states: N1States = { 'n-1': n1({ B: 115 }), "(n-1)'": n1({}) };
  states['n-1'].elements.B = { ...states['n-1'].elements.B, pre: 80, hours_over: 4, contingencies: 3 };
  const [row] = stateMatrix('s', [], [], states).states.n1.entries;
  assert.deepEqual([row.figures!.pre, row.figures!.contingencyHours, row.figures!.contingencyCount], [80, 4, 3]);
  const [older] = stateMatrix('s', [], [], { 'n-1': n1({ B: 115 }), "(n-1)'": n1({}) }).states.n1.entries;
  assert.deepEqual([older.figures!.pre, older.figures!.contingencyHours, older.figures!.contingencyCount], [null, null, null]);
});

test('state matrix: every listed equipment carries the figures of its table row', () => {
  const states: N1States = { 'n-1': n1({ B: 115 }), "(n-1)'": n1({ B: 125 }) };
  const { comparisons: c, states: s } = stateMatrix('s', [line('A', cell(120, 90)), line('B', cell(90, 90))], [], states);
  const [caused] = c.outage.worse;
  assert.deepEqual([caused.kind, caused.grid, caused.before, caused.after, caused.unit, caused.finding], ['Line', 'G', 90, 120, '%', 'caused']);
  const [worse] = c.contingency.worse;
  assert.deepEqual([worse.before, worse.after, worse.contingency, worse.finding], [115, 125, 'K', 'worse']);
  assert.deepEqual([s.n1.entries[0].before, s.n1.entries[0].after], [null, 115]);
  const runs = caused.figures!;
  assert.deepEqual([runs.refMax, runs.outMax, runs.excess, runs.limit, runs.delta], [90, 120, 20, '100.0 %', 30]);
  assert.deepEqual([worse.figures!.contingencyBefore, worse.figures!.excess, worse.figures!.time], ['K', 25, 0]);
});
