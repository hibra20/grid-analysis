import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const page = readFileSync(new URL('../../pages/DashboardPage.tsx', import.meta.url), 'utf8');

// An absolutely positioned child (the sr-only live regions) of a scroller that
// is not positioned itself is laid out against the document: the document grows
// past the app shell, gets a second scrollbar and can be scrolled into blank space.
test('the dashboard scroll area contains its absolutely positioned children', () => {
  const area = page.match(/<div ref=\{tabScrollRef\} className="([^"]*)"/);
  assert.ok(area, 'scroll area not found');
  assert.ok(area[1].split(' ').includes('relative'), `className="${area[1]}"`);
});
