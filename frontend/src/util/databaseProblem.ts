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
  /** What the user can do, in plain words. */
  fixes: string[];
  /** Commands and variable names, shown only on request. */
  technical: string[];
}

const strings = (value: unknown): string[] => Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];

const object = (value: unknown): Record<string, unknown> | null => value !== null && typeof value === 'object' ? value as Record<string, unknown> : null;
const integer = (value: unknown): number | null => typeof value === 'number' && Number.isInteger(value) ? value : null;

/** The problem inside an axios error (or the plain response body), or null for every other failure. */
export function databaseProblem(error: unknown): DatabaseProblem | null {
  const failure = object(error);
  const body = object(object(failure?.response)?.data) ?? (failure && 'code' in failure && 'fixes' in failure ? failure : null);
  const code = body?.code;
  if (code !== 'database_outdated' && code !== 'database_invalid') return null;
  const fixes = strings(body?.fixes);
  const message = typeof body?.message === 'string' ? body.message : typeof body?.detail === 'string' ? body.detail : '';
  const direction = body?.direction === 'older' || body?.direction === 'newer' ? body.direction : null;
  return {
    code, message: message || 'Diese Datenbank kann nicht gelesen werden.',
    path: typeof body?.path === 'string' ? body.path : null,
    foundVersion: integer(body?.found_version), expectedVersion: integer(body?.expected_version), direction, fixes,
    technical: strings(body?.technical),
  };
}

/** Headline of the notice; the sentence below it names the cause. */
export const DATABASE_PROBLEM_TITLE = 'Datenbank kann nicht geöffnet werden';

/** "Schema 1 gefunden, Schema 2 erwartet", or null when the file has no schema version to compare. */
export function databaseProblemVersions(problem: DatabaseProblem): string | null {
  if (problem.expectedVersion === null) return null;
  return problem.foundVersion === null
    ? `Keine Schema-Version gefunden, Schema ${problem.expectedVersion} erwartet`
    : `Schema ${problem.foundVersion} gefunden, Schema ${problem.expectedVersion} erwartet`;
}

/** For places that only show a string (a red box, a log line): what happened and what to do. */
export function databaseProblemText(problem: DatabaseProblem): string {
  return [problem.message, ...problem.fixes].join(' ');
}

/** The validation report of a file of another schema version (issue schema_migrations.version) as a database problem,
 *  so one short notice can replace the raw list of findings; null for any other report. The wording is the same as
 *  the backend's (app/database_problems.py). */
export function databaseProblemFromReport(report: ValidationReport): DatabaseProblem | null {
  const issue = report.issues.find(item => item.severity === 'error' && item.code === 'schema_version' && item.field === 'schema_migrations.version');
  const expected = integer(issue?.expected);
  const found = integer(issue?.actual);
  if (!issue || expected === null || found === null || found === expected) return null;
  const older = found < expected;
  return {
    code: 'database_outdated', path: report.source || null, foundVersion: found, expectedVersion: expected, direction: older ? 'older' : 'newer',
    message: `Diese Datenbank stammt aus einer ${older ? 'älteren' : 'neueren'} Programmversion.`,
    fixes: [older ? 'Öffnen Sie eine andere Datenbank oder rechnen Sie die Bewertung in PowerFactory neu.'
      : 'Aktualisieren Sie das Programm oder öffnen Sie eine andere Datenbank.'],
    technical: [...(older ? ['Vor dem Neurechnen die alte Datenbank löschen (Windows: scripts/stop-dashboard.cmd -DeleteDatabase).'] : []),
      'Andere Datei beim Start wählen: Umgebungsvariable ANALYSIS_DB_PATH.'],
  };
}
