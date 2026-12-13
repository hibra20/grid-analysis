/**
 * The fill of the data quality light: the study period from left to right as a temperature map from green to red.
 * The states come from the backend (app/simulation/quality.py timeline); convergence is PowerFactory's flag only.
 */
export type StripState = 'ok' | 'unknown' | 'missing' | 'failed';

/** A planned outage that does not act as planned in the results (backend quality.outage_findings). */
export interface OutageFinding {
  /** Scenario id and name. */
  scenario: string;
  name: string;
  outage: string;
  /** no_effect: nothing changes inside its window; persists: its equipment stays off after it, for `hours`. */
  finding: 'no_effect' | 'persists';
  hours: number | null;
}

export interface QualityStrip {
  /** Absent from a server that was not restarted yet. */
  outage_findings?: OutageFinding[];
  /** Epoch seconds, end exclusive; null without time steps. */
  start: number | null;
  end: number | null;
  /** Slices of the period; each the worst state inside it, null for a slice without time steps. */
  cells: (StripState | null)[];
  /** Per slice the share of its time steps with problems (0..1, missing values count half), null without steps. */
  heat?: (number | null)[];
  /** Number of time steps per state over the whole period. */
  steps: Record<StripState, number>;
  /** Scenarios whose convergence PowerFactory has not confirmed (no flag recorded). */
  unconfirmed: string[];
}

/** Heat of a state where the answer carries none. */
const STATE_HEAT: Record<StripState, number> = { ok: 0, unknown: 0, missing: 0.5, failed: 1 };

/**
 * Colour of one slice: green without problems; any problem starts at yellow (a single hour of a long slice stays
 * visible) and runs over orange to red. Grey where nothing is known: no time steps or no convergence flag.
 */
export function heatColour(state: StripState | null, heat: number | null | undefined): string {
  if (state === null || state === 'unknown') return 'var(--heat-unknown)';
  const share = heat ?? STATE_HEAT[state];
  if (share <= 0) return 'var(--heat-ok)';
  // Two equal steps: yellow to orange for the first half of the share, orange to red for the second.
  const [from, to, part] = share < 0.5 ? ['mid', 'warn', share * 2] : ['warn', 'bad', (share - 0.5) * 2];
  const percent = Math.round(Number(part) * 100);
  if (percent <= 0) return `var(--heat-${from})`;
  if (percent >= 100) return `var(--heat-${to})`;
  return `color-mix(in oklch, var(--heat-${to}) ${percent}%, var(--heat-${from}))`;
}

/** Worst first. */
const LEGEND: readonly { state: StripState; label: string }[] = [
  { state: 'failed', label: 'nicht konvergiert' },
  { state: 'missing', label: 'Werte fehlen' },
  { state: 'unknown', label: 'ohne Konvergenz-Flag' },
  { state: 'ok', label: 'konvergiert' },
];

/** CSS fill: every slice has its pure colour at its middle and neighbours blend into each other; null without slices. */
export function heatGradient(cells: readonly (StripState | null)[], heat?: readonly (number | null)[]): string | null {
  if (!cells.length) return null;
  const colours = cells.map((state, i) => heatColour(state, heat?.[i]));
  const middles = colours.map((colour, i) => `${colour} ${+(((i + 0.5) / cells.length) * 100).toFixed(2)}%`);
  return `linear-gradient(in oklch to right, ${colours[0]} 0%, ${middles.join(', ')}, ${colours[colours.length - 1]} 100%)`;
}

export function stripLegend(steps: Record<StripState, number>): { state: StripState; label: string; steps: number }[] {
  return LEGEND.filter(({ state }) => steps[state] > 0).map(({ state, label }) => ({ state, label, steps: steps[state] }));
}
