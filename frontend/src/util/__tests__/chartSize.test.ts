import test from 'node:test';
import assert from 'node:assert/strict';
import { clampPlotHeight, plotHeight, DEFAULT_PLOT_HEIGHT } from '../chartSize.ts';

test('a plot has a readable default height and keeps a chosen one within bounds', () => {
  assert.equal(plotHeight(undefined), DEFAULT_PLOT_HEIGHT);
  assert.equal(plotHeight(700), 700);
  assert.equal(clampPlotHeight(10), 280);
  assert.equal(clampPlotHeight(99999), 2000);
});
test('a chart with many categories grows so that every row stays readable', () => {
  assert.equal(plotHeight(400, 5), 400);
  assert.equal(plotHeight(400, 100), 100 * 24 + 150);
});
