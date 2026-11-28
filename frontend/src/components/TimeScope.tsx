import { useEffect, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { setTimeRange, useTimeRange } from '../hooks/useTimeRange';
import { formatUtc, isWhole, parseUtc, WHOLE_PERIOD, type TimeRange } from '../util/timeRange';

export interface WindowChoice { label: string; start: number; end: number }

const STAMP = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', dateStyle: 'short', timeStyle: 'short' });
const rangeText = (range: TimeRange): string => isWhole(range) ? 'Whole period'
  : `${range.from === null ? '…' : STAMP.format(new Date(range.from * 1000))} – ${range.to === null ? '…' : STAMP.format(new Date(range.to * 1000))} UTC`;

/**
 * The time range of the whole evaluation, next to grids, voltage levels and cases: verdicts, key figures, matrices,
 * distributions, n-1 and redispatch cover only this span (UTC). The outage windows of the scenarios are offered as
 * quick choices.
 */
export default function TimeScope({ windows }: { windows: WindowChoice[] }) {
  const range = useTimeRange();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!box.current?.contains(event.target as Node)) setOpen(false); };
    const key = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false); };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', key); };
  }, [open]);
  return (
    <div ref={box} className="scope-list">
      <span className="grid-form-label">Time range (UTC)</span>
      <button type="button" className="scope-list__button" aria-expanded={open} data-narrowed={!isWhole(range) || undefined}
        onClick={() => setOpen((v) => !v)}>
        <span>{rangeText(range)}</span><ChevronDown size={14} />
      </button>
      {open && (
        <div className="scope-list__panel" role="dialog" aria-label="Time range of the evaluation" style={{ width: 360 }}>
          <label className="scope-list__item"><span style={{ minWidth: 40 }}>From</span>
            <input type="datetime-local" step={1} className="ab-control" value={formatUtc(range.from)}
              onChange={(e) => setTimeRange({ ...range, from: parseUtc(e.target.value) })} /></label>
          <label className="scope-list__item"><span style={{ minWidth: 40 }}>To</span>
            <input type="datetime-local" step={1} className="ab-control" value={formatUtc(range.to)}
              onChange={(e) => setTimeRange({ ...range, to: parseUtc(e.target.value) })} /></label>
          <button type="button" className="ab-chip" disabled={isWhole(range)} onClick={() => setTimeRange(WHOLE_PERIOD)}>Whole period</button>
          {windows.length > 0 && <>
            <p className="ab-sub">Outage windows</p>
            <div className="scope-list__items">
              {windows.map((w) => {
                const active = range.from === w.start && range.to === w.end;
                return (
                  <button key={`${w.label}|${w.start}`} type="button" className="scope-list__item" aria-pressed={active}
                    style={{ width: '100%', textAlign: 'left', fontWeight: active ? 700 : undefined }}
                    onClick={() => setTimeRange(active ? WHOLE_PERIOD : { from: w.start, to: w.end })}>
                    <span>{w.label}</span><span className="ab-sub">{STAMP.format(new Date(w.start * 1000))} – {STAMP.format(new Date(w.end * 1000))}</span>
                  </button>
                );
              })}
            </div>
          </>}
          <p className="ab-sub">Verdicts, key figures, matrices, distributions, n-1 and redispatch cover only this span.</p>
        </div>
      )}
    </div>
  );
}
