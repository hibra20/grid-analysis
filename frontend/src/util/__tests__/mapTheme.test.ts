import test from 'node:test';
import assert from 'node:assert/strict';
import { JSDOM } from 'jsdom';
import { applyMapTheme, collectThemable, darkDrawingColour, DARK_PAPER, markPaperBackground, parseColour } from '../map/mapTheme.ts';

const lightness = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrastOnSheet = (hex: string) => (lightness(hex) + 0.05) / (lightness('#0c1518') + 0.05);

test('colours are parsed from hex, rgb() and the two names used by exports; everything else is left alone', () => {
  assert.deepEqual(parseColour('#0F172A'), [15, 23, 42]);
  assert.deepEqual(parseColour('#fff'), [255, 255, 255]);
  assert.deepEqual(parseColour('white'), [255, 255, 255]);
  assert.deepEqual(parseColour('rgb(71, 85, 105)'), [71, 85, 105]);
  assert.equal(parseColour('url(#gradient)'), null);
  assert.equal(parseColour('none'), null);
  assert.equal(parseColour('currentColor'), null);
  assert.equal(darkDrawingColour('url(#gradient)'), null);
});

test('dark sheet: white becomes the sheet, dark greys and navy are lifted to >= 3:1, light greys stay', () => {
  assert.equal(darkDrawingColour('white'), DARK_PAPER);
  assert.equal(darkDrawingColour('#FFFFFF'), DARK_PAPER);
  for (const grey of ['#0F172A', '#334155', '#475569', '#64748B', '#000000']) {
    const lifted = darkDrawingColour(grey);
    assert.ok(lifted && /^#[\da-f]{6}$/.test(lifted), grey);
    assert.ok(contrastOnSheet(lifted!) >= 3, `${grey} -> ${lifted} ${contrastOnSheet(lifted!).toFixed(2)}`);
  }
  assert.equal(darkDrawingColour('#94A3B8'), null);
  assert.ok(contrastOnSheet('#94A3B8') >= 3);
});

test('the hue of a lifted colour is kept (blue stays blue)', () => {
  const lifted = darkDrawingColour('#1d4ed8')!;
  const [r, , b] = [1, 3, 5].map(i => parseInt(lifted.slice(i, i + 2), 16));
  assert.ok(b > r);
});

function fakeElement() {
  const style = new Map<string, string>();
  return { style: { setProperty: (k: string, v: string) => { style.set(k, v); }, removeProperty: (k: string) => { style.delete(k); } }, read: (k: string) => style.get(k) } as unknown as SVGElement & { read: (k: string) => string | undefined };
}

test('theme application writes inline colours in dark and removes them in light, idempotently', () => {
  const circle = fakeElement();
  const themable = [{ el: circle, prop: 'fill' as const, dark: DARK_PAPER }, { el: circle, prop: 'stroke' as const, dark: '#9aa5b6' }];
  applyMapTheme(themable, false);
  applyMapTheme(themable, false);
  assert.equal(circle.read('fill'), DARK_PAPER);
  assert.equal(circle.read('stroke'), '#9aa5b6');
  applyMapTheme(themable, true);
  assert.equal(circle.read('fill'), undefined);
  assert.equal(circle.read('stroke'), undefined);
});

function parse(markup: string): SVGSVGElement {
  return new JSDOM(`<body>${markup}</body>`).window.document.querySelector('svg') as unknown as SVGSVGElement;
}

test('the white sheet of an export is found and marked; symbol interiors and other white shapes are not', () => {
  const svg = parse(`<svg viewBox="-40 -40 1240 910" fill="none"><g id="root"><rect id="Background" width="1160" height="830" fill="white"/>
    <circle cx="5" cy="5" r="12" fill="white" stroke="#94A3B8"/><rect width="20" height="10" fill="white"/></g></svg>`);
  const marked = markPaperBackground(svg);
  assert.equal(marked?.id, 'Background');
  assert.equal(svg.querySelectorAll('[data-map-paper]').length, 1);
});

test('a small white rectangle first in the file is not mistaken for the sheet, and a missing view box marks nothing', () => {
  const small = parse('<svg viewBox="0 0 1000 800"><rect width="40" height="20" fill="#fff"/><rect width="1000" height="800" fill="#FFFFFF"/></svg>');
  assert.equal(markPaperBackground(small)?.getAttribute('width'), '1000');
  assert.equal(markPaperBackground(parse('<svg><rect width="100%" height="100%" fill="white"/></svg>')), null);
  assert.equal(markPaperBackground(parse('<svg viewBox="0 0 10 10"><rect width="10" height="10" fill="#e5e7eb"/></svg>')), null);
});

test('only explicit colours that need lifting are collected, the sheet rectangle and url() paints are skipped', () => {
  const svg = parse(`<svg viewBox="0 0 100 100"><rect id="s" width="100" height="100" fill="white"/><g><path stroke="#475569" fill="none"/>
    <text fill="#64748B"/><path stroke="url(#g)"/><circle fill="white" stroke="#94A3B8"/></g></svg>`);
  markPaperBackground(svg);
  const found = collectThemable(svg).map(item => `${item.el.localName}:${item.prop}`);
  assert.deepEqual(found.sort(), ['circle:fill', 'path:stroke', 'text:fill']);
});
