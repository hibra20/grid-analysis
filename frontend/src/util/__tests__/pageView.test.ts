import test from 'node:test';
import assert from 'node:assert/strict';
import { loadPageView, saveScroll, saveSection, saveBulkSections, mapLink } from '../pageView.ts';

function memory(): Storage {
  const items = new Map<string, string>();
  return {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => { items.set(key, value); },
  } as Storage;
}

test('scroll position and collapsed cards survive leaving the page', () => {
  const storage = memory();
  saveScroll('/charts', 900, storage);
  saveSection('/charts', 'timeseries-panel', false, storage);
  saveSection('/charts', 'chart-1', true, storage);
  assert.deepEqual(loadPageView('/charts', storage), { scroll: 900, sections: { 'timeseries-panel': false, 'chart-1': true } });
});

test('each page keeps its own view', () => {
  const storage = memory();
  saveScroll('/charts', 900, storage);
  assert.deepEqual(loadPageView('/', storage), { scroll: 0, sections: {} });
});

test('collapse or expand all replaces the choices of single cards', () => {
  const storage = memory();
  saveSection('/charts', 'timeseries-panel', true, storage);
  saveBulkSections('/charts', false, storage);
  assert.deepEqual(loadPageView('/charts', storage), { scroll: 0, sections: {}, bulk: false });
});

test('damaged or unavailable storage gives an empty view and never throws', () => {
  const broken = { getItem: () => '{', setItem: () => { throw new Error('quota'); } } as unknown as Storage;
  assert.deepEqual(loadPageView('/charts', broken), { scroll: 0, sections: {} });
  assert.doesNotThrow(() => saveScroll('/charts', 5, broken));
  assert.deepEqual(loadPageView('/charts', null), { scroll: 0, sections: {} });
});

test('a map link keeps every filter of the page, so the way back returns to the same view', () => {
  const href = mapLink('?analysis=a&scenario=s1&from=2026-01-01T00%3A00&xgrid=%5B%22North%22%5D', 'charts', { element: 'L1', t: '3600', scenario: null });
  const [path, search] = href.split('?');
  const query = new URLSearchParams(search);
  assert.equal(path, '/network');
  assert.equal(query.get('view'), 'charts');
  assert.equal(query.get('analysis'), 'a');
  assert.equal(query.get('scenario'), 's1');
  assert.equal(query.get('from'), '2026-01-01T00:00');
  assert.equal(query.get('xgrid'), '["North"]');
  assert.equal(query.get('element'), 'L1');
  assert.equal(query.get('t'), '3600');
});

test('a map link opens what was picked and drops a selection left over from an earlier map visit', () => {
  const query = new URLSearchParams(mapLink('?element=old&t=1&focus=map&scenario=s1', 'charts', { scenario: 's2' }).split('?')[1]);
  assert.equal(query.get('scenario'), 's2');
  assert.equal(query.get('element'), null);
  assert.equal(query.get('t'), null);
  assert.equal(query.get('focus'), null);
});
