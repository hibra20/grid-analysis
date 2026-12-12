import type { TimeRange } from './timeRange';

/** First recorded sample at/after t; missing instants are never invented. */
export function recordedIndex(times: readonly number[], t: number): number {
  let a = 0, b = times.length;
  while (a < b) { const mid = (a + b) >>> 1; if (times[mid] < t) a = mid + 1; else b = mid; }
  return a;
}

/** Intersect a requested period with recorded samples. A wholly stale period opens the actual complete course. */
export function recordedPeriod(times: readonly number[], range: TimeRange): TimeRange {
  if (!times.length) return { from: null, to: null };
  const first = range.from === null ? 0 : recordedIndex(times, range.from);
  let last = range.to === null ? times.length - 1 : recordedIndex(times, range.to);
  if (last === times.length || (range.to !== null && times[last] > range.to)) last--;
  if (first > last || first >= times.length || last < 0) return { from: times[0], to: times[times.length - 1] };
  return { from: times[first], to: times[last] };
}

export interface RecordedDay { day: number; start: number; end: number }
const days = new WeakMap<readonly number[], RecordedDay[]>();
/** Keep index spans, not another copy of a potentially large clock. */
export function recordedDays(times: readonly number[]): RecordedDay[] {
  const cached = days.get(times); if (cached) return cached;
  const result: RecordedDay[] = [];
  times.forEach((time, index) => {
    const day = Math.floor(time / 86400), previous = result[result.length - 1];
    if (previous?.day === day) previous.end = index + 1;
    else result.push({ day, start: index, end: index + 1 });
  });
  days.set(times, result); return result;
}
