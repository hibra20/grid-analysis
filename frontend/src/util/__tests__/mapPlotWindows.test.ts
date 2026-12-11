import test from 'node:test';
import assert from 'node:assert/strict';
import { fitMapPlot } from '../map/mapPlotWindows.ts';

test('dragging cannot move a plot outside the map', () => {
  assert.deepEqual(fitMapPlot({ x: -40, y: 900, width: 400, height: 300 }, { width: 1000, height: 700 }),
    { x: 0, y: 400, width: 400, height: 300 });
});

test('fullscreen exit and narrow maps keep every edge of a plot reachable', () => {
  assert.deepEqual(fitMapPlot({ x: 800, y: 600, width: 900, height: 700 }, { width: 280, height: 240 }),
    { x: 0, y: 0, width: 280, height: 240 });
  assert.deepEqual(fitMapPlot({ x: 20, y: 20, width: 0, height: 0 }, { width: 800, height: 600 }),
    { x: 20, y: 20, width: 320, height: 280 });
});

test('an unmeasured or collapsed map never produces negative dimensions', () => {
  assert.deepEqual(fitMapPlot({ x: 100, y: 100, width: 500, height: 400 }, { width: 0, height: 0 }),
    { x: 0, y: 0, width: 0, height: 0 });
});
