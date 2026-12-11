import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const html = readFileSync(new URL('../../../index.html', import.meta.url), 'utf8');
const source = readFileSync(new URL('../../../public/theme-init.js', import.meta.url), 'utf8');

test('the persisted theme is applied before the application can paint', () => {
  assert.ok(html.indexOf('src="/theme-init.js"') < html.indexOf('<body>'));
  assert.ok(!html.includes('<script>'));
  for (const [saved, systemDark, expected] of [['light', true, 'light'], ['dark', false, 'dark'], ['system', false, 'light'], ['system', true, 'dark'], [null, false, 'dark'], ['invalid', false, 'dark']]) {
    const root = { dataset: {} as Record<string, string>, style: {} as Record<string, string> };
    let browserColor = '';
    vm.runInNewContext(source, { document: { documentElement: root, querySelector: () => ({ setAttribute: (_name: string, value: string) => { browserColor = value; } }) }, localStorage: { getItem: () => saved }, matchMedia: () => ({ matches: systemDark }) });
    assert.equal(root.dataset.gridTheme, expected);
    assert.equal(root.style.colorScheme, expected);
    assert.equal(root.style.backgroundColor, expected === 'light' ? '#e8e5e0' : '#282929');
    assert.equal(browserColor, root.style.backgroundColor);
  }
});

test('theme bootstrap still renders when browser storage is blocked', () => {
  const root = { dataset: {} as Record<string, string>, style: {} };
  vm.runInNewContext(source, { document: { documentElement: root, querySelector: () => null }, localStorage: { getItem: () => { throw new Error('Storage disabled'); } }, matchMedia: () => ({ matches: false }) });
  assert.equal(root.dataset.gridTheme, 'dark');
});
