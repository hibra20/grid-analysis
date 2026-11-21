/**
 * One text filter for tables and the network map.
 *
 * - Several patterns separated by commas or semicolons; a row matches when any positive pattern matches.
 * - A pattern without `*` or `?` matches anywhere in the text (case-insensitive): `LK` finds "Line LK3".
 * - `*` stands for any characters, `?` for exactly one; with a wildcard the pattern covers a whole word of the
 *   text: `LK*` finds "LK3 Nord" and "Line LK3" but not "Line BLK3"; `L?3` finds "L13".
 * - A pattern starting with `-` excludes matching rows: `LK*, -LK9*`.
 * - Spaces inside a pattern are kept: `Line L1` is one pattern.
 */
export type TextMatcher = (...texts: (string | number | null | undefined)[]) => boolean;

interface Pattern { test: (text: string) => boolean }

const escape = (text: string) => text.replace(/[.+^${}()|[\]\\]/g, '\\$&');

function compile(raw: string): Pattern {
  const text = raw.toLowerCase();
  if (!/[*?]/.test(text)) return { test: (value) => value.includes(text) };
  const body = escape(text).replace(/\*/g, '.*').replace(/\?/g, '.');
  // Word boundaries are any non-alphanumeric character, so "Line_LK3" and "LK3/Nord" both match `LK*`.
  const expression = new RegExp(`(?:^|[^\\p{L}\\p{N}])${body}(?:$|[^\\p{L}\\p{N}])`, 'u');
  return { test: (value) => expression.test(value) };
}

/** A matcher for `query`; an empty query matches everything. */
export function textMatcher(query: string): TextMatcher {
  const parts = query.split(/[,;]/).map((part) => part.trim()).filter(Boolean);
  const include: Pattern[] = [];
  const exclude: Pattern[] = [];
  for (const part of parts) {
    if (part.startsWith('-') && part.length > 1) exclude.push(compile(part.slice(1).trim()));
    else if (part !== '-') include.push(compile(part));
  }
  if (!include.length && !exclude.length) return () => true;
  return (...texts) => {
    const value = texts.filter((t) => t !== null && t !== undefined && t !== '').join(' \u0000 ').toLowerCase();
    if (exclude.some((p) => p.test(value))) return false;
    return include.length === 0 || include.some((p) => p.test(value));
  };
}

/** Rows of `rows` whose texts (from `textsOf`) match `query`; the same array when the query is empty. */
export function filterRows<T>(rows: readonly T[], query: string, textsOf: (row: T) => (string | number | null | undefined)[]): T[] {
  if (!query.trim()) return rows as T[];
  const matches = textMatcher(query);
  return rows.filter((row) => matches(...textsOf(row)));
}

export const TEXT_FILTER_HELP =
  'Text anywhere in the row. Several patterns: comma. Wildcards: * (any), ? (one character). Exclude: -pattern.';
