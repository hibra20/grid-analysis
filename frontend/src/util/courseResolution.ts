import type { ScenarioTimes, TimeColumns } from '../api/views.ts';
/** UTC buckets retain extremes and gaps; no interpolation and no invented zero measurements. */
export function courseResolution(data: ScenarioTimes, minutes: number): ScenarioTimes {
  if (!minutes || !data.times.length) return data;
  const groups: number[][] = [];
  const lookup = new Map<number, number>();
  data.times.forEach((t, i) => { const bucket = Math.floor(t / (minutes * 60)); let group = lookup.get(bucket); if (group === undefined) { group = groups.length; lookup.set(bucket, group); groups.push([]); } groups[group].push(i); });
  const reduce = (columns: TimeColumns): TimeColumns => Object.fromEntries(Object.entries(columns).map(([key, values]) => [key, groups.map(indices => {
    let result: number | null = null;
    for (const i of indices) { const value = values[i]; if (value !== null && value !== undefined) result = result === null ? value : key === 'voltage_min' ? Math.min(result, value) : Math.max(result, value); }
    return result;
  })])) as unknown as TimeColumns;
  return { ...data, times: groups.map(g => data.times[g[0]]), outage: reduce(data.outage), ref: reduce(data.ref), interval_steps: groups.reduce((most, g) => Math.max(most, g.length), 0) * data.interval_steps };
}
