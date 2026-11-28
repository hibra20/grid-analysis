import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import api from '../api/client';
import { analysisParams, useAnalysis } from '../hooks/useAnalysis';
import { useGridFilter } from '../hooks/useGridFilter';
import { FULL_SCOPE, gridLabel, isNarrowed, type GridInfo } from '../util/grids';
import { useScenarioSelection } from '../hooks/useScenarioSelection';
import TimeScope, { type WindowChoice } from './TimeScope';
import { setTimeRange, useTimeRange } from '../hooks/useTimeRange';
import { isWhole, WHOLE_PERIOD } from '../util/timeRange';
import { gridlens } from '../api/gridlens';

interface Option<T> { value: T; label: string; count?: number }

/** A dropdown with one checkbox per option: everything ticked = nothing excluded; unticking excludes. */
export function ExcludeList<T extends string | number>({ label, noun, options, excluded, onChange, loading }: {
  label: string;
  noun: string;
  options: Option<T>[];
  excluded: T[];
  onChange: (excluded: T[]) => void;
  loading: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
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
          <input type="search" className="ab-control" aria-label={`${label} suchen`} placeholder={`${label} suchen …`} value={query} onChange={e => setQuery(e.target.value)} />
          <button type="button" className="ab-chip" onClick={() => { onChange([]); setQuery(''); }}>Zurücksetzen</button>
          <label className="scope-list__item scope-list__all">
            <input type="checkbox" checked={excluded.length === 0}
              onChange={() => onChange(excluded.length === 0 ? options.map((o) => o.value) : [])} />
            <span>All {noun}</span>
          </label>
          <div className="scope-list__items">
            {options.filter(o => o.label.toLocaleLowerCase().includes(query.toLocaleLowerCase())).map((o) => (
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
export default function EvaluationScopeBar({ refreshKey, scenarioSelect = true, networkFilters = true }: {
  refreshKey: number;
  /** False where the page has its own scenario select bound to the same global choice (network map). */
  scenarioSelect?: boolean;
  /** False on the custom charts: grid and voltage level are chosen per chart there, not for the page. */
  networkFilters?: boolean;
}) {
  const { analysis } = useAnalysis();
  const { scope, setScope } = useGridFilter();
  const selection = useScenarioSelection();
  const [grids, setGrids] = useState<{ key: string; items: GridInfo[] } | null>(null);
  const [levels, setLevels] = useState<{ key: string; items: { kv: number; elements: number }[] } | null>(null);
  const [cases, setCases] = useState<{ key: string; items: { id: string; name: string; qds?: boolean; outages?: { name: string; equipment_name: string | null; start: number | null; end: number | null }[] }[] } | null>(null);
  const range = useTimeRange();
  const [n1Cases, setN1Cases] = useState<{ key: string; items: { id: string; name: string }[] } | null>(null);
  const key = `${analysis}|${refreshKey}`;
  useEffect(() => {
    const controller = new AbortController();
    const params = analysisParams(analysis);
    api.get<GridInfo[]>('/grids', { signal: controller.signal })
      .then((r) => setGrids({ key, items: Array.isArray(r.data) ? r.data : [] })).catch(() => undefined);
    api.get<{ kv: number; elements: number }[]>('/voltage-levels', { params, signal: controller.signal })
      .then((r) => setLevels({ key, items: Array.isArray(r.data) ? r.data : [] })).catch(() => undefined);
    api.get<{ scenarios: { id: string; name: string; qds?: boolean; outages?: { name: string; equipment_name: string | null; start: number | null; end: number | null }[] }[] }>('/across-scenarios/index', { params, signal: controller.signal })
      .then((r) => setCases({ key, items: r.data.scenarios ?? [] })).catch(() => undefined);
    // The index marks n-1-only scenarios (qds false); native n-1 cases without a scenario record come from the sweeps.
    gridlens.sweeps(analysis, controller.signal)
      .then((index) => setN1Cases({ key, items: index.scenarios.map((x) => ({ id: x.id, name: x.name })) })).catch(() => undefined);
    return () => controller.abort();
  }, [analysis, key]);
  const gridItems = grids?.key === key ? grids.items : null;
  const levelItems = levels?.key === key ? levels.items : null;
  const listed = cases?.key === key ? cases.items : null;
  // Cases with QDS values: the ones the time-series views, the case filter and the comparison work on.
  const caseItems = useMemo(() => listed?.filter((c) => c.qds !== false) ?? null, [listed]);
  const n1Only = useMemo(() => {
    if (!listed) return [];
    const own = listed.filter((c) => c.qds === false);
    const swept = n1Cases?.key === key ? n1Cases.items.filter((x) => !listed.some((c) => c.id === x.id)) : [];
    return [...own, ...swept];
  }, [listed, n1Cases, key]);
  const windows = useMemo<WindowChoice[]>(() => (caseItems ?? []).flatMap((c, i) => (c.outages ?? [])
    .filter((o) => o.start !== null && o.end !== null)
    .map((o) => ({ label: `S${String(i + 1).padStart(2, '0')} · ${o.equipment_name ?? o.name}`, start: o.start as number, end: o.end as number }))), [caseItems]);
  return (
    <>
      {scenarioSelect && <label className="global-filter"><span className="grid-form-label">Szenario · Übersicht &amp; Details</span><select className="grid-form-input" aria-label="Globales Szenario" value={selection.scenario ?? ''} onChange={e => selection.setScenario(e.target.value || null)}>
        <option value="">Alle · Details automatisch</option>{(caseItems ?? []).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        {n1Only.length > 0 && <optgroup label="Nur n-1-Ergebnisse">{n1Only.map(c => <option key={c.id} value={c.id}>{c.name} · nur n-1</option>)}</optgroup>}
      </select></label>}
      {networkFilters && <>
        <ExcludeList label="Grids" noun="grids" loading={!gridItems} excluded={scope.grids}
          options={(gridItems ?? []).map((g) => ({ value: g.name, label: gridLabel(g.name), count: g.elements }))}
          onChange={(next) => setScope({ ...scope, grids: next })} />
        <ExcludeList label="Voltage levels" noun="levels" loading={!levelItems} excluded={scope.kvs}
          options={(levelItems ?? []).map((l) => ({ value: l.kv, label: `${l.kv} kV`, count: l.elements }))}
          onChange={(next) => setScope({ ...scope, kvs: next })} />
      </>}
      <ExcludeList label="Cases" noun="cases" loading={!caseItems} excluded={scope.cases}
        options={(caseItems ?? []).map((c, i) => ({ value: c.id, label: `S${String(i + 1).padStart(2, '0')} · ${c.name}` }))}
        onChange={(next) => setScope({ ...scope, cases: next })} />
      <TimeScope windows={windows} />
      <details className="global-filter__advanced"><summary className="ab-chip">Referenz, Vergleich & Auflösung</summary><div className="global-filter__panel">
        <label className="global-filter"><span className="grid-form-label">Referenz für Szenariovergleich</span><select className="grid-form-input" value={selection.reference ?? ''} onChange={e => selection.setReference(e.target.value || null)} aria-label="Referenzszenario"><option value="">Native REF je Fall</option>{(caseItems ?? []).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <ExcludeList label="Vergleichsszenarien" noun="Vergleichsfälle" loading={!caseItems}
          options={(caseItems ?? []).map(c => ({ value: c.id, label: c.name }))}
          excluded={selection.comparisons !== null ? (caseItems ?? []).filter(c => !selection.comparisons?.includes(c.id)).map(c => c.id) : []}
          onChange={excluded => selection.setComparisons(excluded.length ? (caseItems ?? []).filter(c => !excluded.includes(c.id)).map(c => c.id) : null)} />
        <label className="global-filter"><span className="grid-form-label">Zielauflösung · Zeitverläufe</span><select className="grid-form-input" aria-label="Globale Zeitauflösung" value={selection.resolution} onChange={e => selection.setResolution(Number(e.target.value))}><option value={0}>Native / automatische Darstellung</option><option value={60}>1 Stunde</option><option value={240}>4 Stunden</option><option value={1440}>1 Tag</option></select></label>
        <p className="ab-sub">Die Auflösung steuert die Zeitverläufe. Der Zeitraum steht als eigener Filter in der Leiste und gilt für die gesamte Bewertung. Die technische Bewertung behält die gespeicherte native REF. Custom Charts verwenden eigene Einstellungen.</p>
      </div></details>
      {((networkFilters ? isNarrowed(scope) : scope.cases.length > 0) || !isWhole(range)) && (
        <div className="flex flex-col">
          <span aria-hidden className="mb-1 block h-4 text-xs">&nbsp;</span>
          <button type="button" className="ab-chip h-10" onClick={() => {
            setScope(networkFilters ? FULL_SCOPE : { ...scope, cases: [] }); setTimeRange(WHOLE_PERIOD);
          }}
            title="Evaluate every grid, voltage level and case over the whole period again">Evaluate everything</button>
        </div>
      )}
    </>
  );
}
