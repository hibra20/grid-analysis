import { useEffect, useRef, useState, type RefObject } from 'react';
import { CircleCheck, CircleHelp, CircleX, LoaderCircle, TriangleAlert, X } from 'lucide-react';
import { useDataValidation } from '../hooks/useDataValidation';
import { clearDatabaseLoad, pendingDatabaseLoad, validationPresentation, validationTime } from '../util/validationPresentation';
import ValidationDetails from './ValidationDetails';
import './dataValidationStatus.css';

const ICONS = { valid: CircleCheck, partial: TriangleAlert, invalid: CircleX, pending: LoaderCircle, unknown: CircleHelp };

/** The validation report dialog; the caller opens it with `dialogRef.current?.showModal()`. */
export function ValidationReportDialog({ dialogRef }: { dialogRef: RefObject<HTMLDialogElement | null> }) {
  const { report, pending, error, refresh } = useDataValidation();
  const outcome = validationPresentation(report, pending, error);
  const Icon = ICONS[outcome.tone];
  return <dialog ref={dialogRef} className="grid-theme-scope validation-report-dialog" aria-label="Prüfstatus der aktiven Datenbank">
    <header><h2>Prüfstatus der aktiven Datenbank</h2><button type="button" className="ab-chip" aria-label="Prüfbericht schließen" onClick={() => dialogRef.current?.close()}><X size={18}/></button></header>
    <p className="validation-status" data-tone={outcome.tone}><Icon size={18}/>{outcome.label}</p>
    {pending && <p>Das Backend prüft die gespeicherten Daten. Das Ergebnis wird hier nach Abschluss angezeigt.</p>}
    {error && <p role="alert">{error}</p>}
    {report && <><p className="validation-report-stamp">Geprüft: {validationTime(report.checked_at)} · {report.file}</p><ValidationDetails report={report}/></>}
    <p className="validation-report-scope">Die Datenprüfung bestätigt die technische Datenstruktur und die im Bericht genannten Prüfungen. Konvergenz und fachliche Bewertung werden gesondert angezeigt.</p>
    <button type="button" className="ab-chip" disabled={pending} onClick={refresh}>Erneut prüfen</button>
  </dialog>;
}

export default function DataValidationStatus({ compact = false }: { compact?: boolean }) {
  const { report, pending, error } = useDataValidation();
  const outcome = validationPresentation(report, pending, error);
  const Icon = ICONS[outcome.tone];
  const dialog = useRef<HTMLDialogElement>(null);
  const file = report?.file;
  return <>
    <button type="button" className={`validation-status${compact ? ' validation-status--rail' : ''}`} data-tone={outcome.tone}
      aria-label={`${outcome.label}${file ? ` · ${file}` : ''} · Prüfbericht öffnen`} title={`${outcome.label}${file ? ` · ${file}` : ''}`}
      onClick={() => dialog.current?.showModal()}>
      <Icon size={compact ? 18 : 15} aria-hidden />
      <span className={compact ? 'lp-rail__text' : undefined}>{outcome.label}</span>
    </button>
    <ValidationReportDialog dialogRef={dialog}/>
  </>;
}

/** A database switch reloads the application; acknowledge only the matching backend report. */
export function DatabaseLoadFeedback() {
  const [path] = useState(pendingDatabaseLoad);
  const [dismissed, setDismissed] = useState(false);
  const [interacted, setInteracted] = useState(false);
  const { report, pending, error } = useDataValidation();
  const outcome = validationPresentation(report, pending, error);
  const matches = !!path && (!report || report.source === path);
  useEffect(() => {
    if (!path || pending) return;
    clearDatabaseLoad();
    if (outcome.tone !== 'valid' || interacted) return;
    const timer = setTimeout(() => setDismissed(true), 6500);
    return () => clearTimeout(timer);
  }, [path, pending, outcome.tone, interacted]);
  if (!matches || dismissed) return null;
  const Icon = ICONS[outcome.tone];
  return <aside className="database-load-feedback grid-theme-scope" data-tone={outcome.tone} aria-label="Ergebnis des Datenbankladens" onPointerDownCapture={()=>setInteracted(true)} onFocusCapture={()=>setInteracted(true)}>
    <Icon className="database-load-feedback__icon" size={30} aria-hidden />
    <div role={outcome.tone === 'invalid' ? 'alert' : 'status'}>
      <strong>{outcome.tone === 'valid' ? 'Datenprüfung bestanden' : outcome.label}</strong>
      <p>{report?.file ?? path.split(/[\\/]/).at(-1)}</p>
      {report && <small>{report.errors} Fehler · {report.warnings} Hinweise · Geprüft: {validationTime(report.checked_at)}</small>}
      {!pending && <DataValidationStatus/>}
    </div>
    <button type="button" aria-label="Ladebestätigung schließen" onClick={() => setDismissed(true)}><X size={16}/></button>
  </aside>;
}
