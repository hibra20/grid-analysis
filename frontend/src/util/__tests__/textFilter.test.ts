import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { filterRows, textMatcher } from '../textFilter.ts';

const expect = (value: unknown) => ({
  toBe: (expected: unknown) => assert.equal(value, expected),
  toEqual: (expected: unknown) => assert.deepEqual(value, expected),
});

describe('textMatcher', () => {
  it('matches everything for an empty query', () => {
    expect(textMatcher('')('anything')).toBe(true);
    expect(textMatcher(' , ; ')('anything')).toBe(true);
  });

  it('finds plain text anywhere, case-insensitive', () => {
    const m = textMatcher('lk');
    expect(m('Line LK3')).toBe(true);
    expect(m('Line BLK3')).toBe(true);
    expect(m('Busbar B1')).toBe(false);
  });

  it('anchors wildcard patterns at word boundaries', () => {
    const m = textMatcher('LK*');
    expect(m('LK3 Nord')).toBe(true);
    expect(m('Line LK3')).toBe(true);
    expect(m('Line_LK3')).toBe(true);
    expect(m('Line BLK3')).toBe(false);
    expect(textMatcher('L?3')('L13')).toBe(true);
    expect(textMatcher('L?3')('L113')).toBe(false);
  });

  it('combines several patterns and exclusions', () => {
    const m = textMatcher('LK*, T*; -LK9*');
    expect(m('LK1')).toBe(true);
    expect(m('Transformer T9')).toBe(true);
    expect(m('LK9')).toBe(false);
    expect(m('Line L4')).toBe(false);
    expect(textMatcher('-Busbar')('Line L1')).toBe(true);
    expect(textMatcher('-Busbar')('Busbar B1')).toBe(false);
  });

  it('looks at every given text but never across two of them', () => {
    const m = textMatcher('north');
    expect(m('Line L1', 'North', 380)).toBe(true);
    expect(textMatcher('l1 north')('Line L1', 'North')).toBe(false);
    expect(textMatcher('380')('Line L1', null, 380)).toBe(true);
  });

  it('treats regular-expression characters literally', () => {
    expect(textMatcher('a.b')('axb')).toBe(false);
    expect(textMatcher('(1)')('Line (1)')).toBe(true);
  });
});

describe('filterRows', () => {
  it('returns the same rows without a query and the matches otherwise', () => {
    const rows = [{ n: 'LK1' }, { n: 'L2' }];
    expect(filterRows(rows, '', (r) => [r.n])).toBe(rows);
    expect(filterRows(rows, 'LK*', (r) => [r.n])).toEqual([{ n: 'LK1' }]);
  });
});
