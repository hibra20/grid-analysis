/** The free text of a case (case manager / planned outage description), shortened for one line of a table. */
export interface CaseDescription {
  /** The whole text, trimmed; for a tooltip or an expander. */
  full: string;
  /** One line: whitespace collapsed, cut with an ellipsis after `limit` characters. */
  short: string;
  /** True when `short` leaves out part of `full`. */
  truncated: boolean;
}

export const DESCRIPTION_PREVIEW_LIMIT = 100;

/** Null for a missing, empty or non-text description, so the caller can hide the line completely. */
export function caseDescription(text: unknown, limit = DESCRIPTION_PREVIEW_LIMIT): CaseDescription | null {
  if (typeof text !== 'string') return null;
  const full = text.trim();
  if (!full) return null;
  const line = full.replace(/\s+/g, ' ');
  const truncated = line.length > limit || line !== full;
  return { full, short: line.length > limit ? `${line.slice(0, Math.max(1, limit - 1)).trimEnd()}…` : line, truncated };
}
