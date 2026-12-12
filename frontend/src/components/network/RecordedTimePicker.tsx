import { useMemo } from 'react';
import { recordedDays, recordedIndex } from '../../util/recordedTimes';

const date = new Intl.DateTimeFormat('de-DE', { timeZone: 'UTC', dateStyle: 'medium' });
const time = new Intl.DateTimeFormat('de-DE', { timeZone: 'UTC', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });

/** Both dropdowns contain only recorded finite samples, including irregular clocks and missing days. */
export default function RecordedTimePicker({ label, caption, times, value, min, max, end = false, onChange }: {
  label: string; caption?: string; times: readonly number[]; value: number | null; min?: number | null; max?: number | null;
  end?: boolean; onChange: (time: number) => void;
}) {
  const days = useMemo(() => recordedDays(times), [times]);
  const lower = min == null ? 0 : recordedIndex(times, min);
  let upper = max == null ? times.length : recordedIndex(times, max);
  if (max != null && times[upper] === max) upper++;
  const availableDays = days.filter(day => day.end > lower && day.start < upper);
  const selected = days.find(day => day.day === Math.floor((value ?? 0) / 86400));
  const start = Math.max(lower, selected?.start ?? 0), stop = Math.min(upper, selected?.end ?? 0);
  const stamps = times.slice(start, stop);
  return <fieldset className="nw-recorded-time"><legend>{caption ?? label} · UTC</legend><div>
    <select aria-label={`${label} · Datum`} disabled={!availableDays.length} value={value === null ? '' : Math.floor(value / 86400)} onChange={event => {
      const day = availableDays.find(item => item.day === Number(event.target.value));
      if (day) onChange(times[end ? Math.min(upper, day.end) - 1 : Math.max(lower, day.start)]);
    }}>
      {!availableDays.length && <option value="">Keine Messwerte</option>}
      {availableDays.map(day => <option key={day.day} value={day.day}>{date.format(day.day * 86400000)}</option>)}
    </select>
    <select aria-label={`${label} · Zeitpunkt`} disabled={!stamps.length} value={value ?? ''} onChange={event => onChange(Number(event.target.value))}>
      {!stamps.length && <option value="">—</option>}
      {stamps.map(stamp => <option key={stamp} value={stamp}>{time.format(stamp * 1000)}</option>)}
    </select>
  </div></fieldset>;
}
