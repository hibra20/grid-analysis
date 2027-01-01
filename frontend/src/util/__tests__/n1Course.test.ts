import test from 'node:test';
import assert from 'node:assert/strict';
import { courseBuckets, courseLine, worstTimes } from '../n1Course.ts';
import type { N1CoursePoint } from '../../api/views.ts';

const at = (iso: string, over: Partial<N1CoursePoint> = {}): N1CoursePoint => ({
  t: Date.parse(iso) / 1000, low: null, low_element: null, low_contingency: null, high: null, high_element: null, high_contingency: null,
  violations: 0, elements: 0, contingencies: 0, calculated: 10, not_converged: 0, ...over,
});

test('buckets use UTC and count only study times with a load-flow solution', () => {
  const points = [
    at('2026-03-02T06:15:00Z', { high: 120, violations: 3 }), // Monday
    at('2026-03-03T06:45:00Z', { high: 90 }),
    at('2026-03-03T06:50:00Z', { not_converged: 10 }),
    at('2026-04-05T23:00:00Z'), // Sunday
  ];
  const hours = courseBuckets(points, 'hour');
  assert.deepEqual(hours.map(b => [b.label, b.times, b.judged, b.high, b.share]), [['06:00', 3, 2, 120, 0.5], ['23:00', 1, 1, null, 0]]);
  assert.deepEqual(courseBuckets(points, 'weekday').map(b => b.label), ['Mon', 'Tue', 'Sun']);
  assert.deepEqual(courseBuckets(points, 'month').map(b => b.label), ['Mar', 'Apr']);
});

test('a bucket without any solution has no share, not zero', () => {
  assert.equal(courseBuckets([at('2026-03-02T06:00:00Z', { not_converged: 10 })], 'hour')[0].share, null);
});

test('the line breaks where the study times are interrupted', () => {
  const points = [at('2026-03-02T00:00:00Z', { high: 1 }), at('2026-03-02T01:00:00Z', { high: 2 }), at('2026-03-02T09:00:00Z', { high: 3 })];
  assert.deepEqual(courseLine(points, p => p.high, 3600).map(p => p[1]), [1, 2, null, 3]);
  assert.equal(courseLine(points, p => p.high, null).length, 3);
});

test('worst times: only those beyond a limit, highest loading first', () => {
  const points = [at('2026-03-02T00:00:00Z', { high: 101, violations: 1 }), at('2026-03-02T01:00:00Z', { high: 99 }), at('2026-03-02T02:00:00Z', { high: 130, violations: 1 })];
  assert.deepEqual(worstTimes(points, 'loading').map(p => p.high), [130, 101]);
});
