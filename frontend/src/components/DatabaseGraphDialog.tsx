import { lazy, Suspense, useRef, useState } from 'react';
import CoffeeLoader from './ui/CoffeeLoader';

const DatabaseGraph = lazy(() => import('./DatabaseGraph'));

/** One click: a picture of the open database (tables, references, contents). Loaded only when opened. */
export default function DatabaseGraphDialog({ refreshKey = 0 }: { refreshKey?: number }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="ab-chip" title="Aufbau und Inhalt der geöffneten Datenbank als Graph"
        onClick={() => { setOpen(true); dialog.current?.showModal(); }}>DB-Graph</button>
      <dialog ref={dialog} className="ab-dialog ab-dialog--wide" aria-label="Datenbank-Graph" onClose={() => setOpen(false)}>
        <div className="ab-dialog__head">
          <h3 className="across-card__title">Datenbank · Aufbau und Inhalt</h3>
          <button type="button" className="ab-chip" onClick={() => dialog.current?.close()}>Close</button>
        </div>
        {open && <Suspense fallback={<CoffeeLoader minHeight={320} label="Graph wird geladen …" />}><DatabaseGraph key={refreshKey} /></Suspense>}
      </dialog>
    </>
  );
}
