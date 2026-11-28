import { useDeferredValue, useMemo, useState } from 'react';
import type { Entry, FigureId } from '../../util/stateMatrix';
import { downloadText, fileSafe, toCsv } from '../../util/csv';
import { useColumnFilters } from '../../hooks/useColumnFilters';
import type { ColumnDef } from '../../util/columnFilter';
import FilterTh, { FilterStatus } from '../table/FilterTh';

const PAGE = 25;
const decimals = (unit: string | undefined) => (unit === '%' ? 1 : 3);
const shown = (value: number | null | undefined, unit: string | undefined) =>
  value === null || value === undefined ? '–' : `${value.toFixed(decimals(unit))} ${unit ?? ''}`.trim();
const change = (e: Entry) => (e.before === null || e.before === undefined || e.after === null || e.after === undefined ? null : e.after - e.before);
const signed = (value: number, unit: string | undefined) =>
  `${value > 0 ? '+' : ''}${value.toFixed(decimals(unit))} ${unit === '%' ? 'pp' : unit ?? ''}`.trim();
const STAMP = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', dateStyle: 'short', timeStyle: 'short' });

type Format = 'text' | 'value' | 'change' | 'time' | 'number' | 'factor';
/** The further columns, in this order; a column appears when a listed equipment has a value for it. */
const FIGURES: [FigureId, string, Format][] = [
  ['contingencyBefore', 'Contingency n-1', 'text'],
  ['limit', 'Limit', 'text'],
  ['excess', 'Above limit', 'change'],
  ['time', 'Time of value (UTC)', 'time'],
  ['pre', 'Before contingency (same time)', 'value'],
  ['contingencyHours', 'Hours above limit after contingency', 'number'],
  ['contingencyCount', 'Critical contingencies', 'number'],
  ['refMax', 'n-0', 'value'],
  ['outMax', "n-0'", 'value'],
  ['delta', 'Largest Δ same time', 'change'],
  ['deltaTime', 'Time of Δ (UTC)', 'time'],
  ['hours100', "n-0' hours > 100 %", 'number'],
  ['hours110', "n-0' hours > 110 %", 'number'],
  ['hours120', "n-0' hours > 120 %", 'number'],
  ['refIntensity', 'n-0 intensity PP·h', 'number'],
  ['intensity', "n-0' intensity PP·h", 'number'],
  ['lodf', 'LODF', 'factor'],
  ['refLow', 'n-0 min', 'value'],
  ['refHigh', 'n-0 max', 'value'],
  ['outLow', "n-0' min", 'value'],
  ['outHigh', "n-0' max", 'value'],
  ['rise', 'Largest rise', 'change'],
  ['riseTime', 'Time of rise (UTC)', 'time'],
  ['drop', 'Largest drop', 'change'],
  ['dropTime', 'Time of drop (UTC)', 'time'],
  ['hoursOutside', 'Hours outside band', 'number'],
];
const FORMAT = new Map<string, Format>(FIGURES.map(([key, , format]) => [key, format]));

/**
 * The equipment behind one figure of the network state matrix as a table: sortable and filterable columns, search,
 * CSV export of every filtered row. `compare` names the two values of a comparison; without it one value is shown,
 * named by `valueLabel`.
 */
export default function StateEquipmentTable({ entries, compare, valueLabel = 'Value', name }: {
  entries: Entry[]; compare?: [string, string]; valueLabel?: string; name: string;
}) {
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(PAGE);
  const deferred = useDeferredValue(query);
  const contingencies = useMemo(() => entries.some((e) => e.contingency), [entries]);
  const columns = useMemo<ColumnDef<Entry>[]>(() => {
    const main: ColumnDef<Entry>[] = [
      { key: 'name', label: 'Equipment', type: 'text', value: (e) => e.name },
      { key: 'kind', label: 'Class', type: 'text', value: (e) => e.kind },
      { key: 'grid', label: 'Grid', type: 'text', value: (e) => e.grid },
      { key: 'kv', label: 'kV', type: 'number', value: (e) => e.kv },
      ...(compare ? [{ key: 'before', label: compare[0], type: 'number' as const, value: (e: Entry) => e.before }] : []),
      { key: 'after', label: compare ? compare[1] : valueLabel, type: 'number', value: (e) => e.after },
      ...(compare ? [{ key: 'change', label: 'Δ', type: 'number' as const, value: change }] : []),
      { key: 'finding', label: 'Finding', type: 'text', value: (e) => e.finding },
      ...(contingencies ? [{ key: 'contingency', label: compare ? `Contingency ${compare[1]}` : 'Contingency', type: 'text' as const, value: (e: Entry) => e.contingency }] : []),
    ];
    // A figure that already is one of the compared values (n-0, n-0') is not repeated.
    const taken = new Set(main.map((c) => c.label));
    const further = FIGURES.filter(([key, label]) => !taken.has(label) && entries.some((e) => (e.figures?.[key] ?? null) !== null))
      .map(([key, label, format]): ColumnDef<Entry> => ({
        key, label, type: format === 'text' ? 'text' : 'number', value: (e) => e.figures?.[key] ?? null,
      }));
    return [...main, ...further];
  }, [compare, contingencies, entries, valueLabel]);
  const searched = useMemo(() => {
    const needle = deferred.trim().toLocaleLowerCase('en');
    return needle ? entries.filter((e) => [e.name, e.grid, e.contingency, e.figures?.contingencyBefore]
      .some((text) => typeof text === 'string' && text.toLocaleLowerCase('en').includes(needle))) : entries;
  }, [entries, deferred]);
  const table = useColumnFilters(searched, columns);
  const listed = table.rows.slice(0, limit);
  const numeric = (column: ColumnDef<Entry>) => column.type === 'number';
  const cell = (e: Entry, column: ColumnDef<Entry>) => {
    if (column.key === 'before') return shown(e.before, e.unit);
    if (column.key === 'after') return shown(e.after, e.unit);
    if (column.key === 'change') {
      const value = change(e);
      return value === null ? '–' : signed(value, e.unit);
    }
    const value = column.value(e);
    if (value === null || value === undefined) return '–';
    const format = FORMAT.get(column.key);
    if (typeof value !== 'number' || !format) return value;
    if (format === 'value') return shown(value, e.unit);
    if (format === 'change') return signed(value, e.unit);
    if (format === 'time') return STAMP.format(new Date(value * 1000));
    if (format === 'factor') return value.toFixed(3);
    return value.toLocaleString('en-GB', { maximumFractionDigits: 1 });
  };
  const exportCsv = () => downloadText(`${fileSafe(name)}.csv`, toCsv(
    [...columns.map((c) => c.label), 'Unit'],
    table.rows.map((e) => [...columns.map((c) => {
      const value = c.value(e) ?? null;
      return FORMAT.get(c.key) === 'time' && typeof value === 'number' ? new Date(value * 1000).toISOString() : value;
    }), e.unit ?? ''])));

  return (
    <div className="ab-state-table">
      <div className="ab-state-table__tools">
        <input type="search" className="ab-control" placeholder="Equipment, grid or contingency" aria-label={`Search ${name}`} value={query}
          onChange={(event) => { setQuery(event.target.value); setLimit(PAGE); }} />
        <button type="button" className="ab-chip" onClick={exportCsv} title="Download every row of the current filter and sort order as CSV">CSV</button>
        <FilterStatus table={table} noun="equipment" />
      </div>
      <div className="ab-scroll ab-table-wide">
        <table className="ab-table" aria-rowcount={listed.length + 1}>
          <thead><tr>{columns.map((c, i) => <FilterTh key={c.key} table={table} column={c.key} className={`${i === 0 ? 'ab-sticky' : ''} ${numeric(c) ? 'ab-num' : ''}`}
            format={FORMAT.get(c.key) === 'time' ? (v) => STAMP.format(new Date(Number(v) * 1000)) : undefined} />)}</tr></thead>
          <tbody>{listed.map((e) => <tr key={e.id}>{columns.map((c, i) => <td key={c.key} className={`${i === 0 ? 'ab-sticky' : ''} ${numeric(c) ? 'ab-num' : ''}`}>{cell(e, c)}</td>)}</tr>)}</tbody>
        </table>
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-[var(--grid-muted)]">
        <span>{listed.length.toLocaleString('en-GB')} of {table.rows.length.toLocaleString('en-GB')} equipment items</span>
        {table.rows.length > limit && <button type="button" className="ab-chip" onClick={() => setLimit((n) => n + 100)}>Show {Math.min(100, table.rows.length - limit)} more</button>}
      </div>
    </div>
  );
}
