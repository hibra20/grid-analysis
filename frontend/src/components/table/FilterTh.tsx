import { useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { ArrowDownWideNarrow, ArrowUpNarrowWide, ChevronDown, Filter, X } from 'lucide-react';
import { distinctValues, isActive, type ColumnCondition } from '../../util/columnFilter';
import { FilterLanguage } from './filterLanguage';
import type { ColumnTable } from '../../hooks/useColumnFilters';

const ROW = 24;
const LIST_HEIGHT = 216;

/** A long value list: only the rows in view are in the DOM (a column can hold tens of thousands of values). */
function ValueList({ items, checked, onToggle, format, empty }: {
  items: { value: string; count: number }[];
  checked: (value: string) => boolean;
  onToggle: (value: string) => void;
  format: (value: string) => string;
  empty: string;
}) {
  const [top, setTop] = useState(0);
  const first = Math.max(0, Math.floor(top / ROW) - 4);
  const last = Math.min(items.length, first + Math.ceil(LIST_HEIGHT / ROW) + 8);
  return (
    <div className="col-filter__list" style={{ height: Math.min(LIST_HEIGHT, items.length * ROW + 2) }} onScroll={(e) => setTop(e.currentTarget.scrollTop)}>
      <div style={{ height: items.length * ROW, position: 'relative' }}>
        {items.slice(first, last).map((item, k) => (
          <label key={item.value} className="col-filter__item" style={{ top: (first + k) * ROW }}>
            <input type="checkbox" checked={checked(item.value)} onChange={() => onToggle(item.value)} />
            <span className="col-filter__value">{item.value ? format(item.value) : empty}</span>
            <span className="col-filter__count">{item.count.toLocaleString('en-GB')}</span>
          </label>
        ))}
      </div>
    </div>
  );
}

function Popover<T>({ table, column, anchor, onClose, format }: {
  table: ColumnTable<T>;
  column: string;
  anchor: HTMLElement;
  onClose: () => void;
  format: (value: string) => string;
}) {
  const text = useContext(FilterLanguage);
  const def = table.columns.find((c) => c.key === column)!;
  const condition = table.filters[column];
  const values = useMemo(() => distinctValues(table.all, table.columns, table.filters, column), [table.all, table.columns, table.filters, column]);
  const [search, setSearch] = useState('');
  const [chosen, setChosen] = useState<Set<string> | null>(() => (condition?.values ? new Set(condition.values) : null));
  const [min, setMin] = useState(condition?.min == null ? '' : String(condition.min));
  const [max, setMax] = useState(condition?.max == null ? '' : String(condition.max));
  const [blanks, setBlanks] = useState(condition?.blanks !== false);
  const box = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({ left: 0, top: 0 });
  const needle = search.trim().toLowerCase();
  const shown = useMemo(() => (needle ? values.filter((v) => (v.value ? format(v.value) : text.empty).toLowerCase().includes(needle)) : values),
    [values, needle, format, text.empty]);
  const isChecked = (value: string) => (chosen ? chosen.has(value) : true);
  const allShownChecked = shown.every((v) => isChecked(v.value));

  useLayoutEffect(() => {
    const place = () => {
      const rect = anchor.getBoundingClientRect();
      const width = box.current?.offsetWidth ?? 280, height = box.current?.offsetHeight ?? 380;
      setPosition({
        left: Math.max(8, Math.min(rect.left, window.innerWidth - width - 8)),
        top: rect.bottom + 4 + height > window.innerHeight ? Math.max(8, rect.top - height - 4) : rect.bottom + 4,
      });
    };
    place();
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    return () => { window.removeEventListener('resize', place); window.removeEventListener('scroll', place, true); };
  }, [anchor]);
  useEffect(() => {
    const outside = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node) && !anchor.contains(event.target as Node)) onClose();
    };
    const key = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('pointerdown', outside, true); document.removeEventListener('keydown', key); };
  }, [anchor, onClose]);

  const toggle = (value: string) => setChosen((current) => {
    const next = new Set(current ?? values.map((v) => v.value));
    if (next.has(value)) next.delete(value); else next.add(value);
    return next;
  });
  const toggleShown = () => setChosen((current) => {
    const next = new Set(current ?? values.map((v) => v.value));
    for (const v of shown) { if (allShownChecked) next.delete(v.value); else next.add(v.value); }
    return next;
  });
  const apply = () => {
    // Excel: with a search, OK keeps exactly the ticked matches.
    let kept = chosen;
    if (needle) kept = new Set(shown.map((v) => v.value).filter((v) => isChecked(v)));
    const everything = !kept || values.every((v) => kept!.has(v.value));
    const next: ColumnCondition = {
      ...(everything ? {} : { values: [...kept!] }),
      ...(def.type === 'number' && min.trim() !== '' && Number.isFinite(Number(min.replace(',', '.'))) ? { min: Number(min.replace(',', '.')) } : {}),
      ...(def.type === 'number' && max.trim() !== '' && Number.isFinite(Number(max.replace(',', '.'))) ? { max: Number(max.replace(',', '.')) } : {}),
      ...(blanks ? {} : { blanks: false }),
    };
    table.setCondition(column, isActive(next) ? next : undefined);
    onClose();
  };
  const sortBy = (dir: 1 | -1) => { table.setSort({ key: column, dir }); onClose(); };

  return createPortal(
    <div ref={box} className="grid-theme-scope col-filter" role="dialog" aria-label={`${text.filter} ${def.label}`} style={position}
      onKeyDown={(e) => { if (e.key === 'Enter' && (e.target as HTMLElement).tagName === 'INPUT' && (e.target as HTMLInputElement).type !== 'checkbox') apply(); }}>
      <button type="button" className="col-filter__action" onClick={() => sortBy(1)}><ArrowUpNarrowWide size={14} />{def.type === 'number' ? text.sortUpNumber : text.sortUpText}</button>
      <button type="button" className="col-filter__action" onClick={() => sortBy(-1)}><ArrowDownWideNarrow size={14} />{def.type === 'number' ? text.sortDownNumber : text.sortDownText}</button>
      <button type="button" className="col-filter__action" disabled={!isActive(condition)} onClick={() => { table.setCondition(column, undefined); onClose(); }}>
        <X size={14} />{text.clear(def.label)}</button>
      <hr />
      {def.type === 'number' && (
        <div className="col-filter__range">
          <label>{text.from}<input type="text" inputMode="decimal" value={min} onChange={(e) => setMin(e.target.value)} placeholder={text.any} /></label>
          <label>{text.to}<input type="text" inputMode="decimal" value={max} onChange={(e) => setMax(e.target.value)} placeholder={text.any} /></label>
        </div>
      )}
      <input type="search" className="col-filter__search" placeholder={text.search} value={search} onChange={(e) => setSearch(e.target.value)} autoFocus />
      <label className="col-filter__all">
        <input type="checkbox" checked={allShownChecked} onChange={toggleShown} />
        <span>{needle ? text.allResults : text.all}</span>
        <span className="col-filter__count">{shown.length.toLocaleString('en-GB')}</span>
      </label>
      <ValueList items={shown} checked={isChecked} onToggle={toggle} format={format} empty={text.empty} />
      <label className="col-filter__blanks"><input type="checkbox" checked={blanks} onChange={(e) => setBlanks(e.target.checked)} />{text.blanks}</label>
      <div className="col-filter__buttons">
        <button type="button" className="ab-chip" onClick={onClose}>{text.cancel}</button>
        <button type="button" className="ab-chip col-filter__ok" onClick={apply}>{text.ok}</button>
      </div>
    </div>,
    document.body,
  );
}

/** Label (click: sort) and funnel button (dropdown) of one column; usable inside any header cell. */
export function FilterHead<T>({ table, column, children, format = (value) => value }: {
  table: ColumnTable<T>;
  column: string;
  children?: ReactNode;
  /** How a value is shown in the list (the filter compares the raw value). */
  format?: (value: string) => string;
}) {
  // The open dropdown's anchor (the funnel button); null while closed.
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const text = useContext(FilterLanguage);
  const def = table.columns.find((c) => c.key === column);
  const filtered = isActive(table.filters[column]);
  const sorted = table.sort?.key === column ? table.sort.dir : 0;
  return (
    <span className="col-filter__head">
      <button type="button" className="col-filter__label" onClick={() => { table.engage(); table.setSort({ key: column, dir: sorted === 1 ? -1 : 1 }); }}>
        {children ?? def?.label}{sorted === 1 ? ' ▲' : sorted === -1 ? ' ▼' : ''}
      </button>
      <button type="button" className="col-filter__button" data-active={filtered || undefined} aria-expanded={anchor !== null}
        aria-label={`${text.filter} ${def?.label ?? column}${filtered ? ` (${text.active})` : ''}`} onClick={(e) => { const target = e.currentTarget; table.engage(); setAnchor((v) => (v ? null : target)); }}>
        {filtered ? <Filter size={11} fill="currentColor" /> : <ChevronDown size={12} />}
      </button>
      {anchor && <Popover table={table} column={column} anchor={anchor} onClose={() => setAnchor(null)} format={format} />}
    </span>
  );
}

/**
 * A table header cell with an Excel-like filter button. The label still sorts on click (again: reverse order);
 * the funnel opens sorting, a value checklist with search and, for numbers, a from/to range.
 */
export default function FilterTh<T>({ table, column, children, className, title, format }: {
  table: ColumnTable<T>;
  column: string;
  children?: ReactNode;
  className?: string;
  title?: string;
  format?: (value: string) => string;
}) {
  const sorted = table.sort?.key === column ? table.sort.dir : 0;
  return (
    <th scope="col" className={className} title={title} aria-sort={sorted === 1 ? 'ascending' : sorted === -1 ? 'descending' : 'none'}>
      <FilterHead table={table} column={column} format={format}>{children}</FilterHead>
    </th>
  );
}

/** "n of m rows · Clear all filters", shown while column filters are active. */
export function FilterStatus<T>({ table, noun = 'rows' }: { table: ColumnTable<T>; noun?: string }) {
  const text = useContext(FilterLanguage);
  if (!table.active) return null;
  return (
    <span className="ab-sub inline-flex items-center gap-2" aria-live="polite">
      {text.status(table.rows.length.toLocaleString(), table.all.length.toLocaleString(), noun, table.active)}
      <button type="button" className="ab-chip" onClick={table.clear}>{text.clearAll}</button>
    </span>
  );
}
