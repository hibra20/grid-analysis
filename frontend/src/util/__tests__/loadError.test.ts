import test from 'node:test';
import assert from 'node:assert/strict';
import { isValidationReport, loadError } from '../loadError.ts';

const report = { version: 1, checked_at: '', file: 'analysis.sqlite3', source: '/data/analysis.sqlite3', analysis: 'a',
  status: 'invalid', errors: 2, warnings: 1, issues: [
    { severity: 'error', code: 'invalid_type', field: 'loading_percent', expected: 'number', actual: '80%', solution: 'Numerischen Prozentwert liefern.', scenario: 'S01', model: 'Grid' },
    { severity: 'error', code: 'missing_field', field: 'project', expected: 'string', actual: null, solution: 'Projekt ergänzen.', scenario: 'S01', model: null },
    { severity: 'warning', code: 'missing_value', field: 'value', expected: 'number or null', actual: null, solution: 'Berechnung prüfen.', scenario: 'S01', model: 'Grid' },
  ] };

test('structured data reports retain all details and differ from API request errors', () => {
  const data = loadError({ response: { status: 422, data: { error_code: 'DATA_VALIDATION_FAILED', details: { validation: report } } } });
  assert.equal(data.kind, 'data');
  assert.equal(data.report, report);
  assert.match(data.message, /analysis.sqlite3.*2 Fehler, 1 Warnungen/);
  assert.equal(loadError({ response: { status: 422, data: { error_code: 'REQUEST_VALIDATION_FAILED', details: { validation: report } } } }).kind, 'api');
});

test('network, timeout, API and server failures never masquerade as invalid measurements', () => {
  assert.equal(loadError({ code: 'ERR_NETWORK' }).kind, 'network');
  assert.equal(loadError({ code: 'ECONNABORTED' }).kind, 'network');
  assert.equal(loadError({ response: { status: 404, data: { detail: 'Not found' } } }).kind, 'api');
  assert.equal(loadError({ response: { status: 503, data: { detail: 'Database locked' } } }).kind, 'server');
  assert.equal(loadError({ code: 'ERR_CANCELED' }).kind, 'cancelled');
  assert.equal(loadError({ response: { status: 422, data: { detail: [{ loc: ['body', 'field'] }] } } }).kind, 'api');
});

test('malformed validation envelopes are rejected before rendering', () => {
  assert.equal(isValidationReport(report), true);
  assert.equal(isValidationReport({ ...report, issues: null }), false);
  assert.equal(isValidationReport({ ...report, issues: [null] }), false);
  assert.equal(isValidationReport({ ...report, issues: [{ field: 'a' }] }), false);
  assert.equal(isValidationReport({ ...report, errors: 0, warnings: 0, status: 'valid' }), false);
});
