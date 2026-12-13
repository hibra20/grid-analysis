import test from 'node:test';
import assert from 'node:assert/strict';
import { dataQuality, scenarioCounts, outageText } from '../dataQuality.ts';
import type { ValidationReport } from '../loadError.ts';
import type { ResultScenario } from '../resultProvenance.ts';

const report: ValidationReport = { version: 1, checked_at: '2026-12-02T10:00:00Z', source: '/data/s.sqlite3', file: 's.sqlite3', analysis: 'a', status: 'valid', errors: 0, warnings: 0, issues: [] };
const scenario = (id: string, ...statuses: (string | undefined)[]): ResultScenario => ({
  id, name: id, runs: statuses.map((status, i) => ({ run_id: `${id}-${i}`, kind: i ? 'OUTAGE' : 'REF', status })),
});
const ok = (n: number) => Array.from({ length: n }, (_, i) => scenario(`ok${i}`, 'completed', 'completed'));
const input = (over: Partial<Parameters<typeof dataQuality>[0]> = {}) => ({ report, pending: false, error: '', scenarios: ok(6), unconfirmed: [] as string[] | null, ...over });

test('green only when the structure is validated and every run of every scenario completed', () => {
  const q = dataQuality(input());
  assert.equal(q.level, 'ok');
  assert.equal(q.findings, 0);
  assert.equal(q.lines[0], '6 Szenarien · 6 konvergiert');
});

test('runs without a status (older imports) do not turn the light amber', () => {
  assert.equal(dataQuality(input({ scenarios: [scenario('A', undefined, undefined)] })).level, 'ok');
});

test('amber counts incomplete, not converged and failed scenarios by their worst run', () => {
  const scenarios = [...ok(3), scenario('B', 'completed', 'incomplete'), scenario('C', 'incomplete', 'not_converged'), scenario('D', 'failed', 'incomplete')];
  const q = dataQuality(input({ scenarios }));
  assert.equal(q.level, 'warning');
  assert.deepEqual(q.counts, { scenarios: 6, converged: 3, incomplete: 1, notConverged: 1, failed: 1, unconfirmed: 0 });
  assert.equal(q.findings, 3);
  assert.equal(q.lines[0], '6 Szenarien · 3 konvergiert · 1 unvollständig · 1 nicht konvergiert · 1 fehlgeschlagen');
  assert.equal(q.label, 'Datenqualität · 3 Hinweise');
});

test('the example from the brief: 6 scenarios, 5 converged, 1 incomplete', () => {
  const q = dataQuality(input({ scenarios: [...ok(5), scenario('X', 'completed', 'incomplete')] }));
  assert.equal(q.lines[0], '6 Szenarien · 5 konvergiert · 1 unvollständig');
  assert.equal(q.label, 'Datenqualität · 1 Hinweis');
});

test('validation warnings make it amber and are counted with the problem scenarios', () => {
  const q = dataQuality(input({ report: { ...report, status: 'partial', warnings: 2 }, scenarios: [...ok(2), scenario('X', 'not_converged')] }));
  assert.equal(q.level, 'warning');
  assert.equal(q.findings, 3);
  assert.match(q.lines[1], /2 Hinweisen/);
});

test('a partial report is never green, even without a listed warning', () => {
  assert.equal(dataQuality(input({ report: { ...report, status: 'partial', warnings: 0 } })).level, 'warning');
});

test('red when validation was rejected or its request failed, whatever the runs say', () => {
  assert.equal(dataQuality(input({ report: { ...report, status: 'invalid', errors: 4 } })).level, 'critical');
  assert.match(dataQuality(input({ report: { ...report, status: 'invalid', errors: 4 } })).lines[0], /4 Fehler/);
  assert.equal(dataQuality(input({ error: 'Backend unreachable' })).level, 'critical');
  assert.equal(dataQuality(input({ report: null, error: 'Backend unreachable' })).level, 'critical');
});

test('grey while validation is pending, missing, or the results are not loaded or empty', () => {
  assert.equal(dataQuality(input({ pending: true })).level, 'unknown');
  assert.equal(dataQuality(input({ report: null })).level, 'unknown');
  assert.equal(dataQuality(input({ scenarios: null })).level, 'unknown');
  const empty = dataQuality(input({ scenarios: [] }));
  assert.equal(empty.level, 'unknown');
  assert.match(empty.label, /keine Ergebnisse/);
});

test('pending validation is grey even if the previous report was invalid', () => {
  assert.equal(dataQuality(input({ pending: true, report: { ...report, status: 'invalid', errors: 1 } })).level, 'unknown');
});

test('an unknown run status is treated as incomplete, never as converged', () => {
  assert.deepEqual(scenarioCounts([scenario('A', 'mystery')]), { scenarios: 1, converged: 0, incomplete: 1, notConverged: 0, failed: 0, unconfirmed: 0 });
});

test('an unusable results database is red, even while old scenarios are still in memory', () => {
  const q = dataQuality(input({ databaseProblem: true, resultsError: 'Schema 3, erwartet 4' }));
  assert.equal(q.level, 'critical');
  assert.deepEqual(q.lines, ['Schema 3, erwartet 4']);
});

test('a failed results request without any answer is grey and says why, not "loading"', () => {
  const q = dataQuality(input({ scenarios: null, resultsError: 'The results database could not be loaded.' }));
  assert.equal(q.level, 'unknown');
  assert.equal(q.label, 'Datenqualität · unbekannt');
  assert.equal(q.lines[0], 'The results database could not be loaded.');
});

test('a transient request failure keeps the state of the last answer', () => {
  assert.equal(dataQuality(input({ resultsError: 'The results database could not be loaded.' })).level, 'ok');
});

test('a completed scenario counts as converged only when PowerFactory confirmed it', () => {
  const q = dataQuality(input({ unconfirmed: ['ok0', 'ok1'] }));
  assert.equal(q.lines[0], '6 Szenarien · 4 konvergiert · 2 ohne Konvergenz-Flag');
  assert.equal(q.level, 'warning');
  assert.equal(q.findings, 2);
});

test('a scenario with a problem run is counted once, not again as unconfirmed', () => {
  const q = dataQuality(input({ scenarios: [...ok(1), scenario('B', 'completed', 'not_converged')], unconfirmed: ['B'] }));
  assert.equal(q.lines[0], '2 Szenarien · 1 konvergiert · 1 nicht konvergiert');
  assert.equal(q.findings, 1);
});

test('while the convergence status is not known, nothing is called converged', () => {
  const loading = dataQuality(input({ unconfirmed: null }));
  assert.equal(loading.level, 'unknown');
  assert.ok(!loading.lines.join(' ').includes('konvergiert'));
  const failed = dataQuality(input({ unconfirmed: null, convergenceError: 'Der Konvergenz-Status konnte nicht geladen werden.' }));
  assert.equal(failed.label, 'Datenqualität · unbekannt');
  assert.equal(failed.lines[0], 'Der Konvergenz-Status konnte nicht geladen werden.');
});

const finding = (over: object = {}) => ({ scenario: 'ok0', name: 'S01', outage: 'Wartung L5', finding: 'persists' as const, hours: 5, ...over });

test('a planned outage that does not act as planned turns the light amber and is named', () => {
  const q = dataQuality(input({ outageFindings: [finding(), finding({ finding: 'no_effect', hours: null }), finding({ finding: 'no_effect', hours: null })] }));
  assert.equal(q.level, 'warning');
  assert.equal(q.findings, 3);
  assert.ok(q.lines.includes('2 Freischaltungen ohne Wirkung in den Ergebnissen'));
  assert.ok(q.lines.includes('1 Freischaltung bleibt nach dem Fensterende abgeschaltet'));
});

test('a finding says which outage and for how long', () => {
  assert.equal(outageText(finding()), 'S01: Wartung L5 bleibt 5 h nach dem Fensterende abgeschaltet');
  assert.equal(outageText(finding({ finding: 'no_effect', hours: null })), 'S01: Wartung L5 wirkt nicht in den Ergebnissen');
  // A case named after its only outage is not named twice.
  assert.equal(outageText(finding({ name: 'Wartung L5', finding: 'no_effect', hours: null })), 'Wartung L5: wirkt nicht in den Ergebnissen');
});
