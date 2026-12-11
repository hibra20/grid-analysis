/**
 * The time range of the time courses: epoch seconds (UTC), each end open when null. It travels in the address as
 * ?from=…&to=… (ISO, UTC, minutes), so a link opens the same span.
 */
export interface TimeRange {
  from: number | null;
  to: number | null;
}

export const WHOLE_PERIOD: TimeRange = { from: null, to: null };

/** Epoch seconds of an ISO time; a time without zone counts as UTC. Null when empty or not a time. */
export function parseUtc(value: string | null | undefined): number | null {
  if (!value) return null;
  const ms = Date.parse(/(?:[zZ]|[+-]\d\d:?\d\d)$/.test(value) ? value : `${value}Z`);
  return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
}

/** The ISO form of an epoch time in UTC, to the minute or, when it has them, to the second (an outage window ends at
 *  hh:59:59), as a datetime-local input and the address take it. */
export function formatUtc(t: number | null): string {
  return t === null ? '' : new Date(t * 1000).toISOString().slice(0, t % 60 ? 19 : 16);
}

/** A range from the two address values; ends that are swapped are put in order. */
export function rangeFrom(from: string | null, to: string | null): TimeRange {
  const a = parseUtc(from);
  const b = parseUtc(to);
  return a !== null && b !== null && b < a ? { from: b, to: a } : { from: a, to: b };
}

export const isWhole = (range: TimeRange) => range.from === null && range.to === null;
