import test from 'node:test';
import assert from 'node:assert/strict';
import { paintVoltageLevels, voltageLevelOf, VOLTAGE_LEGEND } from '../map/voltageLevels.ts';

test('voltage levels: 380 kV red, 220 kV green, 110 kV blue, nearby real-world values fall into the same class', () => {
  assert.equal(voltageLevelOf(380)?.id, 'ehv');
  assert.equal(voltageLevelOf(400)?.id, 'ehv');
  assert.equal(voltageLevelOf(345)?.id, 'ehv');
  assert.equal(voltageLevelOf(220)?.id, 'hv220');
  assert.equal(voltageLevelOf(230)?.id, 'hv220');
  assert.equal(voltageLevelOf(110)?.id, 'hv110');
  assert.equal(voltageLevelOf(138)?.id, 'hv110');
  assert.equal(voltageLevelOf(60)?.id, 'mv60');
  assert.equal(voltageLevelOf(16.5)?.id, 'mv');
  assert.equal(voltageLevelOf(null), null);
  assert.equal(voltageLevelOf(0), null);
  assert.equal(voltageLevelOf(Number.NaN), null);
});

test('the legend colours are distinct and the extra-high level is drawn thickest', () => {
  assert.equal(new Set(VOLTAGE_LEGEND.map(level => level.color)).size, VOLTAGE_LEGEND.length);
  assert.ok(VOLTAGE_LEGEND[0].widthFactor > VOLTAGE_LEGEND[2].widthFactor);
});

function fakeShape(attributes: Record<string, string>) {
  const attrs = new Map(Object.entries(attributes));
  return { style: {} as Record<string, string>, getAttribute: (name: string) => attrs.get(name) ?? null, setAttribute: (name: string, value: string) => { attrs.set(name, value); } } as unknown as SVGElement & { style: Record<string, string> };
}

test('painting recolours strokes and busbar fills, keeps white fills, and is idempotent', () => {
  const line = fakeShape({ stroke: '#475569', 'stroke-width': '2', fill: 'none' });
  const busbar = fakeShape({ fill: '#0F172A' });
  const symbol = fakeShape({ stroke: '#94A3B8', 'stroke-width': '2', fill: 'white' });
  const untouched = fakeShape({ stroke: '#475569', 'stroke-width': '2' });
  const paints = [{ all: [line, busbar, symbol] }, { all: [untouched] }];
  const elements = [['a', 'A', null, 220, 'ElmLne'], ['b', 'B', null, null, 'ElmLne']];
  paintVoltageLevels(paints, elements);
  paintVoltageLevels(paints, elements);
  assert.equal(line.style.stroke, '#12843a');
  assert.equal(line.style.strokeWidth, '2.5');
  assert.equal(busbar.style.fill, '#12843a');
  assert.equal(symbol.style.stroke, '#12843a');
  assert.equal(symbol.style.fill, undefined);
  assert.equal(untouched.style.stroke, undefined);
});
