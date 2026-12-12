import { databaseProblem, databaseProblemText, type DatabaseProblem } from './databaseProblem.ts';

export interface ValidationIssue {
  severity: 'error' | 'warning';
  code: string;
  field: string;
  expected: unknown;
  actual: unknown;
  solution: string;
  scenario: string | null;
  model: string | null;
}

export interface ValidationReport {
  version: number;
  checked_at: string;
  source: string;
  file: string;
  analysis: string | null;
  status: 'valid' | 'partial' | 'invalid';
  errors: number;
  warnings: number;
  issues: ValidationIssue[];
}

const object = (value: unknown): Record<string, unknown> | null => value !== null && typeof value === 'object' ? value as Record<string, unknown> : null;

export function isValidationReport(value: unknown): value is ValidationReport {
  const report = object(value);
  return !!report && typeof report.file === 'string' && typeof report.source === 'string'
    && typeof report.checked_at === 'string' && report.version === 1
    && (report.analysis === null || typeof report.analysis === 'string')
    && Number.isInteger(report.errors) && Number.isInteger(report.warnings) && Number(report.errors) >= 0 && Number(report.warnings) >= 0
    && ['valid', 'partial', 'invalid'].includes(String(report.status)) && Array.isArray(report.issues)
    && (report.errors === 0 ? report.status === (report.warnings === 0 ? 'valid' : 'partial') : report.status === 'invalid')
    && report.issues.filter((item: unknown) => object(item)?.severity === 'error').length === report.errors
    && report.issues.filter((item: unknown) => object(item)?.severity === 'warning').length === report.warnings
    && report.issues.every((issue: unknown) => {
      const item = object(issue);
      return !!item && ['error', 'warning'].includes(String(item.severity)) && typeof item.field === 'string' && typeof item.solution === 'string'
        && typeof item.code === 'string' && 'expected' in item && 'actual' in item;
    });
}

/** Keep data failures distinct from connectivity, API contracts and server outages. */
export function loadError(error: unknown): { kind: 'data' | 'network' | 'api' | 'server' | 'cancelled' | 'database'; message: string; report?: ValidationReport; problem?: DatabaseProblem } {
  // An outdated or invalid results file is named with its path, the versions and the fix, not as a generic failure.
  const problem = databaseProblem(error);
  if (problem) return { kind: 'database', message: databaseProblemText(problem), problem };
  const failure = object(error);
  const response = object(failure?.response);
  const body = object(response?.data);
  const details = object(body?.details);
  if (isValidationReport(details?.validation)) {
    const report = details.validation;
    const api = body?.error_code === 'REQUEST_VALIDATION_FAILED';
    return { kind: api ? 'api' : 'data', report,
      message: `${api ? 'API-Anfrage ungültig' : `Datenfehler in ${report.file}`}: ${report.errors} Fehler, ${report.warnings} Warnungen.` };
  }
  if (failure?.code === 'ERR_CANCELED') return { kind: 'cancelled', message: 'Laden abgebrochen.' };
  if (failure?.code === 'ECONNABORTED' || failure?.code === 'ETIMEDOUT') {
    return { kind: 'network', message: 'Zeitüberschreitung: Die Verbindung zum Backend hat zu lange gedauert. Serverstatus und Verbindung prüfen.' };
  }
  if (!response && (failure?.code === 'ERR_NETWORK' || failure?.isAxiosError)) {
    return { kind: 'network', message: 'Netzwerkfehler: Das Backend ist nicht erreichbar. Verbindung und laufenden Dashboard-Server prüfen.' };
  }
  const status = Number(response?.status);
  const detail = typeof body?.detail === 'string' ? body.detail : typeof body?.message === 'string' ? body.message : '';
  if (status >= 500) return { kind: 'server', message: `Serverfehler (HTTP ${status}). ${detail || 'Backend-Status und Serverprotokoll prüfen; dies ist kein bestätigter Datenfehler.'}` };
  if (response) return { kind: 'api', message: `API-Fehler (HTTP ${status}). ${detail || 'Die Anfrage oder API-Antwort entspricht nicht dem erwarteten Vertrag.'}` };
  return { kind: 'api', message: error instanceof Error ? error.message : 'Die Daten konnten nicht geladen werden: unerwartete API-Antwort.' };
}
