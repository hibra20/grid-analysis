import { CircleCheck, CircleX, Database, LoaderCircle, ShieldCheck } from 'lucide-react';
import { databaseName } from '../util/databaseLibrary';
import { validationTime } from '../util/validationPresentation';
import type { ValidationReport } from '../util/loadError';

export type LoadPhase = 'loading' | 'validating' | 'ready' | 'error';

export default function DatabaseLoadProgress({ phase, path, report, failedStep }: {
  phase: LoadPhase; path: string; report: ValidationReport | null; failedStep: 'loading' | 'validating';
}) {
  return <section className="database-load-progress" aria-label="Datenbank laden und prüfen" aria-live="polite" aria-busy={phase === 'loading' || phase === 'validating'}>
    <strong>{databaseName(path)}</strong>
    <ol>
      {(['loading', 'validating'] as const).map((step, index) => {
        const failed = phase === 'error' && failedStep === step;
        const complete = phase === 'ready' || (step === 'loading' && (phase === 'validating' || (phase === 'error' && failedStep === 'validating')));
        const active = phase === step;
        const Icon = failed ? CircleX : active ? LoaderCircle : complete ? CircleCheck : step === 'loading' ? Database : ShieldCheck;
        return <li key={step} data-state={failed ? 'error' : active ? 'active' : complete ? (step === 'validating' && report?.status === 'partial' ? 'partial' : 'complete') : 'waiting'}>
          <Icon size={22} aria-hidden />
          <div><strong>{index + 1}. {step === 'loading' ? 'Daten laden' : 'Datenarchitektur validieren'}</strong>
            <p>{failed ? 'Fehlgeschlagen' : step === 'loading' ? (complete ? 'Datenbank geöffnet · Übersicht geladen' : 'Datei öffnen und Berechnungen einlesen …')
              : complete ? (report?.status === 'partial' ? `Prüfung abgeschlossen · ${report.warnings} Hinweise` : 'Prüfung bestanden')
                : active ? 'Struktur, Datentypen und gespeicherte Werte prüfen …' : 'Startet nach dem Laden'}</p></div>
        </li>;
      })}
    </ol>
    {phase === 'ready' && report && <p className="database-load-progress__result" data-tone={report.status}>
      {report.status === 'partial' ? 'Mit Hinweisen geladen' : 'Datenarchitektur validiert'} · {validationTime(report.checked_at)}
      <span>Bereit in der Liste. Mit „View“ anzeigen.</span>
    </p>}
  </section>;
}
