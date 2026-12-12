import type { ValidationReport } from './loadError.ts';
import type { ResultScenario } from './resultProvenance.ts';

/**
 * Traffic light for the data quality in the dashboard head. Derived from data the app already has:
 * the backend validation report (structure) and the status of every run in the results overview.
 *
 * ok       validation completed without findings and every run of every scenario is 'completed'
 * warning  validated, but validation warnings, or runs that are incomplete / not converged / failed
 * critical validation rejected the data (or could not be completed because of an error), or the results database
 *          has another schema version or is not a results file
 * unknown  nothing to judge yet: validation pending or missing, results not loaded or none stored
 */
export type DataQualityLevel = 'ok' | 'warning' | 'critical' | 'unknown';

export interface DataQualityInput {
  report: ValidationReport | null;
  pending: boolean;
  /** Error text of the validation request itself. */
  error: string;
  /** null while the results overview has not been loaded (or failed to load). */
  scenarios: readonly ResultScenario[] | null;
  /** Why the results overview could not be loaded; empty or absent: no failure. */
  resultsError?: string;
  /** The results database itself is unusable (schema version, not a results file): critical, not just unknown. */
  databaseProblem?: boolean;
}

export interface DataQualityCounts {
  scenarios: number;
  /** Every run of the scenario is 'completed' (or records no status, like results of older imports). */
  converged: number;
  /** Worst run of the scenario is 'incomplete' or 'partial': time points without a result. */
  incomplete: number;
  notConverged: number;
  failed: number;
}

export interface DataQuality {
  level: DataQualityLevel;
  /** Short chip text, e.g. "Datenqualität · 2 Hinweise". */
  label: string;
  /** Lines for the tooltip / popover, most important first. */
  lines: string[];
  counts: DataQualityCounts;
  /** Number of findings behind an amber light: validation warnings plus scenarios with problem runs. */
  findings: number;
}

const SEVERITY: Record<string, 'incomplete' | 'notConverged' | 'failed'> = {
  incomplete: 'incomplete', partial: 'incomplete', not_converged: 'notConverged', failed: 'failed',
};
const RANK = { incomplete: 1, notConverged: 2, failed: 3 } as const;

/** Scenario counts by their worst run. A run without a status is not judged and does not count against the scenario. */
export function scenarioCounts(scenarios: readonly ResultScenario[]): DataQualityCounts {
  const counts: DataQualityCounts = { scenarios: scenarios.length, converged: 0, incomplete: 0, notConverged: 0, failed: 0 };
  for (const scenario of scenarios) {
    let worst: keyof typeof RANK | null = null;
    for (const run of scenario.runs) {
      if (!run.status || run.status === 'completed') continue;
      // An unknown status is treated like an incomplete run: it must not look green.
      const kind = SEVERITY[run.status] ?? 'incomplete';
      if (worst === null || RANK[kind] > RANK[worst]) worst = kind;
    }
    if (worst === null) counts.converged += 1; else counts[worst] += 1;
  }
  return counts;
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function scenarioLine(counts: DataQualityCounts): string {
  const parts = [plural(counts.scenarios, 'Szenario', 'Szenarien'), `${counts.converged} konvergiert`];
  if (counts.incomplete) parts.push(`${counts.incomplete} unvollständig`);
  if (counts.notConverged) parts.push(`${counts.notConverged} nicht konvergiert`);
  if (counts.failed) parts.push(`${counts.failed} fehlgeschlagen`);
  return parts.join(' · ');
}

export function dataQuality({ report, pending, error, scenarios, resultsError = '', databaseProblem = false }: DataQualityInput): DataQuality {
  const counts = scenarios ? scenarioCounts(scenarios) : { scenarios: 0, converged: 0, incomplete: 0, notConverged: 0, failed: 0 };
  const problemScenarios = counts.incomplete + counts.notConverged + counts.failed;
  const make = (level: DataQualityLevel, label: string, lines: string[], findings = 0): DataQuality =>
    ({ level, label: `Datenqualität · ${label}`, lines, counts, findings });

  // Scenarios still shown from an earlier answer say nothing about a database that is now unusable.
  if (databaseProblem) return make('critical', 'Fehler', [resultsError || 'Die Ergebnisdatenbank kann nicht gelesen werden.']);
  // Same rule as validationPresentation: only a completed, successful backend report may count as validated.
  if (pending) return make('unknown', 'wird geprüft', ['Das Backend prüft die gespeicherten Daten.']);
  if (error || report?.status === 'invalid') {
    const detail = report?.status === 'invalid' ? `${report.errors} Fehler in der Datenprüfung` : 'Datenprüfung fehlgeschlagen';
    return make('critical', 'Fehler', [error || detail, ...(scenarios ? [scenarioLine(counts)] : [])]);
  }
  if (!report) return make('unknown', 'unbekannt', ['Noch kein Prüfergebnis.']);

  // 'partial' always counts as at least one finding, even if the report lists no warning.
  const warnings = report.status === 'partial' ? Math.max(report.warnings, 1) : 0;
  const structure = report.status === 'partial'
    ? `Datenstruktur mit ${plural(warnings, 'Hinweis', 'Hinweisen')} geladen`
    : 'Datenstruktur geprüft';
  if (!scenarios && resultsError) return make('unknown', 'unbekannt', [resultsError, structure]);
  if (!scenarios) return make('unknown', 'Ergebnisse werden geladen', [structure, 'Der Status der Szenarien ist noch nicht bekannt.']);
  if (counts.scenarios === 0) return make('unknown', 'keine Ergebnisse', [structure, 'Keine Szenario-Ergebnisse gespeichert.']);

  const findings = warnings + problemScenarios;
  const lines = [scenarioLine(counts), structure];
  if (findings > 0) return make('warning', plural(findings, 'Hinweis', 'Hinweise'), lines, findings);
  return make('ok', 'in Ordnung', lines);
}
