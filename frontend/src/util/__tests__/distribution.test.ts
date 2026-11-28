import test from 'node:test';
import assert from 'node:assert/strict';

import {
  DEFAULT_DISTRIBUTION_SETTINGS,
  distributionParams,
  distributionViews,
  validDistributionSettings,
  type Distribution,
} from '../distribution.ts';

const data: Distribution = {
  metric: 'loading', unit: '%', limit: 100,
  classes: [{ label: '≤ 0', lower: null, upper: 0 }, { label: '(0, 100]', lower: 0, upper: 100 }, { label: '> 100', lower: 100, upper: null }],
  excess_classes: [{ label: '(0, 5]', lower: 0, upper: 5 }, { label: '> 5', lower: 5, upper: null }],
  cumulative: [50, 100], excess_cumulative: [0, 5],
  series: [
    { id: 'REF', name: 'REF', run_id: 'r', reference: null, elements: 1, step_hours: 1, expected_hours: 3, valued_hours: 3,
      missing_hours: 0, classes: [0, 2, 1], cumulative: [3, 1], excess_classes: [1, 0], excess_cumulative: [1, 0] },
    { id: 'S1', name: 'S1', run_id: 'o', reference: 'r', elements: 1, step_hours: 1, expected_hours: 3, valued_hours: 2,
      missing_hours: 1, classes: [0, 0, 2], cumulative: [2, 2], excess_classes: [0, 2], excess_cumulative: [2, 2] },
  ],
};

test('distribution: both ranges and both charts give two pairs in reading order', () => {
  const views = distributionViews(data, DEFAULT_DISTRIBUTION_SETTINGS);
  assert.deepEqual(views.map((view) => view.id), ['full-h', 'full-c', 'excess-h', 'excess-c']);
  assert.deepEqual(views[1].labels, ['> 50', '> 100']);
  assert.equal(views[0].series[0].reference, true);
  assert.deepEqual(views[2].series[1].values, [0, 2]);
});

test('distribution: one chart kind and one range leave the others out', () => {
  const views = distributionViews(data, { ...DEFAULT_DISTRIBUTION_SETTINGS, charts: 'cumulative', range: 'violation' });
  assert.deepEqual(views.map((view) => view.id), ['excess-c']);
});

test('distribution: invalid ranges are not sent', () => {
  assert.equal(validDistributionSettings(DEFAULT_DISTRIBUTION_SETTINGS), true);
  assert.equal(validDistributionSettings({ ...DEFAULT_DISTRIBUTION_SETTINGS, width: 0 }), false);
  assert.equal(validDistributionSettings({ ...DEFAULT_DISTRIBUTION_SETTINGS, hi: -1 }), false);
  assert.equal(validDistributionSettings({ ...DEFAULT_DISTRIBUTION_SETTINGS, width: 0.1 }), false, 'too many classes');
  assert.deepEqual(Object.keys(distributionParams({ ...DEFAULT_DISTRIBUTION_SETTINGS, metric: 'voltage' })).sort(),
                   ['excess_to', 'excess_width', 'hi', 'lo', 'metric', 'width']);
});

test('distribution: a click opens the class or threshold it was made on', () => {
  const views = distributionViews(data, DEFAULT_DISTRIBUTION_SETTINGS);
  assert.deepEqual(views[0].drill, { view: 'full', bounds: [[null, 0], [0, 100], [100, null]] });
  assert.deepEqual(views[1].drill.bounds, [[50, null], [100, null]], 'a curve point: everything above its threshold');
  assert.equal(views[2].drill.view, 'excess');
});
