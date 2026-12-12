import assert from 'node:assert/strict';
import test from 'node:test';
import { caseDescription } from '../across/caseDescription.ts';

test('a missing, empty or non-text description is hidden', () => {
  for (const value of [undefined, null, '', '   \n\t ', 7, ['x'], {}]) assert.equal(caseDescription(value), null);
});

test('a short description is shown as it is, without an expander', () => {
  const found = caseDescription('  Transformer replacement  ');
  assert.deepEqual(found, { full: 'Transformer replacement', short: 'Transformer replacement', truncated: false });
});

test('a long description is cut at the limit with an ellipsis and keeps its full text', () => {
  const text = 'Maintenance of the north tie line. '.repeat(10);
  const found = caseDescription(text, 40)!;
  assert.equal(found.short.length, 40);
  assert.ok(found.short.endsWith('…'));
  assert.equal(found.full, text.trim());
  assert.equal(found.truncated, true);
});

test('line breaks are collapsed in the preview and flagged so the full text stays reachable', () => {
  const found = caseDescription('First line.\nSecond line.')!;
  assert.equal(found.short, 'First line. Second line.');
  assert.equal(found.full, 'First line.\nSecond line.');
  assert.equal(found.truncated, true);
});
