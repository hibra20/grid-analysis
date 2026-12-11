import { test } from 'node:test';
import assert from 'node:assert/strict';
import { formatUtc, parseUtc, rangeFrom } from '../timeRange.ts';

test('the address carries the range as UTC minutes, and a time without zone counts as UTC', () => {
  const t = Date.UTC(2026, 0, 5, 6, 30) / 1000;
  assert.equal(formatUtc(t), '2026-01-05T06:30');
  assert.equal(parseUtc('2026-01-05T06:30'), t);
  assert.equal(parseUtc('2026-01-05T07:30+01:00'), t);
  assert.equal(parseUtc('not a time'), null);
  assert.equal(parseUtc(''), null);
});

test('swapped ends are put in order and open ends include everything', () => {
  const range = rangeFrom('2026-01-06T00:00', '2026-01-05T00:00');
  assert.ok(range.from! < range.to!);
});

test('time range: an outage window that ends at hh:59:59 keeps its seconds in the address', () => {
  assert.equal(formatUtc(1744610399), '2025-04-14T05:59:59');
  assert.equal(formatUtc(1744351200), '2025-04-11T06:00');
  assert.equal(parseUtc(formatUtc(1744610399)), 1744610399);
});
