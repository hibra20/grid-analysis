import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { heatColour, heatGradient, stripLegend } from '../qualityStrip.ts';

test('the temperature runs from green over yellow and orange to red', () => {
  assert.equal(heatColour('ok', 0), 'var(--heat-ok)');
  // Any problem is at least yellow, so that a single hour in a long slice stays visible.
  assert.equal(heatColour('missing', 0.001), 'var(--heat-mid)');
  assert.equal(heatColour('missing', 0.5), 'var(--heat-warn)');
  assert.equal(heatColour('failed', 1), 'var(--heat-bad)');
  assert.equal(heatColour('missing', 0.25), 'color-mix(in oklch, var(--heat-warn) 50%, var(--heat-mid))');
  assert.equal(heatColour('failed', 0.75), 'color-mix(in oklch, var(--heat-bad) 50%, var(--heat-warn))');
});

test('without the convergence flag or without time steps a slice is grey, never green', () => {
  assert.equal(heatColour('unknown', 0), 'var(--heat-unknown)');
  assert.equal(heatColour(null, null), 'var(--heat-unknown)');
});

test('an answer without heat values (a server not restarted yet) is coloured by the states', () => {
  assert.equal(heatColour('missing', undefined), 'var(--heat-warn)');
  assert.equal(heatColour('failed', undefined), 'var(--heat-bad)');
  assert.ok(heatGradient(['ok', 'failed'])!.includes('var(--heat-bad) 75%'));
});

test('every slice has its colour at its middle, so neighbours blend like a temperature map', () => {
  assert.equal(heatGradient(['ok', 'failed', 'missing', 'unknown'], [0, 1, 0.5, 0]),
    'linear-gradient(in oklch to right, var(--heat-ok) 0%, var(--heat-ok) 12.5%, var(--heat-bad) 37.5%, '
    + 'var(--heat-warn) 62.5%, var(--heat-unknown) 87.5%, var(--heat-unknown) 100%)');
  assert.equal(heatGradient([], []), null);
});

test('the text on the filled pill is readable on every colour of the scale', () => {
  const css = readFileSync(new URL('../../components/dataQualityIndicator.css', import.meta.url), 'utf8');
  const luminance = (hex: string) => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
    .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
  const colour = (name: string) => {
    const found = [...css.matchAll(new RegExp(`${name}:\\s*(#[0-9a-f]{6})`, 'gi'))];
    assert.equal(found.length, 1, `${name} must be one colour for both themes`);
    return found[0][1];
  };
  const ink = luminance(colour('--heat-ink'));
  for (const name of ['ok', 'mid', 'warn', 'bad', 'unknown']) {
    const ratio = (luminance(colour(`--heat-${name}`)) + 0.05) / (ink + 0.05);
    assert.ok(ratio >= 4.5, `${name}: ${ratio.toFixed(1)}:1`);
  }
});

test('the legend names the states that occur, the worst first, with their number of time steps', () => {
  assert.deepEqual(stripLegend({ ok: 8700, unknown: 0, missing: 57, failed: 3 }), [
    { state: 'failed', label: 'nicht konvergiert', steps: 3 },
    { state: 'missing', label: 'Werte fehlen', steps: 57 },
    { state: 'ok', label: 'konvergiert', steps: 8700 },
  ]);
  assert.deepEqual(stripLegend({ ok: 0, unknown: 5, missing: 0, failed: 0 }), [{ state: 'unknown', label: 'ohne Konvergenz-Flag', steps: 5 }]);
});
