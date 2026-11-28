/**
 * Settings and chart views of the distribution card (GET /api/simulation/across-scenarios/distribution). The server
 * counts on every stored value; this module only names the query and arranges the answer for the charts.
 */

export type DistributionMetric = 'loading' | 'voltage';

export interface DistributionSettings {
  metric: DistributionMetric;
  /** full: every value; violation: how far a value lies beyond its limit; both. */
  range: 'both' | 'full' | 'violation';
  charts: 'both' | 'histogram' | 'cumulative';
  arrangement: 'side' | 'stacked';
  lo: number; hi: number; width: number;
  cumFrom: number; cumTo: number; cumStep: number;
  excessTo: number; excessWidth: number;
  vLo: number; vHi: number; vWidth: number;
  vExcessTo: number; vExcessWidth: number;
}

export const DEFAULT_DISTRIBUTION_SETTINGS: DistributionSettings = {
  metric: 'loading', range: 'both', charts: 'both', arrangement: 'side',
  lo: 0, hi: 150, width: 10, cumFrom: 50, cumTo: 150, cumStep: 5, excessTo: 50, excessWidth: 5,
  vLo: 0.85, vHi: 1.15, vWidth: 0.01, vExcessTo: 0.1, vExcessWidth: 0.01,
};

/** Most classes or thresholds the server accepts for one view. */
export const MAX_DISTRIBUTION_POINTS = 200;

interface ClassEntry { label: string; lower: number | null; upper: number | null }

export interface DistributionSeries {
  id: string;
  name: string;
  run_id: string;
  /** The REF run of a scenario; null for a REF series. */
  reference: string | null;
  elements: number;
  step_hours: number;
  expected_hours: number;
  valued_hours: number;
  missing_hours: number;
  classes: number[];
  cumulative?: number[];
  excess_classes?: number[];
  excess_cumulative?: number[];
  low_classes?: number[];
  low_cumulative?: number[];
  high_classes?: number[];
  high_cumulative?: number[];
}

export interface Distribution {
  metric: DistributionMetric;
  unit: string;
  limit: number | null;
  classes: ClassEntry[];
  excess_classes: ClassEntry[];
  cumulative: number[] | null;
  excess_cumulative: number[];
  series: DistributionSeries[];
}

const span = (from: number, to: number, step: number) =>
  Number.isFinite(from) && Number.isFinite(to) && Number.isFinite(step) && step > 0 && to > from &&
  Math.ceil((to - from) / step - 1e-9) <= MAX_DISTRIBUTION_POINTS;

/** True when every range of the settings can be sent: an end above its start, a positive width, few enough classes. */
export function validDistributionSettings(s: DistributionSettings): boolean {
  return s.lo >= 0 && span(s.lo, s.hi, s.width) && span(s.cumFrom, s.cumTo, s.cumStep) && span(0, s.excessTo, s.excessWidth)
    && span(s.vLo, s.vHi, s.vWidth) && span(0, s.vExcessTo, s.vExcessWidth);
}

/** The query parameters of the settings. */
export function distributionParams(s: DistributionSettings): Record<string, string | number> {
  return s.metric === 'loading'
    ? { metric: 'loading', lo: s.lo, hi: s.hi, width: s.width, cum_from: s.cumFrom, cum_to: s.cumTo, cum_step: s.cumStep,
        excess_to: s.excessTo, excess_width: s.excessWidth }
    : { metric: 'voltage', lo: s.vLo, hi: s.vHi, width: s.vWidth, excess_to: s.vExcessTo, excess_width: s.vExcessWidth };
}

/** What a click on a bar or curve point opens: the view and the class (lower, upper] of every label (upper null: a
 *  threshold, everything above lower). */
export interface DrillDown { view: 'full' | 'excess' | 'low' | 'high'; bounds: [number | null, number | null][] }

export interface DistributionView {
  id: string;
  drill: DrillDown;
  /** Histogram and cumulative curve of one pair stand side by side. */
  pair: string;
  kind: 'histogram' | 'cumulative';
  title: string;
  axis: string;
  labels: string[];
  series: { name: string; reference: boolean; values: number[] }[];
}

const fmt = (value: number) => value.toLocaleString('en-GB', { maximumFractionDigits: 3 });

/** The charts the settings ask for, in reading order; each histogram is followed by its cumulative curve. */
export function distributionViews(data: Distribution, s: DistributionSettings): DistributionView[] {
  const views: DistributionView[] = [];
  const pick = (key: keyof DistributionSeries) => data.series.map((entry) => ({
    name: entry.name, reference: entry.reference === null, values: (entry[key] as number[] | undefined) ?? [],
  }));
  const drillView = (pair: string): DrillDown['view'] => (pair === 'full' ? 'full' : pair === 'excess' ? 'excess' : pair === 'low' ? 'low' : 'high');
  const classBounds = (entries: ClassEntry[]) => entries.map((entry) => [entry.lower, entry.upper] as [number | null, number | null]);
  const thresholdBounds = (values: number[]) => values.map((value) => [value, null] as [number | null, number | null]);
  const add = (pair: string, histogram: [string, string, string[], keyof DistributionSeries] | null,
               cumulative: [string, string, string[], keyof DistributionSeries] | null) => {
    const classesOf = pair === 'full' ? data.classes : data.excess_classes;
    const thresholdsOf = pair === 'full' ? (data.cumulative ?? []) : data.excess_cumulative;
    if (histogram && s.charts !== 'cumulative') {
      views.push({ id: `${pair}-h`, pair, kind: 'histogram', title: histogram[0], axis: histogram[1], labels: histogram[2], series: pick(histogram[3]),
        drill: { view: drillView(pair), bounds: classBounds(classesOf) } });
    }
    if (cumulative && s.charts !== 'histogram') {
      views.push({ id: `${pair}-c`, pair, kind: 'cumulative', title: cumulative[0], axis: cumulative[1], labels: cumulative[2], series: pick(cumulative[3]),
        drill: { view: drillView(pair), bounds: thresholdBounds(thresholdsOf) } });
    }
  };
  const classLabels = data.classes.map((entry) => entry.label);
  const excessLabels = data.excess_classes.map((entry) => entry.label);
  const excessThresholds = data.excess_cumulative.map((value) => `> ${fmt(value)}`);
  if (data.metric === 'loading') {
    if (s.range !== 'violation') {
      add('full', ['Loading: element-hours per class', 'Loading (%)', classLabels, 'classes'],
          ['Element-hours above each loading', 'Loading above (%)', (data.cumulative ?? []).map((value) => `> ${fmt(value)}`), 'cumulative']);
    }
    if (s.range !== 'full') {
      add('excess', [`Overload beyond ${fmt(data.limit ?? 100)} %: element-hours per class`, 'Overload (pp)', excessLabels, 'excess_classes'],
          ['Element-hours with an overload beyond each amount', 'Overload more than (pp)', excessThresholds, 'excess_cumulative']);
    }
  } else {
    if (s.range !== 'violation') add('full', ['Voltage: element-hours per class', 'Voltage (p.u.)', classLabels, 'classes'], null);
    if (s.range !== 'full') {
      add('low', ['Below the band: element-hours per class', 'Distance below the band (p.u.)', excessLabels, 'low_classes'],
          ['Element-hours below the band by more than each amount', 'Below by more than (p.u.)', excessThresholds, 'low_cumulative']);
      add('high', ['Above the band: element-hours per class', 'Distance above the band (p.u.)', excessLabels, 'high_classes'],
          ['Element-hours above the band by more than each amount', 'Above by more than (p.u.)', excessThresholds, 'high_cumulative']);
    }
  }
  return views;
}
