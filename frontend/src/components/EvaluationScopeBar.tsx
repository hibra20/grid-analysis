import { useEffect, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import api from '../api/client';
import { analysisParams, useAnalysis } from '../hooks/useAnalysis';
import { useGridFilter } from '../hooks/useGridFilter';
import { FULL_SCOPE, gridLabel, isNarrowed, type GridInfo } from '../util/grids';

interface Option<T> { value: T; label: string; count?: number }

/** A dropdown with one checkbox per option: everything ticked = nothing excluded; unticking excludes. */
function ExcludeList<T extends string | number>({ label, noun, options, excluded, onChange, loading }: {
  label: string;
  noun: string;
  options: Option<T>[];
  excluded: T[];
  onChange: (excluded: T[]) => void;
  loading: boolean;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!box.current?.contains(event.target as Node)) setOpen(false); };
    const key = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false); };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', key); };
  }, [open]);
  const shown = options.filter((o) => !excluded.includes(o.value)).length;
  const summary = loading ? 'Loading …' : excluded.length === 0 ? `All ${noun} (${options.length})`
    : `${shown} of ${options.length} ${noun}`;
  const toggle = (value: T) => onChange(excluded.includes(value) ? excluded.filter((x) => x !== value) : [...excluded, value]);
  return (
    <div ref={box} className="scope-list">
      <span className="grid-form-label">{label}</span>
      <button type="button" className="scope-list__button" aria-expanded={open} data-narrowed={excluded.length > 0 || undefined}
        onClick={() => setOpen((v) => !v)} disabled={loading || options.length === 0}>
        <span>{summary}</span><ChevronDown size={14} />
      </button>
      {open && (
        <div className="scope-list__panel" role="dialog" aria-label={label}>
          <label className="scope-list__item scope-list__all">
            <input type="checkbox" checked={excluded.length === 0}
              onChange={() => onChange(excluded.length === 0 ? options.map((o) => o.value) : [])} />
            <span>All {noun}</span>
          </label>
          <div className="scope-list__items">
            {options.map((o) => (
              <label key={String(o.value)} className="scope-list__item">
                <input type="checkbox" checked={!excluded.includes(o.value)} onChange={() => toggle(o.value)} />
                <span className="scope-list__label">{o.label}</span>
                {o.count !== undefined && <span className="scope-list__count">{o.count.toLocaleString('en-GB')}</span>}
              </label>
            ))}
          </div>
          <p className="ab-sub">Unticked {noun} are left out of the whole evaluation.</p>
        </div>
      )}
    </div>
  );
}

/**
 * What the evaluation covers: grids, voltage levels and cases. Everything is evaluated unless unticked here;
 * excluded equipment and cases count nowhere (key figures, verdicts, violations, tables, charts of this page).
 */
export default function EvaluationScopeBar({ refreshKey }: { refreshKey: number }) {
  const { analysis } = useAnalysis();
  const { scope, setScope } = useGridFilter();
  const [grids, setGrids] = useState<{ key: string; items: GridInfo[] } | null>(null);
  const [levels, setLevels] = useState<{ key: string; items: { kv: number; elements: number }[] } | null>(null);
  const [cases, setCases] = useState<{ key: string; items: { id: string; name: string }[] } | null>(null);
  const key = `${analysis}|${refreshKey}`;
  useEffect(() => {
    const controller = new AbortController();
    const params = analysisParams(analysis);
    api.get<GridInfo[]>('/grids', { signal: controller.signal })
      .then((r) => setGrids({ key, items: Array.isArray(r.data) ? r.data : [] })).catch(() => undefined);
    api.get<{ kv: number; elements: number }[]>('/voltage-levels', { params, signal: controller.signal })
      .then((r) => setLevels({ key, items: Array.isArray(r.data) ? r.data : [] })).catch(() => undefined);
    api.get<{ scenarios: { id: string; name: string }[] }>('/across-scenarios/index', { params, signal: controller.signal })
      .then((r) => setCases({ key, items: r.data.scenarios ?? [] })).catch(() => undefined);
    return () => controller.abort();
  }, [analysis, key]);
  const gridItems = grids?.key === key ? grids.items : null;
  const levelItems = levels?.key === key ? levels.items : null;
  const caseItems = cases?.key === key ? cases.items : null;
  return (
    <>
      <ExcludeList label="Grids" noun="grids" loading={!gridItems} excluded={scope.grids}
        options={(gridItems ?? []).map((g) => ({ value: g.name, label: gridLabel(g.name), count: g.elements }))}
        onChange={(next) => setScope({ ...scope, grids: next })} />
      <ExcludeList label="Voltage levels" noun="levels" loading={!levelItems} excluded={scope.kvs}
        options={(levelItems ?? []).map((l) => ({ value: l.kv, label: `${l.kv} kV`, count: l.elements }))}
        onChange={(next) => setScope({ ...scope, kvs: next })} />
      <ExcludeList label="Cases" noun="cases" loading={!caseItems} excluded={scope.cases}
        options={(caseItems ?? []).map((c, i) => ({ value: c.id, label: `S${String(i + 1).padStart(2, '0')} · ${c.name}` }))}
        onChange={(next) => setScope({ ...scope, cases: next })} />
      {isNarrowed(scope) && (
        <div className="flex flex-col">
          <span aria-hidden className="mb-1 block h-4 text-xs">&nbsp;</span>
          <button type="button" className="ab-chip h-10" onClick={() => setScope(FULL_SCOPE)}
            title="Evaluate every grid, voltage level and case again">Evaluate everything</button>
        </div>
      )}
    </>
  );
}
