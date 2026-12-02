import type { ValidationReport } from './loadError';

export function validationPresentation(report: ValidationReport | null, pending: boolean, error: string) {
  if (pending) return { tone: 'pending', label: 'Daten werden geprüft …' } as const;
  if (error || report?.status === 'invalid') return { tone: 'invalid', label: 'Datenprüfung fehlgeschlagen' } as const;
  if (!report) return { tone: 'unknown', label: 'Noch kein Prüfergebnis' } as const;
  if (report.status === 'partial') return { tone: 'partial', label: `Geladen · ${report.warnings} Hinweis${report.warnings === 1 ? '' : 'e'}` } as const;
  return { tone: 'valid', label: 'Datenstruktur geprüft' } as const;
}

const KEY = 'gridlens-database-load';
export function validationTime(value: string) {
  const timestamp=Date.parse(value);
  return Number.isFinite(timestamp) ? new Intl.DateTimeFormat('de-DE',{dateStyle:'medium',timeStyle:'short',timeZone:'UTC'}).format(timestamp)+' UTC' : value;
}
export function rememberDatabaseLoad(path: string) {
  try { sessionStorage.setItem(KEY, JSON.stringify({ path, created: Date.now() })); } catch { /* Persistent status remains available without tab storage. */ }
}
export function pendingDatabaseLoad(): string | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(KEY) ?? 'null');
    return typeof value?.path === 'string' && typeof value.created === 'number' && Date.now() - value.created < 120000 ? value.path : null;
  } catch { return null; }
}
export function clearDatabaseLoad() { try { sessionStorage.removeItem(KEY); } catch { /* Tab storage can be unavailable. */ } }
