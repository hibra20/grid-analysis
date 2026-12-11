import test from 'node:test';
import assert from 'node:assert/strict';
import { qualityRows, stepUnit, summariseQuality } from '../resultQuality.ts';
import type { RunQuality } from '../across/acrossScenarios.ts';

const run = (id: string, steps: number, failed: number | null, missing = 0): RunQuality => ({
  run_id: id, steps, converged: failed === null ? null : steps - failed, not_converged: failed,
  not_converged_times: [], steps_with_missing: missing, step_seconds: 3600, first: 0, last: (steps - 1) * 3600,
});

test('the shared reference run is listed once, every case run once', () => {
  const rows = qualityRows([
    { id: 'a', name: 'A', quality: { REF: run('ref', 8760, 0), OUTAGE: run('a', 8760, 3, 5) } },
    { id: 'b', name: 'B', quality: { REF: run('ref', 8760, 0), OUTAGE: run('b', 8760, 0) } },
  ], (id) => (id === 'a' ? 'S01' : 'S02'));
  assert.deepEqual(rows.map((r) => `${r.code}:${r.kind}`), ['REF:REF', 'S01:OUTAGE', 'S02:OUTAGE']);
  const summary = summariseQuality(rows);
  assert.equal(summary.steps, 3 * 8760);
  assert.equal(summary.notConverged, 3);
  assert.equal(summary.converged, 3 * 8760 - 3);
  assert.equal(summary.affectedRuns, 1);
  assert.equal(summary.stepsWithMissing, 5);
  assert.equal(summary.tone, 'warning');
});

test('runs without recorded convergence are not counted as converged', () => {
  const rows = qualityRows([{ id: 'a', name: 'A', quality: { REF: run('r', 10, null), OUTAGE: null } }], () => 'S01');
  const summary = summariseQuality(rows);
  assert.equal(summary.judged, 0);
  assert.equal(summary.tone, 'unknown');
  assert.equal(summariseQuality(qualityRows([{ id: 'a', name: 'A', quality: { REF: run('r', 10, 0), OUTAGE: run('o', 10, 0) } }], () => 'S01')).tone, 'ok');
});

test('step units', () => {
  assert.equal(stepUnit(3600), 'hours');
  assert.equal(stepUnit(900), 'time steps (15 min)');
  assert.equal(stepUnit(null), 'time steps');
});
