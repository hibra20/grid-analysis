import test from 'node:test';
import assert from 'node:assert/strict';
import { activeCount, applyColumnFilters, distinctValues, isActive, type ColumnDef } from '../columnFilter.ts';

interface Row { name: string; grid: string | null; kv: number | null; value: number | null }
const rows: Row[] = [
  { name: 'Line L10', grid: 'North', kv: 380, value: 142.4 },
  { name: 'Line L2', grid: 'South', kv: 110, value: 91.9 },
  { name: 'Trafo T1', grid: 'North', kv: 220, value: null },
  { name: 'Line L3', grid: null, kv: 380, value: 120 },
];
const columns: ColumnDef<Row>[] = [
  { key: 'name', label: 'Element', type: 'text', value: (r) => r.name },
  { key: 'grid', label: 'Grid', type: 'text', value: (r) => r.grid },
  { key: 'kv', label: 'kV', type: 'number', value: (r) => r.kv },
  { key: 'value', label: 'Value', type: 'number', value: (r) => r.value },
];
const names = (result: Row[]) => result.map((r) => r.name).join(',');

test('no filter and no sort keeps the order', () => {
  assert.equal(names(applyColumnFilters(rows, columns, {}, null)), 'Line L10,Line L2,Trafo T1,Line L3');
  assert.equal(activeCount({ grid: {} }), 0);
});

test('a value checklist keeps only the ticked values, the empty cell included on request', () => {
  assert.equal(names(applyColumnFilters(rows, columns, { grid: { values: ['North'] } }, null)), 'Line L10,Trafo T1');
  assert.equal(names(applyColumnFilters(rows, columns, { grid: { values: ['North', ''] } }, null)), 'Line L10,Trafo T1,Line L3');
  assert.equal(names(applyColumnFilters(rows, columns, { grid: { values: [] } }, null)), '');
});

test('number ranges are inclusive and blanks can be excluded', () => {
  assert.equal(names(applyColumnFilters(rows, columns, { value: { min: 100 } }, null)), 'Line L10,Trafo T1,Line L3');
  assert.equal(names(applyColumnFilters(rows, columns, { value: { min: 100, blanks: false } }, null)), 'Line L10,Line L3');
  assert.equal(names(applyColumnFilters(rows, columns, { value: { min: 91.9, max: 120, blanks: false } }, null)), 'Line L2,Line L3');
  assert.ok(isActive({ blanks: false }));
});

test('columns combine with AND', () => {
  assert.equal(names(applyColumnFilters(rows, columns, { kv: { min: 380 }, grid: { values: ['North'] } }, null)), 'Line L10');
});

test('sorting is natural, numeric and keeps empty cells last', () => {
  assert.equal(names(applyColumnFilters(rows, columns, {}, { key: 'name', dir: 1 })), 'Line L2,Line L3,Line L10,Trafo T1');
  assert.equal(names(applyColumnFilters(rows, columns, {}, { key: 'value', dir: -1 })), 'Line L10,Line L3,Line L2,Trafo T1');
  assert.equal(names(applyColumnFilters(rows, columns, {}, { key: 'value', dir: 1 })), 'Line L2,Line L3,Line L10,Trafo T1');
});

test('the value list follows the other columns like Excel', () => {
  assert.deepEqual(distinctValues(rows, columns, {}, 'grid'), [{ value: 'North', count: 2 }, { value: 'South', count: 1 }, { value: '', count: 1 }]);
  assert.deepEqual(distinctValues(rows, columns, { kv: { min: 300 } }, 'grid'), [{ value: 'North', count: 1 }, { value: '', count: 1 }]);
  assert.deepEqual(distinctValues(rows, columns, {}, 'kv').map((v) => v.value), ['110', '220', '380']);
});
