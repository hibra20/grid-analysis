import assert from 'node:assert/strict';
import { test } from 'node:test';
import { heldResult } from '../heldResult.ts';

const last = { context: 'filter|line-1', t: 3600, data: 'values at 01:00' };

test('a time step keeps the last result of the same context on screen', () => {
  assert.equal(heldResult(last, 'filter|line-1'), 'values at 01:00');
});

test('another element or filter never shows the values of the previous one', () => {
  assert.equal(heldResult(last, 'filter|line-2'), null);
  assert.equal(heldResult(null, 'filter|line-1'), null);
});
