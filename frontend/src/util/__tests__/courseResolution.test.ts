import test from 'node:test';
import assert from 'node:assert/strict';
import { courseResolution } from '../courseResolution.ts';
import type { ScenarioTimes, TimeColumns } from '../../api/views.ts';

const columns = (loading: (number | null)[], voltage: (number | null)[]): TimeColumns => ({
  loading_max: loading, loading_over: loading.map((v) => (v === null ? null : v > 100 ? 1 : 0)),
  voltage_min: voltage, voltage_max: voltage, voltage_outside: voltage.map(() => 0),
});
const H = 3600;
const course = (loading: (number | null)[], voltage: (number | null)[]): ScenarioTimes => ({
  scenario_id: 's', times: loading.map((_, i) => i * H), windows: [], critical: [], source: 'import', period: [0, (loading.length - 1) * H],
  outage: columns(loading, voltage), ref: columns(loading.map(() => null), voltage.map(() => null)), interval_steps: 1,
});

test('resolution buckets keep the maximum loading and the minimum voltage, never a mean', () => {
  const reduced = courseResolution(course([10, 90, 20, 30, 140, 40, 50, 60], [1.0, 0.92, 1.01, 1.0, 1.02, 0.97, 1.0, 1.0]), 240);
  assert.deepEqual(reduced.times, [0, 4 * H]);
  assert.deepEqual(reduced.outage.loading_max, [90, 140]);
  assert.deepEqual(reduced.outage.voltage_min, [0.92, 0.97]);
  assert.deepEqual(reduced.outage.voltage_max, [1.01, 1.02]);
  assert.equal(reduced.interval_steps, 4);
});

test('a bucket without any value stays null, and a measured 0 stays 0', () => {
  const reduced = courseResolution(course([null, null, 0, null], [null, null, null, null]), 120);
  assert.deepEqual(reduced.outage.loading_max, [null, 0]);
  assert.deepEqual(reduced.ref.loading_max, [null, null]);
  assert.deepEqual(reduced.outage.voltage_min, [null, null]);
});

test('native resolution returns the course unchanged', () => {
  const data = course([1, 2, 3], [1, 1, 1]);
  assert.equal(courseResolution(data, 0), data);
});
