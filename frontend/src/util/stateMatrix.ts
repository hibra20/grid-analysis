/**
 * The four network states of one scenario and the four comparisons between them: n-0 (REF), n-0' (planning case),
 * n-1 (REF with contingencies) and (n-1)' (planning case with contingencies). Each state is assessed on its own (its
 * equipment beyond the limit); the horizontal comparisons show what the planned outages change, the vertical ones what
 * the contingencies add. n-1 counts only branches PowerFactory recorded above the recording limit.
 */
import { ASSESSMENT } from '../config/assessment.ts';
import { LOADING_LIMITS } from '../config/loadingBands.ts';
import type { AcrossBus, AcrossLine } from './acrossScenarios.ts';
import { busBand, causeOf, marginOf, voltageResult } from './outageAssessment.ts';

export interface N1Element { name: string; grid: string; post: number; limit: number; contingency: string; t: number }
export interface N1Sweep { available: boolean; elements: Record<string, N1Element> }
export type N1States = Record<'n-1' | "(n-1)'", N1Sweep>;

export type StateId = 'ref' | 'planning' | 'n1' | 'prime';
export type ComparisonId = 'outage' | 'contingency' | 'refVertical' | 'planningVertical';

export interface Entry { id: string; name: string; note: string }
export interface StateCell { id: StateId; available: boolean; entries: Entry[] }
export interface ComparisonCell { id: ComparisonId; available: boolean; worse: Entry[]; better: Entry[] }

const pct = (value: number) => `${value.toFixed(1)} %`;

export function stateMatrix(scenarioId: string, lines: readonly AcrossLine[], buses: readonly AcrossBus[], n1: N1States | null,
  switchedOff: readonly string[] = []):
  { states: Record<StateId, StateCell>; comparisons: Record<ComparisonId, ComparisonCell> } {
  const ref: Entry[] = [];
  const planning: Entry[] = [];
  const caused: Entry[] = [];
  const relieved: Entry[] = [];
  for (const line of lines) {
    const cell = line.cells[scenarioId];
    if (!cell || cell.outaged) continue;
    if (cell.window_base !== null && cell.window_base > LOADING_LIMITS.overload) ref.push({ id: line.id, name: line.name, note: pct(cell.window_base) });
    if (cell.value !== null && cell.value > LOADING_LIMITS.overload) planning.push({ id: line.id, name: line.name, note: pct(cell.value) });
    const cause = causeOf(cell);
    if (cause === 'caused' || cause === 'aggravated') caused.push({ id: line.id, name: line.name, note: cause });
    if (cell.value !== null && cell.window_base !== null && cell.window_base > LOADING_LIMITS.overload && cell.value <= LOADING_LIMITS.overload) {
      relieved.push({ id: line.id, name: line.name, note: `${pct(cell.window_base)} → ${pct(cell.value)}` });
    }
  }
  for (const bus of buses) {
    const cell = bus.cells[scenarioId];
    const band = busBand(bus);
    if (!cell || cell.outaged || !band) continue;
    const refMargin = cell.ref ? marginOf(cell.ref, band) : null;
    if (refMargin !== null && refMargin < 0) ref.push({ id: bus.id, name: bus.name, note: 'outside the band' });
    const result = voltageResult(bus, cell);
    if (result.state === 'violated') planning.push({ id: bus.id, name: bus.name, note: 'outside the band' });
    if (result.cause === 'caused' || result.cause === 'aggravated') caused.push({ id: bus.id, name: bus.name, note: result.cause });
  }
  // Equipment the scenario switches off is no finding of it, in neither sweep (as in n-0').
  const off = new Set(switchedOff);
  const sweep = (kind: 'n-1' | "(n-1)'"): N1Sweep => {
    const found = n1?.[kind] ?? { available: false, elements: {} };
    return { available: found.available, elements: Object.fromEntries(Object.entries(found.elements).filter(([id]) => !off.has(id))) };
  };
  const n1Elements = sweep('n-1').elements;
  const primeElements = sweep("(n-1)'").elements;
  const listed = (elements: Record<string, N1Element>): Entry[] => Object.entries(elements)
    .map(([id, e]) => ({ id, name: e.name, note: `${pct(e.post)} · ${e.contingency}` }))
    .sort((a, b) => elements[b.id].post - elements[a.id].post);
  const worse: Entry[] = [];
  const better: Entry[] = [];
  for (const [id, element] of Object.entries(primeElements)) {
    const before = n1Elements[id];
    if (!before) worse.push({ id, name: element.name, note: `new · ${pct(element.post)}` });
    else if (element.post > before.post + ASSESSMENT.aggravationPp) worse.push({ id, name: element.name, note: `${pct(before.post)} → ${pct(element.post)}` });
  }
  for (const [id, element] of Object.entries(n1Elements)) {
    const after = primeElements[id];
    if (!after) better.push({ id, name: element.name, note: `resolved · was ${pct(element.post)}` });
    else if (after.post < element.post - ASSESSMENT.aggravationPp) better.push({ id, name: element.name, note: `${pct(element.post)} → ${pct(after.post)}` });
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
      outage: { id: 'outage', available: true, worse: caused, better: relieved },
      contingency: { id: 'contingency', available: n1Available && primeAvailable, worse, better },
      refVertical: { id: 'refVertical', available: n1Available, worse: only(n1Elements, ref), better: [] },
      planningVertical: { id: 'planningVertical', available: primeAvailable, worse: only(primeElements, planning), better: [] },
    },
  };
}
