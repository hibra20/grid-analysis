import { Activity, useEffect, useRef, type ReactNode } from 'react';
import { useDataValidation } from '../hooks/useDataValidation';
import { downloadText, fileSafe } from '../util/csv';
import type { ValidationReport } from '../util/loadError';
import { SectionCard } from './across/shared';
import CoffeeLoader from './ui/CoffeeLoader';
import DatabaseProblemNotice from './DatabaseProblemNotice';
import { databaseProblemFromReport } from '../util/databaseProblem';

const text = (value: unknown) => typeof value === 'string' ? value : JSON.stringify(value, null, 2) ?? 'nicht angegeben';

export default function ValidationDetails({ report, title = 'Datenqualität · Validierung' }: { report: ValidationReport; title?: string }) {
  const invalid = report.status === 'invalid';
  // Another schema version: the raw findings would only repeat it in technical terms, so the short notice replaces them.
  const problem = databaseProblemFromReport(report);
  if (problem) return <div className="py-3 pr-5"><DatabaseProblemNotice problem={problem} /></div>;
  return <SectionCard title={title} collapsible={false} summary={`${report.errors} Fehler · ${report.warnings} Warnungen`}
    actions={<button type="button" className="ab-chip" onClick={() => downloadText(`validierung-${fileSafe(report.file)}.json`, JSON.stringify(report, null, 2), 'application/json;charset=utf-8')}>Bericht exportieren (JSON)</button>}>
    <p className="ab-sub break-words">Datei: {report.source} · Analyse: {report.analysis ?? 'nicht angegeben'}</p>
    <p className="ab-progress" role={invalid ? 'alert' : 'status'} data-tone={invalid ? 'failed' : undefined}>
      {invalid ? 'Diese Analyse kann wegen kritischer Datenfehler nicht geladen werden.' : report.warnings
        ? 'Nur die gültigen vorhandenen Ergebnisse werden angezeigt. Die folgenden Einschränkungen gelten für die gesamte Analyse, unabhängig von den Ansichtsfiltern.'
        : 'Datenstruktur, Metadaten und gespeicherte QDS-Zeitreihen wurden gegen das Backend-Schema geprüft.'}
      {' '}{report.errors} Fehler · {report.warnings} Warnungen.
    </p>
    {report.issues.length > 0 && <details open={invalid}>
      <summary className="ab-sub cursor-pointer">Alle Befunde anzeigen ({report.issues.length})</summary>
      <ol className="space-y-4 mt-3">
        {report.issues.map((item, i) => <li key={`${item.field}|${i}`} className="border-t border-[var(--grid-border)] pt-3">
          <p className="font-semibold break-words">{item.severity === 'error' ? 'Kritischer Fehler' : 'Warnung'} · {item.field}</p>
          <p className="ab-sub">Szenario: {item.scenario ?? 'analyseübergreifend'} · Netzmodell: {item.model ?? 'nicht angegeben'}</p>
          <dl className="text-sm space-y-1 mt-2">
            <dt className="font-semibold">Erwartete Struktur</dt><dd><pre className="whitespace-pre-wrap break-words">{text(item.expected)}</pre></dd>
            <dt className="font-semibold">Vorhandene Struktur</dt><dd><pre className="whitespace-pre-wrap break-words">{text(item.actual)}</pre></dd>
            <dt className="font-semibold">Lösungsvorschlag</dt><dd>{item.solution}</dd>
          </dl>
        </li>)}
      </ol>
    </details>}
  </SectionCard>;
}

/** Keep the current page, selection and filters available while withholding invalid result views. */
export function ValidationGate({ children, refreshKey }: { children: ReactNode; refreshKey: number }) {
  const { report, failedAttempt, pending, error, refresh, canDisplay } = useDataValidation();
  const previous = useRef(refreshKey);
  useEffect(() => {
    if (previous.current !== refreshKey) { previous.current = refreshKey; refresh(); }
  }, [refreshKey, refresh]);
  return <>
    {failedAttempt && <ValidationDetails report={failedAttempt} title="Zuletzt abgewiesener Ladevorgang / Import" />}
    {pending && <CoffeeLoader minHeight={420} label="Analysedaten werden validiert …" />}
    {error && <p className="ab-progress" data-tone="failed" role="alert">{error} <button type="button" className="ab-chip" onClick={refresh}>Erneut prüfen</button></p>}
    {report && report.status !== 'valid' && <ValidationDetails report={report} />}
    <Activity mode={canDisplay ? 'visible' : 'hidden'}>{children}</Activity>
  </>;
}
