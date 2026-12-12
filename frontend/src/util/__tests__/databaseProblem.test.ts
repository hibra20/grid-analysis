import test from 'node:test';
import assert from 'node:assert/strict';
import { databaseProblem, databaseProblemFromReport, databaseProblemText, databaseProblemTitle, databaseProblemVersions } from '../databaseProblem.ts';
import { loadError } from '../loadError.ts';

const body = {
  detail: 'Die Ergebnisdatenbank „/d/analysis.sqlite3“ wurde mit einer älteren Programmversion geschrieben (Schema 1, erwartet: Schema 2) und wird nicht gelesen.',
  message: 'Die Ergebnisdatenbank „/d/analysis.sqlite3“ wurde mit einer älteren Programmversion geschrieben (Schema 1, erwartet: Schema 2) und wird nicht gelesen.',
  code: 'database_outdated', error_code: 'DATABASE_OUTDATED', path: '/d/analysis.sqlite3', found_version: 1, expected_version: 2, direction: 'older',
  fixes: ['Die Datenbank löschen (Windows: scripts/stop-dashboard.cmd -DeleteDatabase) und neu rechnen.', 'Oder ANALYSIS_DB_PATH setzen.'],
};
const failure = (data: unknown, status = 409) => ({ isAxiosError: true, response: { status, data } });

test('an outdated results database is read from the structured 409 answer', () => {
  const problem = databaseProblem(failure(body));
  assert.ok(problem);
  assert.equal(problem.code, 'database_outdated');
  assert.equal(problem.path, '/d/analysis.sqlite3');
  assert.equal(problem.foundVersion, 1);
  assert.equal(problem.expectedVersion, 2);
  assert.equal(problem.direction, 'older');
  assert.equal(problem.fixes.length, 2);
  assert.equal(databaseProblemVersions(problem), 'Schema 1 gefunden, Schema 2 erwartet');
  assert.match(databaseProblemTitle(problem), /veraltet/);
});

test('newer, invalid and unversioned files are worded for their cause', () => {
  const newer = databaseProblem(failure({ ...body, found_version: 3, direction: 'newer' }));
  assert.match(databaseProblemTitle(newer!), /zu neu/);
  const invalid = databaseProblem(failure({ ...body, code: 'database_invalid', found_version: null, direction: null }));
  assert.match(databaseProblemTitle(invalid!), /ungültig/);
  assert.equal(databaseProblemVersions(invalid!), 'Keine Schema-Version gefunden, Schema 2 erwartet');
});

test('other failures are not database problems', () => {
  assert.equal(databaseProblem(failure({ detail: 'x', error_code: 'DATABASE_UNAVAILABLE' }, 503)), null);
  assert.equal(databaseProblem(failure({ code: 'something_else' })), null);
  assert.equal(databaseProblem(new Error('boom')), null);
  assert.equal(databaseProblem(null), null);
  assert.equal(databaseProblem({ code: 'ERR_NETWORK' }), null);
});

test('a single line carries message, path and numbered fixes', () => {
  const text = databaseProblemText(databaseProblem(failure(body))!);
  assert.match(text, /analysis\.sqlite3/);
  assert.match(text, /Schema 1/);
  assert.match(text, /1\. Die Datenbank löschen .*-DeleteDatabase.* 2\. Oder ANALYSIS_DB_PATH/);
});

test('loadError names the database problem instead of a generic server failure', () => {
  const explained = loadError(failure(body));
  assert.equal(explained.kind, 'database');
  assert.equal(explained.problem?.code, 'database_outdated');
  assert.match(explained.message, /-DeleteDatabase/);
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
  assert.match(old!.fixes[0], /-DeleteDatabase/);
  assert.equal(databaseProblemFromReport(report([issue('schema_version', 'schema_migrations.version', 2, 3)]))?.direction, 'newer');
  assert.equal(databaseProblemFromReport(report([issue('missing_table', 'analysis_series', {}, {})])), null);
  assert.equal(databaseProblemFromReport(report([issue('schema_version', 'schema_migrations.version', 2, null)])), null);
});
