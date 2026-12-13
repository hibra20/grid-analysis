import { lazy, Suspense, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import CoffeeLoader from './ui/CoffeeLoader';
import { Waypoints } from 'lucide-react';

const DatabaseGraph = lazy(() => import('./DatabaseGraph'));

/** One click: a picture of the open database (tables, references, contents). Loaded only when opened.
 *  The window can be moved by its title bar and resized at the lower right corner (native `resize`). */
export default function DatabaseGraphDialog({ refreshKey = 0 }: { refreshKey?: number }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const drag = useRef<{ dx: number; dy: number } | null>(null);
  const [open, setOpen] = useState(false);

  function startDrag(e: ReactPointerEvent<HTMLDivElement>) {
    const el = dialog.current;
    if (!el || e.button !== 0 || (e.target as HTMLElement).closest('button')) return;
    const box = el.getBoundingClientRect();
    // A modal dialog is centred by `margin: auto`; the first move pins it to explicit coordinates.
    Object.assign(el.style, { position: 'fixed', margin: '0', left: `${box.left}px`, top: `${box.top}px` });
    drag.current = { dx: e.clientX - box.left, dy: e.clientY - box.top };
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  function moveDrag(e: ReactPointerEvent<HTMLDivElement>) {
    const el = dialog.current;
    if (!drag.current || !el) return;
    const left = Math.min(Math.max(8 - el.offsetWidth + 80, e.clientX - drag.current.dx), window.innerWidth - 80);
    const top = Math.min(Math.max(0, e.clientY - drag.current.dy), window.innerHeight - 40);
    el.style.left = `${left}px`;
    el.style.top = `${top}px`;
  }
  function endDrag(e: ReactPointerEvent<HTMLDivElement>) {
    drag.current = null;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
  }

  return (
    <>
      <button type="button" className="ab-chip topbar-icon" aria-label="Datenbank-Graph"
        title="Datenbank-Graph: Aufbau und Inhalt der geöffneten Datenbank"
        onClick={() => {
          // Re-open centred: forget the position of the previous session.
          const el = dialog.current;
          if (el) Object.assign(el.style, { position: '', margin: '', left: '', top: '' });
          setOpen(true);
          el?.showModal();
        }}><Waypoints size={16} aria-hidden /></button>
      <dialog ref={dialog} className="ab-dialog ab-dialog--wide ab-dialog--movable" aria-label="Datenbank-Graph" onClose={() => setOpen(false)}>
        <div className="ab-dialog__head" onPointerDown={startDrag} onPointerMove={moveDrag} onPointerUp={endDrag} onPointerCancel={endDrag}
          title="Titelleiste ziehen zum Verschieben, untere rechte Ecke zum Vergrößern">
          <h3 className="across-card__title">Datenbank · Aufbau und Inhalt</h3>
          <button type="button" className="ab-chip" onClick={() => dialog.current?.close()}>Close</button>
        </div>
        <div className="ab-dialog__body">
          {open && <Suspense fallback={<CoffeeLoader minHeight={320} label="Graph wird geladen …" />}><DatabaseGraph key={refreshKey} /></Suspense>}
        </div>
      </dialog>
    </>
  );
}
