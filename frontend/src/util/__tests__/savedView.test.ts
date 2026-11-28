import test from 'node:test';
import assert from 'node:assert/strict';
import { loadLocalView } from '../savedView.ts';

test('restoring a view removes retired charts and requires explicit equipment for loading changes', (t) => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'localStorage', previous);
    else Reflect.deleteProperty(globalThis, 'localStorage');
  });
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: () => JSON.stringify({ v: 1, series: [], charts: [
      { id: 'old', templateId: 'across-overload-time', config: { sourceKeys: [] } },
      { id: 'change', templateId: 'across-delta', config: { sourceKeys: [], elementMode: 'auto', elementIds: ['L1'] } },
      { id: 'loading', templateId: 'across-loading-range', config: { sourceKeys: [] } },
    ] }),
  } });
  const restored = loadLocalView();
  assert.deepEqual(restored?.charts.map(chart => chart.id), ['change', 'loading']);
  assert.equal(restored?.charts[0].config.elementMode, 'selected');
  assert.deepEqual(restored?.charts[0].config.elementIds, ['L1']);
});
