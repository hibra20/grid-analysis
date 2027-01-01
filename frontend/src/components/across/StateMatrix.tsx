import { memo, useEffect, useMemo, useState } from 'react';
import api from '../../api/client';
import { useGridFilter } from '../../hooks/useGridFilter';
import { useTimeRange } from '../../hooks/useTimeRange';
import type { AcrossBus, AcrossLine } from '../../util/across/acrossScenarios';
import { ASSESSMENT } from '../../config/assessment';
import { scopeParams } from '../../util/grids';
import { stateMatrix, type ComparisonId, type Entry, type N1States, type StateId } from '../../util/stateMatrix';
import { SectionCard } from './shared';
import StateEquipmentTable from './StateEquipmentTable';

const STATE: Record<StateId, [string, string]> = {
  ref: ['n-0', 'Reference network'],
  planning: ["n-0'", 'Planning network (with the outage)'],
  n1: ['n-1', 'Reference network with contingencies'],
  prime: ["(n-1)'", 'Planning network with contingencies'],
};
/** Title, what counts as worse, what counts as better ('' when the comparison has no better side). */
const COMPARISON: Record<ComparisonId, [string, string, string]> = {
  outage: ['Planned outage', 'caused, aggravated or without voltage', 'relieved'],
  contingency: ['Planned outage (n-1)', 'new or worse', 'better or resolved'],
  refVertical: ['Contingencies', 'critical only with a contingency', ''],
  planningVertical: ['Contingencies', 'critical only with a contingency', ''],
};

/** Column titles of the two compared values; the vertical comparisons list only the state with contingencies. */
const COMPARED: Record<ComparisonId, [string, string] | undefined> = {
  outage: ["n-0", "n-0'"], contingency: ['n-1', "(n-1)'"], refVertical: undefined, planningVertical: undefined,
};

/** The state whose values the vertical comparisons list. */
const VALUE: Partial<Record<ComparisonId, string>> = { refVertical: 'n-1', planningVertical: "(n-1)'" };

type Open = { kind: 'state'; id: StateId } | { kind: 'comparison'; id: ComparisonId } | null;

/**
 * The four network states of the chosen scenario as a 2 x 2 matrix: each state with the number of its equipment
 * beyond the limit, joined by arrows that compare the same element (horizontal: the planned outage, vertical: the
 * contingencies). A click on a state or an arrow lists the equipment. Scope and time range of the evaluation apply.
 */
export default memo(function StateMatrix({ scenarioId, label, lines, buses, switchedOff }: {
  scenarioId: string; label: string; lines: AcrossLine[]; buses: AcrossBus[]; switchedOff: string[];
}) {
  const { scope } = useGridFilter();
  const range = useTimeRange();
  const params = useMemo(() => ({
    ...scopeParams(scope), ...(range.from === null ? {} : { start: range.from }), ...(range.to === null ? {} : { end: range.to }),
    tolerance: ASSESSMENT.aggravationPp,
  }), [scope, range]);
  const key = JSON.stringify([scenarioId, params]);
  const [loaded, setLoaded] = useState<{ key: string; states: N1States | null } | null>(null);
  const [open, setOpen] = useState<Open>(null);
  useEffect(() => {
    const controller = new AbortController();
    api.get<N1States>(`/scenarios/${encodeURIComponent(scenarioId)}/n1-states`, { params, signal: controller.signal })
      .then(({ data }) => setLoaded({ key, states: data }))
      .catch((error: { name?: string }) => { if (error.name !== 'CanceledError') setLoaded({ key, states: null }); });
    return () => controller.abort();
  }, [key, params, scenarioId]);
  const pending = loaded?.key !== key;
  const n1 = pending ? null : loaded.states;
  const matrix = useMemo(() => stateMatrix(scenarioId, lines, buses, n1, switchedOff), [scenarioId, lines, buses, n1, switchedOff]);
  const isOpen = (kind: 'state' | 'comparison', id: string) => open?.kind === kind && open.id === id;

  const state = (id: StateId) => {
    const cell = matrix.states[id];
    const [tag, name] = STATE[id];
    const waiting = pending && (id === 'n1' || id === 'prime');
    const count = cell.entries.length;
    const tone = waiting || !cell.available ? 'na' : count ? 'bad' : 'ok';
    return (
      <button type="button" className={`ab-sm__state ab-sm__state--${tone}`} aria-pressed={isOpen('state', id)}
        disabled={waiting || !cell.available} onClick={() => setOpen(isOpen('state', id) ? null : { kind: 'state', id })}>
        <span className="ab-sm__tag">{tag}</span>
        <span className="ab-sm__name">{name}</span>
        <span className="ab-sm__value">
          {waiting ? <span className="ab-sm__status">loading …</span>
            : !cell.available ? <span className="ab-sm__status">not calculated</span>
              : <><span className="ab-sm__count">{count}</span><span className="ab-sm__status">{count ? 'beyond the limit' : 'within limits'}</span></>}
        </span>
      </button>
    );
  };
  const arrow = (id: ComparisonId, direction: 'h' | 'v') => {
    const cell = matrix.comparisons[id];
    const [title, , betterText] = COMPARISON[id];
    const waiting = pending && id !== 'outage';
    return (
      <button type="button" className={`ab-sm__arrow ab-sm__arrow--${direction}`} aria-pressed={isOpen('comparison', id)}
        disabled={waiting || !cell.available} title={`${title}: click for the equipment`}
        onClick={() => setOpen(isOpen('comparison', id) ? null : { kind: 'comparison', id })}>
        <span className="ab-sm__label">
          <strong>{title}</strong>
          {waiting ? <span>…</span> : !cell.available ? <span>not comparable</span> : (
            <span><span className="ab-sm__worse">▲ {cell.worse.length}</span>{betterText && <> · <span className="ab-sm__better">▼ {cell.better.length}</span></>}</span>
          )}
        </span>
      </button>
    );
  };
  const list = (entries: Entry[], heading: string, compare?: [string, string], valueLabel?: string) => (
    <div className="min-w-0">
      <h4 className="ab-sub">{heading} · {entries.length}</h4>
      {entries.length === 0 ? <p className="ab-sub">none</p>
        : <StateEquipmentTable key={`${open?.kind}|${open?.id}|${heading}`} entries={entries} compare={compare} valueLabel={valueLabel}
          name={`${label} ${heading}`} />}
    </div>
  );
  let detail = null;
  if (open?.kind === 'state') {
    const [tag, name] = STATE[open.id];
    detail = { title: `${tag} · ${name}`, body: list(matrix.states[open.id].entries, 'Beyond the limit', undefined, tag) };
  } else if (open?.kind === 'comparison') {
    const cell = matrix.comparisons[open.id];
    const [title, worseText, betterText] = COMPARISON[open.id];
    // What the two values of a row are: before and after the planned outage, or without and with it under contingencies.
    const compare = COMPARED[open.id];
    detail = { title, body: <div className="grid gap-3">{list(cell.worse, `▲ ${worseText}`, compare, VALUE[open.id])}{betterText && list(cell.better, `▼ ${betterText}`, compare)}{cell.open.length > 0 && list(cell.open, 'Not comparable: no result on one side', compare)}</div> };
  }
  return (
    <SectionCard
      id="across-state-matrix"
      title={`Network state matrix · ${label}`}
      hint="Each state is assessed on its own against the limits (the number counts its equipment beyond the limit). Each arrow compares the same element: horizontally what the planned outage changes, vertically what the contingencies add; ▲ worse, ▼ better. n-0 and n-0' are compared at every time step, n-1 and (n-1)' at every pair of contingency and study time; the most severe result of an element counts, and its row shows the pair with the highest loading of that kind. n-1 counts the branches PowerFactory recorded above the recording limit, with the worst contingency per branch; equipment the scenario switches off is no finding. Click a state or an arrow for the equipment. Grid, voltage-level and time filters apply."
    >
      <div className="ab-sm" role="group" aria-label="Network state matrix">
        {state('ref')}{arrow('outage', 'h')}{state('planning')}
        {arrow('refVertical', 'v')}<div />{arrow('planningVertical', 'v')}
        {state('n1')}{arrow('contingency', 'h')}{state('prime')}
      </div>
      {detail && (
        <section className="ab-sm__detail" aria-live="polite">
          <header><strong>{detail.title}</strong><button type="button" className="ab-chip" onClick={() => setOpen(null)}>Close</button></header>
          {detail.body}
        </section>
      )}
    </SectionCard>
  );
});
