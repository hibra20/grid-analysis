import test from 'node:test';
import assert from 'node:assert/strict';
import { databaseProblem, databaseProblemFromReport, databaseProblemText, databaseProblemVersions } from '../databaseProblem.ts';
import { loadError } from '../loadError.ts';

const body = {
  detail: 'Diese Datenbank stammt aus einer älteren Programmversion.',
  message: 'Diese Datenbank stammt aus einer älteren Programmversion.',
  code: 'database_outdated', error_code: 'DATABASE_OUTDATED', path: '/d/analysis.sqlite3', found_version: 1, expected_version: 2, direction: 'older',
  fixes: ['Öffnen Sie eine andere Datenbank oder rechnen Sie die Bewertung in PowerFactory neu.'],
  technical: ['Vor dem Neurechnen die alte Datenbank löschen (Windows: scripts/stop-dashboard.cmd -DeleteDatabase).'],
};
const failure = (data: unknown, status = 409) => ({ isAxiosError: true, response: { status, data } });
/** What a user reads without opening the technical details. */
const assertPlain = (text: string) => {
  assert.doesNotMatch(text, /analysis\.sqlite3|Schema|scripts\/|ANALYSIS_DB_PATH/);
  assert.ok(text.length < 200, `too long (${text.length}): ${text}`);
};

test('an outdated results database is read from the structured 409 answer', () => {
  const problem = databaseProblem(failure(body));
  assert.ok(problem);
  assert.equal(problem.code, 'database_outdated');
  assert.equal(problem.path, '/d/analysis.sqlite3');
  assert.equal(problem.foundVersion, 1);
  assert.equal(problem.expectedVersion, 2);
  assert.equal(problem.direction, 'older');
  assert.equal(problem.fixes.length, 1);
  assert.match(problem.technical[0], /-DeleteDatabase/);
  assert.equal(databaseProblemVersions(problem), 'Schema 1 gefunden, Schema 2 erwartet');
});

test('an answer without technical details still reads', () => {
  const problem = databaseProblem(failure({ ...body, technical: undefined }));
  assert.deepEqual(problem?.technical, []);
});

test('versions are worded for newer and unversioned files', () => {
  const invalid = databaseProblem(failure({ ...body, code: 'database_invalid', found_version: null, direction: null }));
  assert.equal(databaseProblemVersions(invalid!), 'Keine Schema-Version gefunden, Schema 2 erwartet');
});

test('other failures are not database problems', () => {
  assert.equal(databaseProblem(failure({ detail: 'x', error_code: 'DATABASE_UNAVAILABLE' }, 503)), null);
  assert.equal(databaseProblem(failure({ code: 'something_else' })), null);
  assert.equal(databaseProblem(new Error('boom')), null);
  assert.equal(databaseProblem(null), null);
  assert.equal(databaseProblem({ code: 'ERR_NETWORK' }), null);
});

test('the single line is the cause and what to do, in plain words', () => {
  const text = databaseProblemText(databaseProblem(failure(body))!);
  assert.equal(text, `${body.message} ${body.fixes[0]}`);
  assertPlain(text);
});

test('loadError names the database problem instead of a generic server failure', () => {
  const explained = loadError(failure(body));
  assert.equal(explained.kind, 'database');
  assert.equal(explained.problem?.code, 'database_outdated');
  assertPlain(explained.message);
  assert.equal(loadError(failure({ detail: 'locked' }, 503)).kind, 'server');
});

test('a validation report of another schema version becomes the same notice', () => {
  const issue = (code: string, field: string, expected: unknown, actual: unknown) => ({ severity: 'error' as const, code, field, expected, actual, solution: 's', scenario: null, model: null });
  const report = (issues: ReturnType<typeof issue>[]) => ({ version: 1, checked_at: '', file: 'a.sqlite3', source: '/d/a.sqlite3', analysis: null,
    status: 'invalid' as const, errors: issues.length, warnings: 0, issues });
  const old = databaseProblemFromReport(report([issue('missing_table', 'analysis_series', {}, { type: 'missing_table' }), issue('schema_version', 'schema_migrations.version', 2, 1)]));
  assert.equal(old?.code, 'database_outdated');
  assert.equal(old?.direction, 'older');
  assert.equal(old?.path, '/d/a.sqlite3');
  assert.equal(databaseProblemVersions(old!), 'Schema 1 gefunden, Schema 2 erwartet');
  assertPlain(databaseProblemText(old!));
  assert.match(old!.technical.join(' '), /-DeleteDatabase/);
  const newer = databaseProblemFromReport(report([issue('schema_version', 'schema_migrations.version', 2, 3)]));
  assert.equal(newer?.direction, 'newer');
  assertPlain(databaseProblemText(newer!));
  assert.equal(databaseProblemFromReport(report([issue('missing_table', 'analysis_series', {}, {})])), null);
  assert.equal(databaseProblemFromReport(report([issue('schema_version', 'schema_migrations.version', 2, null)])), null);
});
