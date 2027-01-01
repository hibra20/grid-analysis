/**
 * The four network states of one scenario and the four comparisons between them: n-0 (REF), n-0' (planning case),
 * n-1 (REF with contingencies) and (n-1)' (planning case with contingencies). Each state is assessed on its own (its
 * equipment beyond the limit); the horizontal comparisons show what the planned outages change, the vertical ones what
 * the contingencies add. n-1 counts only branches PowerFactory recorded above the recording limit. (n-1)' is compared
 * with n-1 at the same contingency and study time (backend sweeps.changes).
 */
import { LOADING_LIMITS } from '../config/loadingBands.ts';
import type { AcrossBus, AcrossBusCell, AcrossCell, AcrossLine } from './across/acrossScenarios.ts';
import { busBand, causeOf, equipmentKind, marginOf, voltageResult } from './outageAssessment.ts';

export interface N1Element {
  name: string; grid: string; nominal_kv?: number | null; post: number; limit: number; contingency: string; t: number;
  /** Loading before the contingency at that time step, hours above the limit after it, and how many contingencies put
   *  the branch above its limit. Absent from older servers. */
  pre?: number | null; hours_over?: number; contingencies?: number;
}
export interface N1Sweep { available: boolean; elements: Record<string, N1Element> }
export type ChangeStatus = 'new' | 'worsened' | 'not_comparable' | 'pre_existing' | 'improved' | 'resolved';
/** What (n-1)' changes against n-1 for one branch: its most important status and the pair of contingency and study time
 *  with the highest loading of that status. `before`/`after`: null where the value was inside the recording limits. */
export interface N1Change {
  name: string; grid: string; nominal_kv?: number | null; status: ChangeStatus; contingency: string; t: number;
  before: number | null; after: number | null; limit: number; counts: Record<ChangeStatus, number>;
}
/** `changes`: null without both sweeps. */
export type N1States = Record<'n-1' | "(n-1)'", N1Sweep> & { changes: Record<string, N1Change> | null };

export type StateId = 'ref' | 'planning' | 'n1' | 'prime';
export type ComparisonId = 'outage' | 'contingency' | 'refVertical' | 'planningVertical';

/**
 * Further figures of one equipment, shown as additional table columns. Loadings in % and voltages in the unit of the
 * entry; times in epoch seconds. `refMax`/`outMax` and the hours and intensities come from the n-0 and n-0' runs,
 * `pre`, `time` and the contingency figures from the sweep, the voltage figures from the busbar.
 */
export type FigureId =
  | 'limit' | 'excess' | 'time' | 'pre' | 'contingencyHours' | 'contingencyCount'
  | 'refMax' | 'outMax' | 'delta' | 'deltaTime' | 'hours100' | 'hours110' | 'hours120' | 'refIntensity' | 'intensity' | 'lodf'
  | 'refLow' | 'refHigh' | 'outLow' | 'outHigh' | 'rise' | 'riseTime' | 'drop' | 'dropTime' | 'hoursOutside';
export type Figures = Partial<Record<FigureId, number | string | null>>;

/** One equipment of a state or comparison, with the figures its table row shows. */
export interface Entry {
  id: string; name: string; note: string;
  kind?: 'Line' | 'Transformer' | 'Busbar' | 'Branch';
  grid?: string | null; kv?: number | null;
  /** Value before and after (loading in %, voltage in its unit); null where there is none. */
  before?: number | null; after?: number | null; unit?: string;
  /** The contingency that gave the value after (n-1 and (n-1)'). */
  contingency?: string | null;
  finding?: string;
  figures?: Figures;
}
export interface StateCell { id: StateId; available: boolean; entries: Entry[] }
/** `open`: beyond the limit on one side, without a result to compare with on the other. */
export interface ComparisonCell { id: ComparisonId; available: boolean; worse: Entry[]; better: Entry[]; open: Entry[] }

const pct = (value: number) => `${value.toFixed(1)} %`;
const above = (value: number | null, limit: number) => (value !== null && value > limit ? value - limit : null);
const seconds = (iso: string | null | undefined) => (iso ? Date.parse(iso) / 1000 : null);

/** The figures of a branch from the n-0 and n-0' runs. */
function runFigures(cell: AcrossCell | undefined): Figures {
  if (!cell || cell.outaged) return {};
  return {
    refMax: cell.window_base, outMax: cell.value, delta: cell.delta, deltaTime: seconds(cell.delta_time),
    hours100: cell.hours_over?.[0] ?? null, hours110: cell.hours_over?.[1] ?? null, hours120: cell.hours_over?.[2] ?? null,
    refIntensity: cell.ref_window_intensity ?? null, intensity: cell.window_intensity ?? null, lodf: cell.lodf,
  };
}

function busFigures(bus: AcrossBus, cell: AcrossBusCell): Figures {
  const [lower, upper] = busBand(bus) ?? [null, null];
  const unit = bus.unit ?? 'p.u.';
  const bound = (value: number | null) => (value === null ? '–' : value.toFixed(3));
  return {
    limit: `${bound(lower)} – ${bound(upper)} ${unit}`,
    refLow: cell.ref?.[0] ?? null, refHigh: cell.ref?.[1] ?? null, outLow: cell.out?.[0] ?? null, outHigh: cell.out?.[1] ?? null,
    rise: cell.delta_up ?? null, riseTime: seconds(cell.delta_up_time),
    drop: cell.delta_down ?? null, dropTime: seconds(cell.delta_down_time), hoursOutside: cell.hours_outside,
  };
}

/** The voltage of a range that lies furthest outside (or closest to) the band. */
function worstVoltage(range: AcrossBusCell['out'], band: [number | null, number | null]): number | null {
  if (!range) return null;
  const [lower, upper] = band;
  if (lower === null) return range[1];
  if (upper === null) return range[0];
  return lower - range[0] >= range[1] - upper ? range[0] : range[1];
}

export function stateMatrix(scenarioId: string, lines: readonly AcrossLine[], buses: readonly AcrossBus[], n1: N1States | null,
  switchedOff: readonly string[] = []):
  { states: Record<StateId, StateCell>; comparisons: Record<ComparisonId, ComparisonCell> } {
  const ref: Entry[] = [];
  const planning: Entry[] = [];
  const caused: Entry[] = [];
  const relieved: Entry[] = [];
  const unknown: Entry[] = [];
  for (const line of lines) {
    const cell = line.cells[scenarioId];
    if (!cell || cell.outaged) continue;
    const kind = equipmentKind(line.type) === 'transformer' ? 'Transformer' as const : equipmentKind(line.type) === 'line' ? 'Line' as const : 'Branch' as const;
    const row = { id: line.id, name: line.name, kind, grid: line.grid ?? null, kv: line.nominal_kv ?? null, unit: '%' };
    const details = (value: number | null): Figures => ({
      ...runFigures(cell), limit: pct(LOADING_LIMITS.overload), excess: above(value, LOADING_LIMITS.overload),
    });
    const figures = { ...row, before: cell.window_base, after: cell.value, figures: details(cell.value) };
    if (cell.window_base !== null && cell.window_base > LOADING_LIMITS.overload) {
      ref.push({ ...row, before: null, after: cell.window_base, note: pct(cell.window_base), finding: 'beyond the limit',
        figures: details(cell.window_base) });
    }
    const cause = causeOf(cell);
    if (cell.value !== null && cell.value > LOADING_LIMITS.overload) planning.push({ ...figures, note: pct(cell.value), finding: cause ?? 'beyond the limit' });
    if (cause === 'caused' || cause === 'aggravated') caused.push({ ...figures, note: cause, finding: cause });
    if (cause === 'unknown') unknown.push({ ...figures, note: 'no REF value', finding: 'not comparable' });
    if (cell.value !== null && cell.window_base !== null && cell.window_base > LOADING_LIMITS.overload && cell.value <= LOADING_LIMITS.overload) {
      relieved.push({ ...figures, note: `${pct(cell.window_base)} → ${pct(cell.value)}`, finding: 'relieved',
        figures: details(cell.window_base) });
    }
  }
  for (const bus of buses) {
    const cell = bus.cells[scenarioId];
    const band = busBand(bus);
    if (!cell || cell.outaged || !band) continue;
    const row = { id: bus.id, name: bus.name, kind: 'Busbar' as const, grid: bus.grid ?? null, kv: bus.nominal_kv ?? null, unit: bus.unit ?? 'p.u.' };
    const details = busFigures(bus, cell);
    const figures = { ...row, before: worstVoltage(cell.ref, band), after: worstVoltage(cell.out, band), figures: details };
    const refMargin = cell.ref ? marginOf(cell.ref, band) : null;
    if (refMargin !== null && refMargin < 0) ref.push({ ...row, before: null, after: worstVoltage(cell.ref, band), note: 'outside the band', finding: 'outside the band',
      figures: details });
    const result = voltageResult(bus, cell);
    if (result.state === 'violated') planning.push({ ...figures, note: 'outside the band', finding: result.cause ?? 'outside the band' });
    if (result.cause === 'caused' || result.cause === 'aggravated') caused.push({ ...figures, note: result.cause, finding: result.cause });
    if (result.state === 'deenergised') caused.push({ ...figures, note: 'without voltage', finding: `without voltage ${cell.deenergised_hours} h` });
    if (result.cause === 'unknown') unknown.push({ ...figures, note: 'no REF value', finding: 'not comparable' });
  }
  // Equipment the scenario switches off is no finding of it, in neither sweep (as in n-0').
  const off = new Set(switchedOff);
  const sweep = (kind: 'n-1' | "(n-1)'"): N1Sweep => {
    const found = n1?.[kind] ?? { available: false, elements: {} };
    return { available: found.available, elements: Object.fromEntries(Object.entries(found.elements).filter(([id]) => !off.has(id))) };
  };
  const n1Elements = sweep('n-1').elements;
  const primeElements = sweep("(n-1)'").elements;
  const branch = (id: string, e: N1Element) => {
    const line = byId.get(id);
    const kind = !line ? 'Branch' as const : equipmentKind(line.type) === 'transformer' ? 'Transformer' as const : 'Line' as const;
    const figures: Figures = {
      ...runFigures(line?.cells[scenarioId]), limit: pct(e.limit),
      excess: above(e.post, e.limit), time: e.t, pre: e.pre ?? null, contingencyHours: e.hours_over ?? null,
      contingencyCount: e.contingencies ?? null,
    };
    return { id, name: e.name, kind, grid: e.grid, kv: e.nominal_kv ?? line?.nominal_kv ?? null, unit: '%', contingency: e.contingency, figures };
  };
  const byId = new Map(lines.map((line) => [line.id, line]));
  const listed = (elements: Record<string, N1Element>): Entry[] => Object.entries(elements)
    .map(([id, e]) => ({ ...branch(id, e), before: null, after: e.post, note: `${pct(e.post)} · ${e.contingency}`, finding: 'beyond the limit' }))
    .sort((a, b) => elements[b.id].post - elements[a.id].post);
  const compared: Record<'worse' | 'better' | 'open', Entry[]> = { worse: [], better: [], open: [] };
  const shown = (value: number | null) => (value === null ? 'inside the recording limits' : pct(value));
  const LISTED: Record<ChangeStatus, [keyof typeof compared, string] | null> = {
    new: ['worse', 'new'], worsened: ['worse', 'worse'], improved: ['better', 'better'], resolved: ['better', 'resolved'],
    not_comparable: ['open', 'not comparable'], pre_existing: null,
  };
  for (const [id, change] of Object.entries(n1?.changes ?? {})) {
    const target = LISTED[change.status];
    if (!target || off.has(id)) continue;
    // The hours and the loading before belong to the pair of the state's own row; they apply only where it is the same one.
    const own = [primeElements[id], n1Elements[id]].find((e) => e?.contingency === change.contingency && e.t === change.t);
    const row = branch(id, { ...change, post: change.after ?? change.before ?? 0, pre: own?.pre, hours_over: own?.hours_over,
      contingencies: (primeElements[id] ?? n1Elements[id])?.contingencies });
    compared[target[0]].push({ ...row, before: change.before, after: change.after, finding: target[1],
      note: `${target[1]} · ${shown(change.before)} → ${change.status === 'not_comparable' ? '–' : shown(change.after)}` });
  }
  const only = (upper: Record<string, N1Element>, lower: Entry[]): Entry[] => {
    const known = new Set(lower.map((entry) => entry.id));
    return listed(upper).filter((entry) => !known.has(entry.id));
  };
  const n1Available = sweep('n-1').available;
  const primeAvailable = sweep("(n-1)'").available;
  return {
    states: {
      ref: { id: 'ref', available: true, entries: ref },
      planning: { id: 'planning', available: true, entries: planning },
      n1: { id: 'n1', available: n1Available, entries: listed(n1Elements) },
      prime: { id: 'prime', available: primeAvailable, entries: listed(primeElements) },
    },
    comparisons: {
      outage: { id: 'outage', available: true, worse: caused, better: relieved, open: unknown },
      contingency: { id: 'contingency', available: n1Available && primeAvailable && !!n1?.changes, ...compared },
      refVertical: { id: 'refVertical', available: n1Available, worse: only(n1Elements, ref), better: [], open: [] },
      planningVertical: { id: 'planningVertical', available: primeAvailable, worse: only(primeElements, planning), better: [], open: [] },
    },
  };
}
