/**
 * Outage (Outage) assessment: which violations the outage causes, and a
 * verdict per scenario. Pure functions on the read-only across-scenarios payload.
 */
import { LOADING_LIMITS } from '../config/loadingBands.ts';
import { ASSESSMENT, type Verdict } from '../config/assessment.ts';
import { formatVoltage, isPerUnit } from './voltage.ts';
import type { AcrossBus, AcrossBusCell, AcrossCell, AcrossLine, AcrossScenario, Exceedance } from './across/acrossScenarios.ts';

// -- Equipment kinds -----------------------------------------------------------

export type EquipmentKind = 'line' | 'transformer' | 'other';

export const equipmentKind = (type: string): EquipmentKind =>
  type === 'line' ? 'line' : type === 'transformer' ? 'transformer' : 'other';

export const EQUIPMENT_LABEL: Record<EquipmentKind, string> = {
  line: 'Line',
  transformer: 'Transformer',
  other: 'Equipment',
};
export const EQUIPMENT_PLURAL: Record<EquipmentKind, string> = {
  line: 'Lines',
  transformer: 'Transformers',
  other: 'Other',
};
/** Tooltip text for a name cell: 'Transformer: Transformer North T1'. */
export const equipmentTitle = (type: string, name: string): string => `${EQUIPMENT_LABEL[equipmentKind(type)]}: ${name}`;

/** One-letter marker next to a name; lines (the common case) get none. */
export const EQUIPMENT_MARK: Record<EquipmentKind, string> = { line: '', transformer: 'T', other: '·' };

/** In how many scenarios a branch is overloaded by the outage (caused or aggravated) and in how many it already was. */
export function causeCounts(line: AcrossLine, scenarioIds: readonly string[]): { caused: number; preexisting: number } {
  let caused = 0;
  let preexisting = 0;
  for (const id of scenarioIds) {
    const cause = causeOf(line.cells[id]);
    if (cause === 'caused' || cause === 'aggravated') caused += 1;
    else if (cause === 'preexisting') preexisting += 1;
  }
  return { caused, preexisting };
}

/** Branch equipment of the chosen kind; 'all' keeps everything. */
export function filterByEquipment<T extends { type: string }>(items: readonly T[], kind: 'all' | EquipmentKind): T[] {
  return kind === 'all' ? [...items] : items.filter((item) => equipmentKind(item.type) === kind);
}

// -- Cause of a violation --------------------------------------------------------

/** 'unknown': the violation is real, but without a REF value nothing says whether the outage caused it. */
export type Cause = 'caused' | 'aggravated' | 'preexisting' | 'unknown';

export const CAUSE_LABEL: Record<Cause, string> = {
  caused: 'caused by the outage',
  aggravated: 'aggravated by the outage',
  preexisting: 'already in REF, not aggravated',
  unknown: 'cause unknown (no REF value)',
};

/** The most severe cause decides, as in the calculation package. */
const CAUSE_ORDER: readonly Cause[] = ['caused', 'aggravated', 'unknown', 'preexisting'];

/**
 * The cause of a violation from its comparison with REF at the same time steps: caused where REF keeps the limit at that
 * time, aggravated where REF violates it by less (more than the tolerance) or violates it only at another time of the
 * period, unknown where REF has no value. A missing REF value never counts as proof that the outage caused it.
 */
function causeOfExceedance(found: Exceedance, tolerance: number): Cause {
  if (found.new !== null) return found.ref_beyond ? 'aggravated' : 'caused';
  if (found.worse !== null && found.worse > tolerance) return 'aggravated';
  return found.unreferenced > 0 ? 'unknown' : 'preexisting';
}

/** Overload (above 100 %) of a branch: new because of the outage, worse because of it, already there in REF, or unknown. */
export function causeOf(cell: AcrossCell | undefined): Cause | null {
  if (!cell || cell.outaged || cell.value === null || cell.value <= LOADING_LIMITS.overload) return null;
  return cell.exceedance ? causeOfExceedance(cell.exceedance, ASSESSMENT.aggravationPp) : 'unknown';
}

// -- Convergence -------------------------------------------------------------------

/**
 * 'unassessable': convergence is not proven: no quality record, or PowerFactory delivered no convergence flag
 * (b:noconv).
 */
export type Convergence = 'converged' | 'not-converged' | 'unassessable';

const FAILED_STATUSES = ['failed', 'not_converged', 'incomplete', 'partial'];

/**
 * Whether the REF and OUTAGE runs of a scenario are proven to have converged at every time step without missing
 * values, by PowerFactory's own convergence flag (user decision 2026-11-22). Only 'converged' allows a positive
 * verdict; a figure derived from loading values alone is a plausibility check, not proof.
 */
export function convergenceOf(scenario: AcrossScenario): Convergence {
  if (FAILED_STATUSES.includes(scenario.status ?? '')) return 'not-converged';
  const runs = [scenario.quality?.REF, scenario.quality?.OUTAGE];
  // Time steps the study expects but the run has no row for make the result incomplete as well: no positive verdict.
  if (runs.some((q) => q && ((q.not_converged ?? 0) > 0 || q.steps_with_missing > 0 || (q.missing_steps ?? 0) > 0))) return 'not-converged';
  if (runs.some((q) => !q || q.not_converged === null || q.not_converged === undefined)) return 'unassessable';
  if (runs.some((q) => q?.convergence_source !== 'solver')) return 'unassessable';
  return 'converged';
}

// -- Voltage ---------------------------------------------------------------------

/** 'deenergised': without voltage at times at which REF has one, and no violation the outage causes. */
export type VoltageState = 'ok' | 'near' | 'violated' | 'deenergised' | 'unknown';

export interface VoltageResult {
  state: VoltageState;
  cause: Cause | null;
  /** Smallest distance to a limit in p.u.; negative when the band is left. */
  margin: number | null;
}

/** Band a busbar is judged against: the configured p.u. band, or the limits stored with kV results. */
export function busBand(bus: AcrossBus): [number | null, number | null] | null {
  if (isPerUnit(bus.unit)) return [ASSESSMENT.voltageBandPu.lower, ASSESSMENT.voltageBandPu.upper];
  return bus.limits;
}

export const marginOf = (range: [number, number], limits: [number | null, number | null]): number | null => {
  const [lower, upper] = limits;
  const distances: number[] = [];
  if (lower !== null) distances.push(range[0] - lower);
  if (upper !== null) distances.push(upper - range[1]);
  return distances.length > 0 ? Math.min(...distances) : null;
};

export function voltageResult(bus: AcrossBus, cell: AcrossBusCell | undefined): VoltageResult {
  const band = busBand(bus);
  if (!cell || cell.outaged) return { state: 'unknown', cause: null, margin: null };
  const dark = (cell.deenergised_hours ?? 0) > 0;
  const margin = cell.out && band ? marginOf(cell.out, band) : null;
  if (margin === null) return { state: dark ? 'deenergised' : 'unknown', cause: null, margin: null };
  if (margin >= 0) return dark ? { state: 'deenergised', cause: null, margin } : { state: margin < ASSESSMENT.voltageMarginPu ? 'near' : 'ok', cause: null, margin };
  // Each end of the band is compared on its own: an overvoltage is new beside an undervoltage in REF.
  const causes = [cell.exceedance?.below, cell.exceedance?.above].flatMap((side) =>
    side ? [causeOfExceedance(side, isPerUnit(bus.unit) ? ASSESSMENT.voltageAggravationPu : ASSESSMENT.voltageAggravationPu * (bus.nominal_kv ?? 0))] : []);
  const cause = CAUSE_ORDER.find((known) => causes.includes(known)) ?? 'unknown';
  if (dark && cause !== 'caused' && cause !== 'aggravated') return { state: 'deenergised', cause: null, margin };
  return { state: 'violated', cause, margin };
}

// -- Verdict ---------------------------------------------------------------------

export interface Assessment {
  verdict: Verdict;
  /** Short statements that justify the verdict, most important first. */
  reasons: string[];
  caused: number;
  aggravated: number;
  preexisting: number;
  /** Overloads and voltage violations whose cause is unknown because REF has no value. */
  unknownCause: number;
  convergence: Convergence;
  /** In-service branches pushed from below 80 % into the warning range (≤ 100 %). */
  pushedIntoWarning: number;
  /** In-service branches left with less thermal reserve than ASSESSMENT.thermalReservePp because of the outage. */
  lowReserve: number;
  /** In-service branches at or above the warning range (not overloaded) without a REF value: the load is known, whether
   *  the outage raised it is not. Kept apart from pushedIntoWarning and lowReserve, which are proven outage effects. */
  highLoadUnknownCause: number;
  voltageViolations: number;
  voltageNear: number;
  /** Busbars without voltage at times at which REF has one: a finding of its own, no voltage violation. */
  deenergised: number;
  /** Most loaded branch in service and the reserve to 100 % (pp, negative when overloaded). */
  worst: { name: string; value: number; reserve: number } | null;
}

// Built once: toLocaleString with options builds a new formatter on every call.
const ONE_DECIMAL = new Intl.NumberFormat('en-GB', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const UP_TO_ONE_DECIMAL = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 1 });
const pct = (v: number) => `${ONE_DECIMAL.format(v)} %`;
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export function assessScenario(
  scenario: AcrossScenario,
  lines: readonly AcrossLine[],
  buses: readonly AcrossBus[] = [],
): Assessment {
  let caused = 0;
  let aggravated = 0;
  let preexisting = 0;
  let unknownCause = 0;
  let pushed = 0;
  let lowReserve = 0;
  let highLoadUnknown = 0;
  let lowReserveWorst: { name: string; value: number } | null = null;
  let evaluated = 0;
  let worst: Assessment['worst'] = null;
  let worstCaused: { name: string; value: number } | null = null;
  for (const line of lines) {
    const cell = line.cells[scenario.id];
    if (!cell || cell.outaged || cell.value === null) continue;
    evaluated += 1;
    if (worst === null || cell.value > worst.value) {
      worst = { name: line.name, value: cell.value, reserve: LOADING_LIMITS.overload - cell.value };
    }
    const cause = causeOf(cell);
    if (cause === 'caused') caused += 1;
    else if (cause === 'aggravated') aggravated += 1;
    else if (cause === 'preexisting') preexisting += 1;
    else if (cause === 'unknown') unknownCause += 1;
    else {
      const limit = LOADING_LIMITS.overload - ASSESSMENT.thermalReservePp;
      if (cell.value >= LOADING_LIMITS.warning && cell.window_base === null) {
        // High load is a fact; without REF nothing shows that the outage caused or raised it.
        highLoadUnknown += 1;
      } else if (cell.value >= limit && cell.window_base !== null && cell.window_base < limit) {
        lowReserve += 1;
        if (lowReserveWorst === null || cell.value > lowReserveWorst.value) lowReserveWorst = { name: line.name, value: cell.value };
      } else if (cell.value >= LOADING_LIMITS.warning && cell.window_base !== null && cell.window_base < LOADING_LIMITS.warning) {
        pushed += 1;
      }
    }
    if ((cause === 'caused' || cause === 'aggravated') && (worstCaused === null || cell.value > worstCaused.value)) {
      worstCaused = { name: line.name, value: cell.value };
    }
  }
  let voltageCaused = 0;
  let voltagePre = 0;
  let voltageUnknown = 0;
  let voltageNear = 0;
  let deenergised = 0;
  let longestDark: { name: string; hours: number } | null = null;
  let voltageEvaluated = 0;
  let voltageWorst: { name: string; range: [number, number]; unit: string } | null = null;
  for (const bus of buses) {
    const cell = bus.cells[scenario.id];
    const result = voltageResult(bus, cell);
    if (result.state === 'unknown') continue;
    voltageEvaluated += 1;
    if (result.state === 'near') voltageNear += 1;
    if (result.state === 'deenergised') {
      deenergised += 1;
      const hours = cell?.deenergised_hours ?? 0;
      if (longestDark === null || hours > longestDark.hours) longestDark = { name: bus.name, hours };
    }
    if (result.state === 'violated') {
      if (result.cause === 'preexisting') voltagePre += 1;
      else if (result.cause === 'unknown') voltageUnknown += 1;
      else {
        voltageCaused += 1;
        if (voltageWorst === null && cell?.out) voltageWorst = { name: bus.name, range: cell.out, unit: bus.unit ?? 'p.u.' };
      }
    }
  }

  const convergence = convergenceOf(scenario);
  if (evaluated === 0 && voltageEvaluated === 0) {
    return { verdict: 'unknown', reasons: [], caused, aggravated, preexisting, unknownCause: 0, convergence, pushedIntoWarning: pushed, lowReserve, highLoadUnknownCause: 0, voltageViolations: 0, voltageNear: 0, deenergised: 0, worst };
  }

  const reasons: string[] = [];
  if (caused > 0) reasons.push(`${plural(caused, 'equipment item', 'equipment items')} above 100 % because of the outage${worstCaused ? ` (max. ${worstCaused.name} ${pct(worstCaused.value)})` : ''}`);
  if (aggravated > 0) reasons.push(`${plural(aggravated, 'existing overload', 'existing overloads')} aggravated`);
  if (unknownCause > 0) reasons.push(`${plural(unknownCause, 'equipment item', 'equipment items')} above 100 % with the outage; cause unknown (no REF value)`);
  if (voltageUnknown > 0) reasons.push(`Voltage band left: ${plural(voltageUnknown, 'busbar', 'busbars')}; cause unknown (no REF value)`);
  if (voltageCaused > 0) reasons.push(`Voltage band left: ${plural(voltageCaused, 'busbar', 'busbars')}${voltageWorst ? ` (${voltageWorst.name} ${formatVoltage(voltageWorst.range[0], voltageWorst.unit)}–${formatVoltage(voltageWorst.range[1], voltageWorst.unit)} ${voltageWorst.unit})` : ''}`);
  if (deenergised > 0) reasons.push(`${plural(deenergised, 'busbar', 'busbars')} without voltage because of the outage${longestDark ? ` (max. ${longestDark.name} ${UP_TO_ONE_DECIMAL.format(longestDark.hours)} h)` : ''}`);
  if (preexisting > 0) reasons.push(`Load above 100 % already in REF, not aggravated: ${preexisting}`);
  if (voltagePre > 0) reasons.push(`Voltage violation already in REF: ${voltagePre}`);
  if (lowReserve > 0) reasons.push(`${plural(lowReserve, 'equipment item', 'equipment items')} with reserve < ${ASSESSMENT.thermalReservePp} pp${lowReserveWorst ? ` (max. ${lowReserveWorst.name} ${pct(lowReserveWorst.value)})` : ''}`);
  if (highLoadUnknown > 0) reasons.push(`${plural(highLoadUnknown, 'equipment item', 'equipment items')} at ≥ ${LOADING_LIMITS.warning} % with the outage; effect of the outage unknown (no REF value)`);
  if (pushed > 0) reasons.push(`${plural(pushed, 'equipment item', 'equipment items')} pushed into the warning range (≥ 80 %)`);
  if (voltageNear > 0) reasons.push(`Voltage near the limit: ${plural(voltageNear, 'busbar', 'busbars')}`);

  let verdict: Verdict;
  if (caused + aggravated + voltageCaused > 0) verdict = 'not-permissible';
  else if (deenergised + preexisting + pushed + lowReserve + voltagePre + voltageNear > 0) verdict = 'conditional';
  else verdict = 'permissible';
  // A violation of unknown cause is real but cannot be attributed: the outage cannot be cleared, nor judged as causing it.
  if (verdict !== 'not-permissible' && unknownCause + voltageUnknown > 0) verdict = 'unknown';
  // Known high load of unknown origin: neither cleared (permissible) nor attributed to the outage (conditional).
  if (verdict === 'permissible' && highLoadUnknown > 0) verdict = 'unknown';
  if (convergence === 'not-converged') {
    reasons.push('Incomplete or non-converged results: recorded violations remain valid; technical clearance cannot be confirmed. See data quality.');
  } else if (convergence === 'unassessable') {
    const recorded = [scenario.quality?.REF, scenario.quality?.OUTAGE].every((q) => q && q.not_converged !== null && q.not_converged !== undefined);
    reasons.push(recorded
      ? 'Convergence not confirmed by PowerFactory (no b:noconv flag recorded for REF or OUTAGE; derived from loading values only): recorded violations remain valid; technical clearance cannot be confirmed.'
      : 'Convergence not proven (no quality record for REF or OUTAGE): recorded violations remain valid; technical clearance cannot be confirmed.');
  }
  if (convergence !== 'converged' && verdict === 'permissible') verdict = 'unknown';
  if (verdict === 'permissible' && worst) {
    reasons.push(`Highest loading ${pct(worst.value)} (${worst.name}), reserve ${UP_TO_ONE_DECIMAL.format(worst.reserve)} pp`);
  }
  return {
    verdict, reasons, caused, aggravated, preexisting, unknownCause: unknownCause + voltageUnknown, convergence,
    pushedIntoWarning: pushed, lowReserve, highLoadUnknownCause: highLoadUnknown, voltageViolations: voltageCaused + voltagePre + voltageUnknown, voltageNear, deenergised, worst,
  };
}

const VERDICT_RANK: Record<Verdict, number> = { 'not-permissible': 0, conditional: 1, permissible: 2, unknown: 3 };
export const compareVerdict = (a: Assessment, b: Assessment): number => VERDICT_RANK[a.verdict] - VERDICT_RANK[b.verdict];

export function verdictCounts(assessments: Iterable<Assessment>): Record<Verdict, number> {
  const counts: Record<Verdict, number> = { permissible: 0, conditional: 0, 'not-permissible': 0, unknown: 0 };
  for (const a of assessments) counts[a.verdict] += 1;
  return counts;
}
