import test from 'node:test';
import assert from 'node:assert/strict';
import { drawnEnds, isCircuit, roadEnds } from '../map/mapRoad.ts';

test('only branches get a road: lines and transformers, not busbars, loads or plants', () => {
  for (const name of ['ElmLne', 'ElmTr2', 'ElmTr3', 'ElmZpu']) assert.equal(isCircuit(name), true, name);
  for (const name of ['ElmTerm', 'ElmLod', 'ElmSym', 'ElmCoup', null]) assert.equal(isCircuit(name), false, String(name));
});

test('the ends of a circuit are the busbars of its terminals that the map draws, each once', () => {
  const terminals = [
    { terminal: 'bus1', bus_id: 'a', bus_name: 'Bus 02', nominal_kv: 345 },
    { terminal: 'bus2', bus_id: 'b', bus_name: 'Bus 03', nominal_kv: null },
    { terminal: 'bus3', bus_id: 'a', bus_name: 'Bus 02', nominal_kv: 345 },
    { terminal: 'bus4', bus_id: 'not-drawn', bus_name: 'Bus 99', nominal_kv: 110 },
  ];
  assert.deepEqual(roadEnds(terminals, new Map([['a', 4], ['b', 7]])),
    [{ index: 4, label: 'Bus 02 · 345 kV' }, { index: 7, label: 'Bus 03' }]);
});

test('without connection data the ends are the busbars the drawn line stops at', () => {
  const busbars = [
    { index: 1, box: { x: 0, y: 0, width: 20, height: 4 } },
    { index: 2, box: { x: 100, y: 50, width: 20, height: 4 } },
    { index: 3, box: { x: 108, y: 58, width: 20, height: 4 } },
  ];
  // Both ends and a bend in the middle that touches nothing.
  assert.deepEqual(drawnEnds([{ x: 10, y: 5 }, { x: 60, y: 30 }, { x: 110, y: 53 }], busbars, 6), [1, 2]);
  assert.deepEqual(drawnEnds([{ x: 60, y: 30 }], busbars, 6), []);
});
