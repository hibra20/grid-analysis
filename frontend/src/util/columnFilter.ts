/**
 * Excel-like column filters for tables: per column a sort order and a condition.
 *
 * Text columns filter on a checklist of their values (Excel's "(Select all)" list); number columns on a range
 * from/to. Both can include or exclude empty cells. Columns combine with AND, like Excel's AutoFilter.
 */
export type ColumnType = 'text' | 'number';
export type CellValue = string | number | null | undefined;

export interface ColumnDef<T> {
  key: string;
  label: string;
  type: ColumnType;
  value: (row: T) => CellValue;
  /** Sort by this instead of `value` (e.g. a severity rank behind a status label). */
  sortValue?: (row: T) => CellValue;
  /** Type of `sortValue` (default: `type`). */
  sortType?: ColumnType;
}

export interface ColumnCondition {
  /** Text: the kept values; undefined keeps every value. */
  values?: string[];
  /** Number: inclusive range; null/undefined is open. */
  min?: number | null;
  max?: number | null;
  /** Keep empty cells (default true). */
  blanks?: boolean;
}

export type ColumnFilters = Record<string, ColumnCondition>;
export type ColumnSort = { key: string; dir: 1 | -1 } | null;

export const EMPTY_LABEL = '(Empty)';

const isBlank = (value: CellValue) => value === null || value === undefined || value === '' || (typeof value === 'number' && !Number.isFinite(value));
export const cellText = (value: CellValue) => (isBlank(value) ? '' : String(value));

export function isActive(condition: ColumnCondition | undefined): boolean {
  if (!condition) return false;
  return condition.values !== undefined || (condition.min ?? null) !== null || (condition.max ?? null) !== null || condition.blanks === false;
}

export function activeCount(filters: ColumnFilters): number {
  return Object.values(filters).filter(isActive).length;
}

function keeps<T>(column: ColumnDef<T>, condition: ColumnCondition, row: T): boolean {
  const value = column.value(row);
  if (isBlank(value)) return condition.blanks !== false && (condition.values === undefined || condition.values.includes(''));
  if (column.type === 'number') {
    const number = Number(value);
    if (condition.min != null && number < condition.min) return false;
    if (condition.max != null && number > condition.max) return false;
    return condition.values === undefined || condition.values.includes(cellText(value));
  }
  return condition.values === undefined || condition.values.includes(cellText(value));
}

function compare(a: CellValue, b: CellValue, type: ColumnType): number {
  const blankA = isBlank(a), blankB = isBlank(b);
  if (blankA || blankB) return blankA === blankB ? 0 : blankA ? 1 : -1; // empty cells last, in both directions
  if (type === 'number') return Number(a) - Number(b);
  return String(a).localeCompare(String(b), 'en', { numeric: true, sensitivity: 'base' });
}

/** The rows that pass every active column filter, in the chosen sort order (stable; empty cells last). */
export function applyColumnFilters<T>(rows: readonly T[], columns: readonly ColumnDef<T>[], filters: ColumnFilters, sort: ColumnSort): T[] {
  const active = columns.filter((c) => isActive(filters[c.key]));
  let result = active.length ? rows.filter((row) => active.every((c) => keeps(c, filters[c.key], row))) : [...rows];
  const sorted = sort && columns.find((c) => c.key === sort.key);
  if (sorted) {
    const read = sorted.sortValue ?? sorted.value;
    const type = sorted.sortValue ? sorted.sortType ?? sorted.type : sorted.type;
    const indexed = result.map((row, i) => ({ row, i, v: read(row) }));
    indexed.sort((x, y) => {
      const blankX = isBlank(x.v), blankY = isBlank(y.v);
      if (blankX || blankY) return blankX === blankY ? x.i - y.i : blankX ? 1 : -1;
      return compare(x.v, y.v, type) * sort!.dir || x.i - y.i;
    });
    result = indexed.map((x) => x.row);
  }
  return result;
}

/**
 * The distinct values of a column with their counts, as Excel lists them: among the rows that pass the *other*
 * columns' filters, sorted, the empty cell as ''.
 */
export function distinctValues<T>(rows: readonly T[], columns: readonly ColumnDef<T>[], filters: ColumnFilters, key: string): { value: string; count: number }[] {
  const column = columns.find((c) => c.key === key);
  if (!column) return [];
  const others = columns.filter((c) => c.key !== key && isActive(filters[c.key]));
  const counts = new Map<string, number>();
  const numbers = new Map<string, number>();
  for (const row of rows) {
    if (!others.every((c) => keeps(c, filters[c.key], row))) continue;
    const value = column.value(row);
    const text = cellText(value);
    counts.set(text, (counts.get(text) ?? 0) + 1);
    if (column.type === 'number' && text) numbers.set(text, Number(value));
  }
  return [...counts].map(([value, count]) => ({ value, count })).sort((a, b) => {
    if (!a.value || !b.value) return a.value === b.value ? 0 : a.value ? -1 : 1;
    return column.type === 'number' ? numbers.get(a.value)! - numbers.get(b.value)! : a.value.localeCompare(b.value, 'en', { numeric: true, sensitivity: 'base' });
  });
}
