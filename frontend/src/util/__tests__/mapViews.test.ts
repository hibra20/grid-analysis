import test from 'node:test';
import assert from 'node:assert/strict';
import { mapIn, mapNetworks, viewOf } from '../map/mapViews.ts';

const names = ['A - Geokarte', 'A - Single Line', 'B - Single Line', 'nord'];

test('both drawings of a data set are one network, a map of its own stays one', () => {
  assert.deepEqual(mapNetworks(names), [
    { label: 'A', views: { geo: 'A - Geokarte', plan: 'A - Single Line' }, names: ['A - Geokarte', 'A - Single Line'] },
    { label: 'B', views: { plan: 'B - Single Line' }, names: ['B - Single Line'] },
    { label: 'nord', views: {}, names: ['nord'] },
  ]);
  assert.deepEqual(names.map(viewOf), ['geo', 'plan', 'plan', null]);
});

test('an own map named like a data set is not mixed up with it', () => {
  assert.equal(mapNetworks(['A', 'A - Geokarte']).length, 2);
});

test('changing the network keeps the view where it exists', () => {
  const [a, b, own] = mapNetworks(names);
  assert.equal(mapIn(a, 'plan'), 'A - Single Line');
  assert.equal(mapIn(b, 'geo'), 'B - Single Line');
  assert.equal(mapIn(own, 'geo'), 'nord');
  assert.equal(mapIn(a, null), 'A - Geokarte');
});
