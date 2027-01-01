import test from 'node:test';
import assert from 'node:assert/strict';
import { latestStages, networkAt, showVariations, stageMarks, variationSummary, variedElements, variedNodes, type MapVariations } from '../map/mapVariations.ts';

const variations: MapVariations = {
  stages: [{ t: 100, label: 'Bau/1' }, { t: 200, label: 'Bau/2' }],
  objects: [
    { layers: ['new'], name: 'Neu', class_name: 'ElmLne', states: [[null, 100, 'not_built', 'Bau/1']] },
    { layers: ['temporary', 'temporary-2'], name: 'Provisorium', class_name: 'ElmLne', states: [[null, 100, 'not_built', 'Bau/1'], [200, null, 'removed', 'Bau/2']] },
    { layers: ['off'], name: 'Aus', class_name: 'ElmTr2', states: [[200, 300, 'out_of_service', 'Bau/2']] },
  ],
  not_drawn: [], not_drawn_total: 0,
};
const at = (t: number | null) => Object.fromEntries(networkAt(variations, t).layers);

test('a state holds from its start up to, not including, its end', () => {
  assert.deepEqual(at(99), { new: 'not_built', temporary: 'not_built', 'temporary-2': 'not_built' });
  assert.deepEqual(at(100), {});
  assert.deepEqual(at(200), { temporary: 'removed', 'temporary-2': 'removed', off: 'out_of_service' });
  assert.deepEqual(at(300), { temporary: 'removed', 'temporary-2': 'removed' });
});

test('without a time the whole drawing stays', () => {
  assert.deepEqual(at(null), {});
  assert.equal(variationSummary(networkAt(variations, null)), '');
});

test('the summary counts equipment, not drawn layers, and names the stages in force', () => {
  const state = networkAt(variations, 200);
  assert.equal(variationSummary(state), '1 zurückgebaut · 1 außer Betrieb');
  assert.deepEqual(state.inForce.map(stage => stage.label), ['Bau/1', 'Bau/2']);
  assert.equal(state.next, null);
  assert.equal(networkAt(variations, 150).next?.label, 'Bau/2');
});

test('stages of the same time are named together', () => {
  const stages = [{ t: 1, label: 'x' }, { t: 2, label: 'a' }, { t: 2, label: 'b' }];
  assert.equal(latestStages(networkAt({ ...variations, stages }, 2)), 'a, b');
  assert.equal(latestStages(networkAt({ ...variations, stages }, 0)), '');
});

test('only matched layers give an element index', () => {
  const found = variedElements(networkAt(variations, 200), { off: 4, temporary: 7, other: 1 });
  assert.deepEqual([...found.absent], [7]);
  assert.deepEqual([...found.off], [4]);
  assert.equal(variedElements(null, { off: 4 }).off.size, 0);
});

test('the drawing is marked, and unmarked when the equipment is there again', () => {
  const node = (id: string) => {
    const attributes = new Map<string, string>();
    return { id, getAttribute: (k: string) => attributes.get(k) ?? null, setAttribute: (k: string, v: string) => { attributes.set(k, v); },
      removeAttribute: (k: string) => { attributes.delete(k); } };
  };
  const drawn = ['new', 'off', 'untouched'].map(node);
  const nodes = variedNodes({ querySelectorAll: () => drawn } as unknown as SVGSVGElement, variations);
  assert.deepEqual([...nodes.keys()], ['new', 'off']);
  const marks = () => drawn.map(item => item.getAttribute('data-variation'));
  showVariations(nodes, networkAt(variations, 50));
  assert.deepEqual(marks(), ['absent', null, null]);
  showVariations(nodes, networkAt(variations, 200));
  assert.deepEqual(marks(), [null, 'off', null]);
  showVariations(nodes, null);
  assert.deepEqual(marks(), [null, null, null]);
});

test('a stage is marked at the first study time at which it is in force', () => {
  const stages = [{ t: 5, label: 'before' }, { t: 15, label: 'a' }, { t: 20, label: 'b' }, { t: 30, label: 'c' }, { t: 31, label: 'after' }];
  assert.deepEqual(stageMarks(stages, [10, 20, 30]), [{ at: 0.5, label: 'a, b' }, { at: 1, label: 'c' }]);
  assert.deepEqual(stageMarks(stages, [10]), []);
});
