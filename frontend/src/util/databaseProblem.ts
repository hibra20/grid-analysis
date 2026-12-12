import type { ValidationReport } from './loadError.ts';

/** The structured answer (HTTP 409) of a results database this version cannot read: another schema version or no
 *  results file at all. Backend: app/database_problems.py. */
export interface DatabaseProblem {
  code: 'database_outdated' | 'database_invalid';
  message: string;
  path: string | null;
  foundVersion: number | null;
  expectedVersion: number | null;
  /** older: written by an earlier version (delete or replace it); newer: this installation must be updated. */
  direction: 'older' | 'newer' | null;
  fixes: string[];
}

const object = (value: unknown): Record<string, unknown> | null => value !== null && typeof value === 'object' ? value as Record<string, unknown> : null;
const integer = (value: unknown): number | null => typeof value === 'number' && Number.isInteger(value) ? value : null;

/** The problem inside an axios error (or the plain response body), or null for every other failure. */
export function databaseProblem(error: unknown): DatabaseProblem | null {
  const failure = object(error);
  const body = object(object(failure?.response)?.data) ?? (failure && 'code' in failure && 'fixes' in failure ? failure : null);
  const code = body?.code;
  if (code !== 'database_outdated' && code !== 'database_invalid') return null;
  const fixes = Array.isArray(body?.fixes) ? body.fixes.filter((fix): fix is string => typeof fix === 'string') : [];
  const message = typeof body?.message === 'string' ? body.message : typeof body?.detail === 'string' ? body.detail : '';
  const direction = body?.direction === 'older' || body?.direction === 'newer' ? body.direction : null;
  return {
    code, message: message || 'Die Ergebnisdatenbank kann mit dieser Version nicht gelesen werden.',
    path: typeof body?.path === 'string' ? body.path : null,
    foundVersion: integer(body?.found_version), expectedVersion: integer(body?.expected_version), direction, fixes,
  };
}

/** Headline of the notice, in the wording of the cause. */
export function databaseProblemTitle(problem: DatabaseProblem): string {
  if (problem.code === 'database_invalid') return 'Ergebnisdatenbank ungültig · Results database not valid';
  return problem.direction === 'newer'
    ? 'Ergebnisdatenbank zu neu · Results database is newer than this installation'
    : 'Ergebnisdatenbank veraltet · Results database is outdated';
}

/** "Schema 1 gefunden, Schema 2 erwartet", or null when the file has no schema version to compare. */
export function databaseProblemVersions(problem: DatabaseProblem): string | null {
  if (problem.expectedVersion === null) return null;
  return problem.foundVersion === null
    ? `Keine Schema-Version gefunden, Schema ${problem.expectedVersion} erwartet`
    : `Schema ${problem.foundVersion} gefunden, Schema ${problem.expectedVersion} erwartet`;
}

/** One plain sentence for places that only show a string (a red box, a log line): message and numbered fixes. */
export function databaseProblemText(problem: DatabaseProblem): string {
  const steps = problem.fixes.map((fix, index) => `${index + 1}. ${fix}`);
  return [problem.message, ...steps].join(' ');
}

// The same steps the backend names (app/database_problems.py); used when only the validation report is at hand.
const FIX_ALTERNATIVES = [
  'Oder mit einer anderen Datenbank starten: Umgebungsvariable ANALYSIS_DB_PATH auf eine Ergebnisdatenbank dieser Version setzen.',
  'Oder im Dashboard über „Datenbank“ (Datenbankbibliothek) eine andere Datenbank öffnen.',
];

/** The validation report of a file of another schema version (issue schema_migrations.version) as a database problem,
 *  so the notice with path, versions and fixes can replace the raw list of findings; null for any other report. */
export function databaseProblemFromReport(report: ValidationReport): DatabaseProblem | null {
  const issue = report.issues.find(item => item.severity === 'error' && item.code === 'schema_version' && item.field === 'schema_migrations.version');
  const expected = integer(issue?.expected);
  const found = integer(issue?.actual);
  if (!issue || expected === null || found === null || found === expected) return null;
  const older = found < expected;
  const detail = `(Schema ${found}, erwartet: Schema ${expected}) und wird nicht gelesen.`;
  return {
    code: 'database_outdated', path: report.source || null, foundVersion: found, expectedVersion: expected, direction: older ? 'older' : 'newer',
    message: `Die Ergebnisdatenbank „${report.source}“ wurde mit einer ${older ? 'älteren' : 'neueren'} Programmversion geschrieben ${detail}`,
    fixes: [older ? 'Die Datenbank löschen (Windows: scripts/stop-dashboard.cmd -DeleteDatabase) und die Bewertung in PowerFactory neu rechnen.'
      : 'Diese Installation auf die neuere Version aktualisieren.', ...FIX_ALTERNATIVES],
  };
}
