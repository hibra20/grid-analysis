import test from 'node:test';
import assert from 'node:assert/strict';
import { levelColour, paintVoltageLevels, voltageLevelOf, VOLTAGE_LEGEND } from '../map/voltageLevels.ts';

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

/** WCAG relative luminance contrast of two #rrggbb colours. */
function contrast(a: string, b: string): number {
  const luminance = (hex: string) => {
    const [r, g, bl] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(c => c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

test('dark palette: every level reaches 3:1 on the dark sheet, the light palette on white, and the hues stay recognisable', () => {
  const darkSheet = '#0c1518';
  for (const level of VOLTAGE_LEGEND) {
    assert.ok(contrast(level.colorDark, darkSheet) >= 3, `${level.id} dark ${contrast(level.colorDark, darkSheet).toFixed(2)}`);
    assert.ok(contrast(level.color, '#ffffff') >= 3, `${level.id} light`);
    assert.equal(levelColour(level, true), level.color);
    assert.equal(levelColour(level, false), level.colorDark);
  }
  assert.equal(new Set(VOLTAGE_LEGEND.map(level => level.colorDark)).size, VOLTAGE_LEGEND.length);
  const channels = (hex: string) => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
  const [red, green, blue, orange, violet] = VOLTAGE_LEGEND.map(level => channels(level.colorDark));
  assert.ok(red[0] > red[1] && red[0] > red[2], 'red stays red');
  assert.ok(green[1] > green[0] && green[1] > green[2], 'green stays green');
  assert.ok(blue[2] > blue[0] && blue[2] > blue[1], 'blue stays blue');
  assert.ok(orange[0] > orange[1] && orange[1] > orange[2], 'orange stays orange');
  assert.ok(violet[2] > violet[1] && violet[0] > violet[1], 'violet stays violet');
});

test('painting for the dark sheet uses the dark colours and can be switched back to light', () => {
  const line = fakeShape({ stroke: '#475569', 'stroke-width': '2', fill: 'none' });
  const paints = [{ all: [line] }];
  const elements = [['a', 'A', null, 380, 'ElmLne']];
  paintVoltageLevels(paints, elements, false);
  assert.equal(line.style.stroke, '#f2646f');
  assert.equal(line.style.strokeWidth, '3');
  paintVoltageLevels(paints, elements, true);
  assert.equal(line.style.stroke, '#d3262a');
  assert.equal(line.style.strokeWidth, '3');
});


test('220/110 kV transformer windings keep their distinct source colours on both themes', () => {
  const high = fakeShape({ stroke: '#12843a', 'stroke-width': '2', fill: 'white' });
  const low = fakeShape({ stroke: '#1769d1', 'stroke-width': '2', fill: 'white' });
  for (const isLight of [true, false, true]) paintVoltageLevels([{ all: [high, low] }], [['t', '220/110', null, 220, 'ElmTr2']], isLight);
  assert.equal(high.style.stroke, undefined);
  assert.equal(low.style.stroke, undefined);
  assert.equal(high.getAttribute('stroke'), '#12843a');
  assert.equal(low.getAttribute('stroke'), '#1769d1');
  assert.equal(high.style.fill, undefined);
});

test('a transformer drawn in one colour takes the colour of its stored voltage, not the grey of the drawing', () => {
  const winding = () => fakeShape({ stroke: '#475569', 'stroke-width': '2', fill: 'white' });
  const first = winding(), second = winding();
  paintVoltageLevels([{ all: [first, second] }], [['t', 'Trf 02 - 30', null, 380, 'ElmTr2']]);
  assert.equal(first.style.stroke, '#d3262a');
  assert.equal(second.style.stroke, '#d3262a');
  assert.equal(first.style.fill, undefined);
});

/** A shape with the geometry the drawing gives it: its box and, for a line, its two ends. */
function drawn(box: [number, number, number, number], ends?: [[number, number], [number, number]], stroke = '#475569') {
  const [left, top, right, bottom] = box;
  const length = ends ? Math.hypot(ends[1][0] - ends[0][0], ends[1][1] - ends[0][1]) : 2 * Math.PI * (right - left) / 2;
  return Object.assign(fakeShape({ stroke, 'stroke-width': '2', fill: 'white' }), {
    getBoundingClientRect: () => ({ left, top, right, bottom, width: right - left, height: bottom - top }),
    getTotalLength: () => length,
    getScreenCTM: () => null,
    getPointAtLength: (at: number) => {
      const [x, y] = ends ? ends[at > 0 ? 1 : 0] : [right, (top + bottom) / 2];
      return { x, y };
    },
  });
}
const HIGH_BUS = drawn([185, 197, 215, 203]), LOW_BUS = drawn([105, 107, 135, 113]);
const BUSBARS = [['hv', 'Bus 02', null, 345, 'ElmTerm'], ['lv', 'Bus 30', null, 16.5, 'ElmTerm']];

test('each side of a transformer takes the colour of the busbar its lead is drawn to', () => {
  const highLead = drawn([170.6, 167, 200, 200], [[200, 200], [170.6, 167]]);
  const lowLead = drawn([120, 110, 149.4, 143], [[149.4, 143], [120, 110]]);
  const highWinding = drawn([154, 149.5, 174, 169.5]), lowWinding = drawn([146, 140.5, 166, 160.5]);
  const shapes = [highLead, lowLead, highWinding, lowWinding];
  const paints = [{ all: [HIGH_BUS] }, { all: [LOW_BUS] }, { all: shapes }];
  // The stored voltage names one side only.
  const elements = [...BUSBARS, ['t', 'Trf 02 - 30', null, 345, 'ElmTr2']];
  paintVoltageLevels(paints, elements);
  paintVoltageLevels(paints, elements);
  assert.deepEqual(shapes.map(shape => shape.style.stroke), ['#d3262a', '#7a45d1', '#d3262a', '#7a45d1']);
});

test('windings drawn without separate leads take the voltage of the nearer busbar', () => {
  const high = drawn([190, 170, 210, 190]), low = drawn([115, 125, 135, 145]);
  paintVoltageLevels([{ all: [HIGH_BUS] }, { all: [LOW_BUS] }, { all: [high, low] }], [...BUSBARS, ['t', 'Trf', null, 345, 'ElmTr2']]);
  assert.deepEqual([high.style.stroke, low.style.stroke], ['#d3262a', '#7a45d1']);
});
