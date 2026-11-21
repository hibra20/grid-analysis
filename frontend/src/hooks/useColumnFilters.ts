import { useCallback, useMemo, useState } from 'react';
import { activeCount, applyColumnFilters, type ColumnCondition, type ColumnDef, type ColumnFilters, type ColumnSort } from '../util/columnFilter';

export interface ColumnTable<T> {
  /** Every row given to the table (the value lists are built from these). */
  all: readonly T[];
  /** The rows after the column filters, in the chosen order. */
  rows: T[];
  columns: readonly ColumnDef<T>[];
  filters: ColumnFilters;
  sort: ColumnSort;
  active: number;
  setCondition: (key: string, condition: ColumnCondition | undefined) => void;
  setSort: (sort: ColumnSort) => void;
  clear: () => void;
  /** True once a column filter was opened or a column sorted: a server-paged table then loads every row. */
  engaged: boolean;
  engage: () => void;
}

/** Excel-like column filters and sorting for one table (see util/columnFilter). */
export function useColumnFilters<T>(rows: readonly T[], columns: readonly ColumnDef<T>[], initialSort: ColumnSort = null): ColumnTable<T> {
  const [filters, setFilters] = useState<ColumnFilters>({});
  const [sort, setSort] = useState<ColumnSort>(initialSort);
  const [engaged, setEngaged] = useState(false);
  const engage = useCallback(() => setEngaged(true), []);
  const filtered = useMemo(() => applyColumnFilters(rows, columns, filters, sort), [rows, columns, filters, sort]);
  const setCondition = useCallback((key: string, condition: ColumnCondition | undefined) => {
    setFilters((current) => {
      const next = { ...current };
      if (condition) next[key] = condition; else delete next[key];
      return next;
    });
  }, []);
  const clear = useCallback(() => { setFilters({}); setSort(initialSort); }, [initialSort]);
  return { all: rows, rows: filtered, columns, filters, sort, active: activeCount(filters), setCondition, setSort, clear, engaged, engage };
}
