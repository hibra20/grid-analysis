import test from 'node:test';
import assert from 'node:assert/strict';

import { gridMatrix } from '../gridMatrix.ts';
import type { AcrossCell, AcrossLine, AcrossScenario } from '../across/acrossScenarios.ts';

const quality = { steps: 10, converged: 10, not_converged: 0, not_converged_times: [], steps_with_missing: 0,
  step_seconds: 3600, first: 0, last: 9 * 3600, convergence_source: 'solver' as const };
const scenario: AcrossScenario = { id: 's', name: 'S', outages: [], outaged_element_ids: [], has_lodf: false, quality: { REF: quality, OUTAGE: quality } };
const cell = (value: number, base: number): AcrossCell => ({ outaged: false, value, window_base: base, delta: value - base, delta_up: value - base, lodf: null, hours_over: null,
  exceedance: value > 100 ? { new: base > 100 ? null : value - 100, worse: base > 100 ? value - base : null, unreferenced: 0, ref_beyond: base > 100 } : null });
const line = (name: string, grid: string, c: AcrossCell): AcrossLine => ({ id: name, name, class_name: null, type: 'line', grid, base: null, cells: { s: c } });

test('grid matrix: an overload outside a grid is not in its verdict', () => {
  const rows = gridMatrix([scenario], [line('LA', 'North', cell(60, 50)), line('LB', 'South', cell(120, 60))]);
  assert.deepEqual(rows.map((row) => row.grid), ['North', 'South']);
  const north = rows[0].assessments.get('s')!;
  const south = rows[1].assessments.get('s')!;
  assert.equal(south.caused, 1);
  assert.equal(north.caused, 0);
  assert.notEqual(north.verdict, south.verdict);
});

test('grid matrix: equipment without a grid comes last', () => {
  const rows = gridMatrix([scenario], [line('L0', '', cell(50, 50)), line('LA', 'Alpha', cell(50, 50))]);
  assert.deepEqual(rows.map((row) => row.grid), ['Alpha', '']);
});
