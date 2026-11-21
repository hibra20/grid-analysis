import { TEXT_FILTER_HELP } from '../util/textFilter';

/** The search box of a table; the rows are filtered with util/textFilter (wildcards, several patterns, exclusions). */
export default function TableFilter({ value, onChange, label = 'Filter rows', placeholder = 'Filter …', shown, total, width = '11rem' }: {
  value: string;
  onChange: (value: string) => void;
  label?: string;
  placeholder?: string;
  /** With both counts: "shown / total" next to the box while a filter is set. */
  shown?: number;
  total?: number;
  width?: string;
}) {
  return (
    <span className="inline-flex items-center gap-1">
      <input type="search" className="ab-control" style={{ width }} placeholder={placeholder} aria-label={label}
        title={TEXT_FILTER_HELP} value={value} onChange={(e) => onChange(e.target.value)} />
      {value.trim() && shown !== undefined && total !== undefined && (
        <span className="ab-sub" aria-live="polite">{shown.toLocaleString('en-GB')} / {total.toLocaleString('en-GB')}</span>
      )}
    </span>
  );
}
