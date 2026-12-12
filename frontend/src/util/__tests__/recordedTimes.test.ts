import test from 'node:test';
import assert from 'node:assert/strict';
import { recordedDays, recordedPeriod } from '../recordedTimes.ts';

test('a stale future range opens actual samples instead of requesting nonexistent dates', () => {
  assert.deepEqual(recordedPeriod([0, 3600, 7200], { from: 999999, to: 9999999 }), { from: 0, to: 7200 });
});
test('period bounds snap inward to actual values and retain gaps', () => {
  assert.deepEqual(recordedPeriod([0, 3600, 10800], { from: 1, to: 10799 }), { from: 3600, to: 3600 });
  assert.deepEqual(recordedPeriod([0, 3600, 10800], { from: null, to: null }), { from: 0, to: 10800 });
  assert.deepEqual(recordedPeriod([], { from: 0, to: 5 }), { from: null, to: null });
});
test('the date choices omit days without samples and use UTC on negative epochs too', () => {
  assert.deepEqual(recordedDays([-1, 0, 1, 172800]), [
    { day: -1, start: 0, end: 1 }, { day: 0, start: 1, end: 3 }, { day: 2, start: 3, end: 4 },
  ]);
});
