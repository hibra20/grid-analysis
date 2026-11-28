import test from 'node:test';
import assert from 'node:assert/strict';
import { emptyHistory, visit, step, fileSize, sortEntries, type FileEntry } from '../fileBrowser.ts';

test('back and forward walk the visited folders; a new visit drops the forward branch', () => {
  let history = visit(visit(visit(emptyHistory, '/a'), '/a/b'), '/a/b/c');
  assert.equal(step(history, -1)?.path, '/a/b');
  history = step(step(history, -1)!.history, -1)!.history;
  assert.equal(step(history, 1)?.path, '/a/b');
  history = visit(history, '/x');
  assert.equal(step(history, 1), null);
  assert.equal(step(history, -1)?.path, '/a');
});

test('there is nothing before the first folder and revisiting it adds no entry', () => {
  const history = visit(visit(emptyHistory, '/a'), '/a');
  assert.deepEqual(history, { paths: ['/a'], index: 0 });
  assert.equal(step(history, -1), null);
  assert.equal(step(emptyHistory, 1), null);
});

test('file sizes read like in a file manager', () => {
  assert.equal(fileSize(null), '');
  assert.equal(fileSize(0), '0 B');
  assert.equal(fileSize(999), '999 B');
  assert.equal(fileSize(1536), '1.5 KB');
  assert.equal(fileSize(1518272512), '1.4 GB');
});

test('sorting keeps folders above files in both directions', () => {
  const entry = (name: string, kind: 'folder' | 'file', modified: number, size: number | null): FileEntry => ({ name, kind, modified, size, path: `/${name}` });
  const entries = [entry('b.db', 'file', 3, 10), entry('Z', 'folder', 1, null), entry('a10.db', 'file', 1, 30), entry('a2.db', 'file', 2, 20), entry('a', 'folder', 2, null)];
  const names = (key: 'name' | 'modified' | 'size', descending = false) => sortEntries(entries, key, descending).map((e) => e.name);
  assert.deepEqual(names('name'), ['a', 'Z', 'a2.db', 'a10.db', 'b.db']);
  assert.deepEqual(names('modified', true), ['a', 'Z', 'b.db', 'a2.db', 'a10.db']);
  assert.deepEqual(names('size'), ['a', 'Z', 'b.db', 'a2.db', 'a10.db']);
});
