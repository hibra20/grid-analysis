import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const css = readFileSync(new URL('../../index.css', import.meta.url), 'utf8');

// The theme scope repaints `.text-white` in the normal text colour. A button filled with the primary colour therefore
// needs its own label colour, or it shows dark on dark (light theme) and light on light (dark theme).
test('a white label on a primary fill takes the ink colour of that fill', () => {
  const rule = css.match(/\.grid-theme-scope \[class~="bg-\[var\(--grid-primary\)\]"\]\[class~="text-white"\]\s*\{([^}]*)\}/);
  assert.ok(rule, 'the rule for a primary fill with a white label is missing');
  assert.match(rule[1], /(^|[;{\s])color:\s*var\(--grid-primary-ink\)/);
});

const luminance = (hex: string) => [1, 3, 5]
  .map((at) => parseInt(hex.slice(at, at + 2), 16) / 255)
  .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);

test('the ink is readable on the primary fill in both themes', () => {
  const values = (name: string) => [...css.matchAll(new RegExp(`--${name}:\\s*(#[0-9a-f]{6})`, 'gi'))].map((m) => m[1]);
  const inks = values('grid-primary-ink');
  assert.equal(inks.length, 2, 'one ink per theme');
  for (const fill of ['grid-primary-fill', 'grid-primary-fill-hover']) {
    values(fill).forEach((background, theme) => {
      const [low, high] = [luminance(background), luminance(inks[theme])].sort((a, b) => a - b);
      assert.ok((high + 0.05) / (low + 0.05) >= 4.5, `${fill} ${background} with ink ${inks[theme]}`);
    });
  }
});
