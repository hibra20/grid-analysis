import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Info, X } from 'lucide-react';
import './infoBubble.css';

/** Supplementary help stays off the canvas until explicitly requested. */
export default function InfoBubble({ label, children, warning = false, icon }: { label: string; children: ReactNode | (() => ReactNode); warning?: boolean; icon?: ReactNode }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const [placement, setPlacement] = useState<CSSProperties>({});
  const id = useId();
  useLayoutEffect(() => {
    if (!open) return;
    const place = () => {
      const box = button.current?.getBoundingClientRect();
      if (!box) return;
      const width = Math.min(520, innerWidth - 32);
      const below = innerHeight - box.bottom - 16, above = box.top - 16;
      const up = below < 180 && above > below;
      setPlacement({ width, left: Math.max(16, Math.min(innerWidth - width - 16, box.right - width)),
        ...(up ? { bottom: innerHeight - box.top + 8 } : { top: box.bottom + 8 }),
        maxHeight: Math.max(80, Math.min(620, innerHeight * .65, (up ? above : below) - 8)) });
    };
    place(); window.addEventListener('resize', place); window.addEventListener('scroll', place, true);
    return () => { window.removeEventListener('resize', place); window.removeEventListener('scroll', place, true); };
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node) && !content.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.stopPropagation(); setOpen(false); button.current?.focus();
    };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape, true);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape, true); };
  }, [open]);
  return <div ref={root} className="info-bubble" data-warning={warning || undefined}>
    <button ref={button} type="button" className="nw-icon" aria-label={label} title={label} aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(value => !value)}>{icon ?? <Info size={16} />}</button>
    {open && createPortal(<div ref={content} id={id} role="dialog" aria-label={label} className="grid-theme-scope info-bubble__content" style={placement}>
      <header><strong>{label}</strong><button type="button" className="nw-icon" aria-label="Information schließen" onClick={() => { setOpen(false); button.current?.focus(); }}><X size={15}/></button></header>
      <div className="info-bubble__body">{typeof children === 'function' ? children() : children}</div>
    </div>, document.body)}
  </div>;
}
