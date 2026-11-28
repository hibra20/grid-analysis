import test from 'node:test';
import assert from 'node:assert/strict';

import { CATEGORY_ORDER, CHART_TEMPLATES } from '../../components/charts/chartTemplates.ts';
import { filterByEquipment } from '../outageAssessment.ts';

const scenario = CHART_TEMPLATES.filter((t) => t.scenarioLevel);

test('the library consolidates variants into five categories', () => {
  assert.deepEqual(CATEGORY_ORDER, ['timeseries','distribution','correlation','scenarioEvaluation','economy']);
  const evaluation = scenario.filter(t => t.category === 'scenarioEvaluation');
  assert.deepEqual(evaluation.map(t=>t.kind).sort(), ['acrossLoading','acrossLodf','acrossVoltage','contingencyHeatmap','n1BeforeAfter','n1Flow','pareto'].sort());
  for (const template of evaluation) {
    assert.equal(template.arity,'none');
    assert.equal(template.needsScenarioOptions,true);
  }
  const retired=['anomaly-score','correlation-scatter-3d-view','aggregated-trend','across-delta','across-lodf-bars'];
  assert.ok(retired.every(id=>!CHART_TEMPLATES.some(t=>t.id===id)));
  for (const id of ['fan-profile','calendar-heatmap','ridgeline','ramp-rate','pareto-frontier','waterfall']) assert.ok(CHART_TEMPLATES.some(t=>t.id===id));
});

test('template ids are unique and every category is listed in the picker order', () => {
  const ids = CHART_TEMPLATES.map((t) => t.id);
  assert.equal(new Set(ids).size, ids.length);
  for (const template of CHART_TEMPLATES) assert.ok(CATEGORY_ORDER.includes(template.category), template.id);
});

test('equipment filter keeps lines, transformers or everything', () => {
  const items = [{ type: 'line' }, { type: 'transformer' }, { type: 'line' }, { type: 'coupler' }];
  assert.equal(filterByEquipment(items, 'all').length, 4);
  assert.equal(filterByEquipment(items, 'line').length, 2);
  assert.equal(filterByEquipment(items, 'transformer').length, 1);
});

test('every template works with loading and voltage data only', () => {
  for (const t of CHART_TEMPLATES) {
    assert.ok(t.measurements.every((m) => m === 'L' || m === 'U'), `${t.id} needs ${t.measurements.join('/')}`);
  }
  // The correlation charts stay.
  const ids = new Set(CHART_TEMPLATES.map((t) => t.id));
  for (const id of ['correlation-scatter', 'correlation-matrix']) assert.ok(ids.has(id), id);
});
