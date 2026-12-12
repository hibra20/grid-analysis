import test from 'node:test';
import assert from 'node:assert/strict';
import { legacyIntelligenceHref, workspaceHref } from '../workspaces.ts';

test('former matrix links retain calculation, repeated filters, selection and fragment', () => {
  const target = legacyIntelligenceHref('/intelligence', '?analysis=run-1&scenario=case-2&grid=North&grid=South&from=12&view=intelligence', '#details');
  const url = new URL(target!, 'http://localhost');
  assert.equal(url.pathname, '/');
  assert.equal(url.searchParams.get('view'), 'assessment');
  assert.equal(url.searchParams.get('analysis'), 'run-1');
  assert.equal(url.searchParams.get('scenario'), 'case-2');
  assert.deepEqual(url.searchParams.getAll('grid'), ['North', 'South']);
  assert.equal(url.searchParams.get('from'), '12');
  assert.equal(url.hash, '#details');
});

test('old matrix section links migrate without changing other routes', () => {
  assert.equal(legacyIntelligenceHref('/', '?view=intelligence&reference=ref'), '/?view=assessment&reference=ref');
  assert.equal(legacyIntelligenceHref('/network', '?view=intelligence'), null);
  assert.equal(legacyIntelligenceHref('/charts', '?view=charts'), null);
  assert.equal(legacyIntelligenceHref('/', '?view=loading'), null);
});

test('the matrix return destination belongs to the main dashboard and retains its filters', () => {
  const target = new URL(workspaceHref('assessment', '?analysis=run&grid=North&view=network'), 'http://localhost');
  assert.equal(target.pathname, '/');
  assert.equal(target.searchParams.get('view'), 'assessment');
  assert.equal(target.searchParams.get('grid'), 'North');
  assert.equal(target.searchParams.get('analysis'), 'run');
});
