import test from 'node:test';
import assert from 'node:assert/strict';
import { NO_MAP_FILTER, figmaGroupName, kindOf, mapFacets, mapFilterMask, readMapFilter, writeMapFilter, type MapElement, type MapFilter } from '../map/mapFilter.ts';

const elements: MapElement[] = [
  ['a', 'LK1 Nord', 'North', 380, 'ElmLne'],
  ['b', 'LK2', 'North', 220, 'ElmLne'],
  ['c', 'Transformer T1', 'South', 380, 'ElmTr2'],
  ['d', 'Busbar B1', 'South', 380, 'ElmTerm'],
  ['e', 'Generator G1', null, 20, 'ElmSym'],
  ['f', 'Unknown', 'North', null, null],
];
const mask = (filter: Partial<MapFilter>) => {
  const result = mapFilterMask(elements, { ...NO_MAP_FILTER, ...filter });
  return result && elements.filter((_e, i) => result[i]).map((e) => e[0]).join('');
};

test('no filter keeps everything without building a mask', () => {
  assert.equal(mapFilterMask(elements, NO_MAP_FILTER), null);
  assert.equal(mapFilterMask(elements, { ...NO_MAP_FILTER, mode: 'dim' }), null);
});

test('voltage levels, kinds, grids and names combine with AND', () => {
  assert.equal(mask({ kv: [380] }), 'acd');
  assert.equal(mask({ kv: [380, 220] }), 'abcd');
  assert.equal(mask({ kinds: ['line'] }), 'ab');
  assert.equal(mask({ kv: [380], kinds: ['line', 'busbar'] }), 'ad');
  assert.equal(mask({ grids: ['North'] }), 'abf');
  assert.equal(mask({ grids: [''] }), 'e');
  assert.equal(mask({ query: 'LK*' }), 'ab');
  assert.equal(mask({ query: 'LK*', kv: [380] }), 'a');
  assert.equal(mask({ query: 'LK*, -LK2' }), 'a');
});

test('Figma groups filter by chip and by name pattern', () => {
  const groups = [['Netzkarte', 'Leitungen 380', 'LK1'], ['Netzkarte', 'Leitungen 220', 'LK2'], ['Netzkarte', 'Leitungen 380', 'LK1'], [], [], []];
  const by = (filter: Partial<MapFilter>) => {
    const result = mapFilterMask(elements, { ...NO_MAP_FILTER, ...filter }, groups);
    return result && elements.filter((_e, i) => result[i]).map((e) => e[0]).join('');
  };
  assert.equal(by({ groups: ['LK1'] }), 'ac');
  assert.equal(by({ groups: ['LK1', 'LK2'] }), 'abc');
  assert.equal(by({ groups: ['Leitungen 220'] }), 'b');
  assert.equal(by({ query: 'LK1' }), 'ac');
  assert.equal(by({ query: 'LK*', kinds: ['transformer'] }), 'c');
  assert.deepEqual(mapFacets(elements, groups).groups, [['Leitungen 220', 1], ['Leitungen 380', 2], ['LK1', 2], ['LK2', 1], ['Netzkarte', 3]]);
});

test('Figma group ids are shown with spaces', () => {
  assert.equal(figmaGroupName('Leitungen_380'), 'Leitungen 380');
  const ids = new Set(['LK1', 'LK1_2', 'LK1_3', 'Werke_380', 'Werke_220', 'Leitungen_380']);
  assert.equal(figmaGroupName('LK1_2', ids), 'LK1');
  assert.equal(figmaGroupName('LK1_3', ids), 'LK1');
  assert.equal(figmaGroupName('Werke_380', ids), 'Werke 380');
  assert.equal(figmaGroupName('Leitungen_380', ids), 'Leitungen 380');
});

test('classes map to equipment kinds', () => {
  assert.equal(kindOf('ElmTr3'), 'transformer');
  assert.equal(kindOf('ElmPvsys'), 'plant');
  assert.equal(kindOf(undefined), 'other');
});

test('facets list what the map contains', () => {
  const facets = mapFacets(elements);
  assert.deepEqual(facets.kv, [[380, 3], [220, 1], [20, 1]]);
  assert.deepEqual(facets.kinds.map(([k]) => k), ['line', 'transformer', 'busbar', 'plant', 'other']);
  assert.deepEqual(facets.grids, [['', 1], ['North', 3], ['South', 2]]);
});

test('the filter round-trips through the URL', () => {
  const params = new Map<string, string | null>();
  const filter: MapFilter = { kv: [380, 220], kinds: ['line'], grids: ['North'], groups: ['LK1', 'Leitungen 380'], query: 'LK*', mode: 'dim' };
  writeMapFilter(filter, (k, v) => params.set(k, v));
  assert.deepEqual(readMapFilter((k) => params.get(k) ?? null), filter);
  writeMapFilter(NO_MAP_FILTER, (k, v) => params.set(k, v));
  assert.deepEqual(readMapFilter((k) => params.get(k) ?? null), NO_MAP_FILTER);
});
