import test from 'node:test';
import assert from 'node:assert/strict';
import { databaseName, LIBRARY_KEY, libraryPaths, rememberLibraryPaths } from '../databaseLibrary.ts';

test('database labels omit only the final database extension on Windows and POSIX', () => {
  assert.equal(databaseName('/data/study.v2.sqlite3'), 'study.v2');
  assert.equal(databaseName('C:\\Data\\Grid Plan.SQLITE'), 'Grid Plan');
  assert.equal(databaseName('study.db'), 'study');
  assert.equal(databaseName('study.results'), 'study.results');
});

test('the database library restores distinct paths without persisting result data', () => {
  const saved = new Map<string, string>();
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: (key: string) => saved.get(key) ?? null,
    setItem: (key: string, value: string) => saved.set(key, value),
  } });
  try {
    rememberLibraryPaths(['/data/a.sqlite3', '/data/b.sqlite3', '/data/a.sqlite3']);
    assert.deepEqual(libraryPaths(), ['/data/a.sqlite3', '/data/b.sqlite3']);
    const many = Array.from({ length: 25 }, (_, index) => `/data/study-${index}.sqlite3`);
    rememberLibraryPaths(many);
    assert.deepEqual(libraryPaths(), many);
    saved.set(LIBRARY_KEY, '[null,3,"", "/data/a.sqlite3"]');
    assert.deepEqual(libraryPaths(), ['/data/a.sqlite3']);
    saved.set(LIBRARY_KEY, '{broken');
    assert.deepEqual(libraryPaths(), []);
  } finally {
    if (original) Object.defineProperty(globalThis, 'localStorage', original);
    else Reflect.deleteProperty(globalThis, 'localStorage');
  }
});
