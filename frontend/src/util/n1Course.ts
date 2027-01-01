import type { N1CoursePoint } from '../api/views';

export type CourseView = 'course' | 'hour' | 'weekday' | 'month';
export interface CourseBucket {
  label: string;
  /** Study times in this bucket, and those of them with at least one converged contingency. */
  times: number;
  judged: number;
  high: number | null;
  low: number | null;
  /** Judged study times at which at least one contingency brings an element beyond a limit. */
  beyond: number;
  /** beyond / judged; null when no study time of the bucket could be judged. */
  share: number | null;
}

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** A study time says something only if at least one of its contingencies has a load-flow solution. */
export const isJudged = (point: N1CoursePoint) => point.calculated > point.not_converged;

/** The study times condensed by hour of the day, weekday or month (UTC). Buckets without a study time are left out. */
export function courseBuckets(points: readonly N1CoursePoint[], view: Exclude<CourseView, 'course'>): CourseBucket[] {
  const labels = view === 'hour' ? Array.from({ length: 24 }, (_, hour) => `${String(hour).padStart(2, '0')}:00`) : view === 'weekday' ? WEEKDAYS : MONTHS;
  const buckets: CourseBucket[] = labels.map((label) => ({ label, times: 0, judged: 0, high: null, low: null, beyond: 0, share: null }));
  for (const point of points) {
    const date = new Date(point.t * 1000);
    const bucket = buckets[view === 'hour' ? date.getUTCHours() : view === 'weekday' ? (date.getUTCDay() + 6) % 7 : date.getUTCMonth()];
    bucket.times += 1;
    if (!isJudged(point)) continue;
    bucket.judged += 1;
    if (point.violations > 0) bucket.beyond += 1;
    if (point.high !== null && (bucket.high === null || point.high > bucket.high)) bucket.high = point.high;
    if (point.low !== null && (bucket.low === null || point.low < bucket.low)) bucket.low = point.low;
  }
  for (const bucket of buckets) if (bucket.judged) bucket.share = bucket.beyond / bucket.judged;
  return buckets.filter((bucket) => bucket.times > 0);
}

/** [ms, value] per study time, with an empty point where the study times are interrupted, so no line bridges a gap. */
export function courseLine(points: readonly N1CoursePoint[], read: (point: N1CoursePoint) => number | null, step: number | null): [number, number | null][] {
  const line: [number, number | null][] = [];
  points.forEach((point, i) => {
    if (i > 0 && step && point.t - points[i - 1].t > step * 1.5) line.push([(points[i - 1].t + step) * 1000, null]);
    line.push([point.t * 1000, read(point)]);
  });
  return line;
}

/** The study times beyond a limit, worst first: by loading, or by how many elements for the voltage (two limits). */
export function worstTimes(points: readonly N1CoursePoint[], metric: 'loading' | 'voltage'): N1CoursePoint[] {
  return points.filter((point) => point.violations > 0).sort((a, b) => metric === 'loading'
    ? (b.high ?? 0) - (a.high ?? 0) || a.t - b.t : b.elements - a.elements || b.violations - a.violations || a.t - b.t);
}
