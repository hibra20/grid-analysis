import { nearest } from './detour';
import { along, distance, toSegment } from './model';
import type { Point } from './types';

/** One circuit between two busbars. A tie line of two halves that meet at a border node is one, too. */
export interface Way { a: string; b: string; via: string | null; name: string; parts: { gid: string; turned: boolean }[] }
export interface Part { gid: string; source: string; target: string; name: string; line: boolean }
export interface Slot { left: number; right: number; y: number } // where lines may end at a busbar
/** Circuits that take the same way, and the course in the middle of them. */
export interface Strand { ways: Way[]; courses: (Point[] | null)[]; base: Point[]; known: boolean }

const lengthOf = (points: Point[]) => points.slice(1).reduce((sum, p, i) => sum + distance(points[i], p), 0);
const clamp = (v: number, low: number, high: number) => Math.max(low, Math.min(high, v));
export const FLAT = 0.35; // below this slope a line meets a busbar at its end, not from above or below

export function waysOf(links: Part[], border: (id: string) => boolean): Way[] {
  const meeting = new Map<string, Part[]>(), ways: Way[] = [], done = new Set<Part>();
  for (const l of links) for (const k of [l.source, l.target]) if (border(k)) { const there = meeting.get(k); if (there) there.push(l); else meeting.set(k, [l]); }
  const add = (from: string, to: string, via: string | null, parts: Part[]) => {
    const [a, b] = from < to ? [from, to] : [to, from], order = from < to ? parts : [...parts].reverse();
    ways.push({ a, b, via, name: parts[0].name, parts: order.map((l, i) => ({ gid: l.gid, turned: i ? l.target !== b : l.source !== a })) });
  };
  for (const l of links) {
    if (done.has(l) || !l.line) continue;
    const via = [l.source, l.target].find((k) => meeting.get(k)?.length === 2 && meeting.get(k)!.every((x) => x.line)), other = via && meeting.get(via)!.find((x) => x !== l);
    if (via && other) {
      const [from, to] = [l, other].map((x) => x.source === via ? x.target : x.source);
      done.add(other);
      if (from !== to && from !== via && to !== via) { add(from, to, via, [l, other]); continue; }
      done.delete(other);
    }
    add(l.source, l.target, null, [l]);
  }
  return ways;
}

export function bundlesOf(ways: Way[]): Way[][] {
  const found = new Map<string, Way[]>();
  for (const w of ways) { const key = `${w.a}\n${w.b}`, there = found.get(key); if (there) there.push(w); else found.set(key, [w]); }
  return [...found.values()].filter((b) => b.length > 1);
}

/** How far the lines of a bundle are apart; with border nodes on them there is room for their symbols. */
export const spacingOf = (ways: Way[], length: number, usual: number, wide: number) => Math.min(ways.some((w) => w.via) ? wide : usual, 0.4 * length / Math.max(1, ways.length - 1));

const aside = (p: Point, course: Point[]) => Math.min(...course.slice(1).map((q, i) => toSegment(p, course[i], q)));
const deviation = (a: Point[], b: Point[]) => Math.max(...a.map((p) => aside(p, b)), ...b.map((p) => aside(p, a)));

/**
 * Splits a bundle where the files show courses that really differ. Lines without a course go with a known one, which is
 * where a second circuit usually runs. ``guess`` leads a line whose course is not known past the stations in between.
 */
export function strandsOf(ways: Way[], known: (w: Way) => Point[] | null, place: (id: string) => Point, spacing: number, guess: (ids: string[], points: Point[]) => Point[]): Strand[] {
  const { a, b } = ways[0], [from, to] = [place(a), place(b)], length = distance(from, to), strands: Strand[] = [];
  const join = (s: Strand, w: Way, course: Point[] | null) => { s.ways.push(w); s.courses.push(course); };
  const guessed = ways.flatMap((w) => {
    const course = known(w);
    if (!course) return [w];
    const same = strands.find((s) => deviation(s.base, course) <= Math.max(3 * spacing, 0.08 * length));
    if (same) join(same, w, course); else strands.push({ ways: [w], courses: [course], base: course, known: true });
    return [];
  });
  const close = Math.max(4 * spacing, 0.15 * length);
  for (const w of guessed.filter((x) => x.via)) {
    const at = place(w.via!), same = strands.find((s) => aside(at, s.base) <= close), course: Point[] = [from, at, to];
    if (same) join(same, w, course); else strands.push({ ways: [w], courses: [course], base: course, known: false });
  }
  for (const w of guessed.filter((x) => !x.via)) {
    const same = strands.find((s) => s.known || deviation(s.base, [from, to]) <= close);
    if (same) join(same, w, null); else strands.push({ ways: [w], courses: [null], base: [from, to], known: false });
  }
  for (const s of strands) if (!s.known) {
    const vias = s.ways.flatMap((w) => w.via ? [w.via] : []), ids = [a, ...vias, b], at = vias.map(place);
    const mid: Point = [at.reduce((sum, p) => sum + p[0], 0) / at.length, at.reduce((sum, p) => sum + p[1], 0) / at.length];
    s.base = at.length ? [...guess(ids, [from, mid]), ...guess(ids, [mid, to]).slice(1)] : guess(ids, [from, to]);
  }
  return strands;
}

/** Leaves out points that hardly change the course; beside it they would only make kinks. */
function simple(points: Point[], tolerance: number): Point[] {
  const [a, b] = [points[0], points[points.length - 1]];
  let far = 0, at = 0;
  for (let i = 1; i < points.length - 1; i++) { const d = toSegment(points[i], a, b); if (d > far) { far = d; at = i; } }
  return far <= tolerance ? [a, b] : [...simple(points.slice(0, at + 1), tolerance).slice(0, -1), ...simple(points.slice(at), tolerance)];
}

/** The same course at a distance from it, to the right of its direction on the screen. */
export function shifted(course: Point[], by: number): Point[] {
  const angles = course.slice(1).map((p, i) => Math.atan2(p[1] - course[i][1], p[0] - course[i][0]));
  return course.map(([x, y], i) => {
    const before = angles[Math.max(0, i - 1)], after = angles[Math.min(angles.length - 1, i)], turn = Math.atan2(Math.sin(after - before), Math.cos(after - before)) / 2;
    const away = by / Math.max(0.5, Math.cos(turn));
    return [x - Math.sin(before + turn) * away, y + Math.cos(before + turn) * away];
  });
}

/** What replaces the first points of a lane, and how many of them. */
interface Ending { head: Point[]; gone: number }
function cut(lane: Point[], length: number, head: Point): Ending {
  let rest = Math.min(length, 0.4 * lengthOf(lane));
  for (let i = 1; i < lane.length; i++) {
    const [a, b] = [lane[i - 1], lane[i]], own = distance(a, b);
    if (rest < own) return { head: [head, [a[0] + (b[0] - a[0]) * rest / own, a[1] + (b[1] - a[1]) * rest / own]], gone: i };
    rest -= own;
  }
  return { head: [head], gone: 1 };
}

/** Where a lane meets its busbar: straight where the busbar is wide enough, otherwise the lanes come together before it. */
function ending(lane: Point[], base: Point[], by: number, widest: number, bar?: Slot | null): Ending {
  const [x, y] = base[0], length = distance(base[0], base[1]) || 1, [ux, uy] = [(base[1][0] - x) / length, (base[1][1] - y) / length];
  if (!bar) return cut(lane, 1.5 * widest, base[0]);
  if (Math.abs(uy) < FLAT) {
    const end = ux > 0 ? bar.right - 2 : bar.left + 2;
    return cut(lane, Math.abs(end - x) + 2.5 * widest, [end, bar.y + clamp(by * 0.3 * Math.sign(ux), -3, 3)]);
  }
  const meets = lane[0][0] + (bar.y - lane[0][1]) * ux / uy, at = clamp(meets, bar.left + 2, bar.right - 2);
  return at === meets ? { head: [[at, bar.y]], gone: 1 } : cut(lane, Math.abs(at - x) + widest, [at, bar.y]);
}

export interface Lane { way: Way; route: Point[]; by: number } // how far it is from the middle, in the direction of the course
export interface Beam { routes: Map<string, Point[]>; vias: Map<string, Point>; lanes: Lane[] }
/**
 * Draws the circuits of a strand side by side at the same distance all the way, like those of one overhead line. Each ends
 * at a place of its own on the busbar, and a border node sits on its own line.
 */
export function beam({ ways, courses, base }: Omit<Strand, 'known'>, spacing: number, place: (id: string) => Point, bars?: [Slot | null, Slot | null]): Beam {
  const course = simple(base, 0.15 * spacing), last = course.length - 1, total = lengthOf(course) || 1, [dx, dy] = [course[last][0] - course[0][0], course[last][1] - course[0][1]];
  const sign = Math.abs(dy) > Math.abs(dx) ? -Math.sign(dy) : Math.sign(dx) || 1; // so that the first one is on the left, or on top
  const beside = (p: Point) => {
    let best = { away: Infinity, side: 0, share: 0 }, done = 0;
    for (let i = 1; i <= last; i++) {
      const [a, b] = [course[i - 1], course[i]], { at, share } = nearest(p, a, b), long = distance(a, b), away = distance(p, at);
      if (away < best.away) best = { away, side: away * Math.sign((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])), share: (done + share * long) / total };
      done += long;
    }
    return best;
  };
  // where the files show which one is on which side it stays there, otherwise they are in the order of their names
  const sides = courses.map((c) => c && c.length > 2 ? c.slice(1, -1).reduce((sum, p) => sum + beside(p).side, 0) / (c.length - 2) * sign : NaN), told = Math.max(...sides) - Math.min(...sides) >= 1;
  const order = ways.map((way, i) => ({ way, i })).sort((p, q) => (told ? sides[p.i] - sides[q.i] : 0) || p.way.name.localeCompare(q.way.name, 'en', { numeric: true }) || p.i - q.i);
  const shares = new Map(ways.flatMap((w) => w.via ? [[w.via, beside(place(w.via)).share] as const] : [])), all = [...shares.values()], mean = all.reduce((sum, s) => sum + s, 0) / all.length;
  const level = (Math.max(...all) - Math.min(...all)) * total < 3 * spacing; // border nodes close to each other stand side by side
  const widest = (ways.length - 1) / 2 * spacing, back = [...course].reverse(), found: Beam = { routes: new Map(), vias: new Map(), lanes: [] };
  order.forEach(({ way }, n) => {
    const by = (n * spacing - widest) * sign, lane = shifted(course, by), start = ending(lane, course, by, widest, bars?.[0]), end = ending([...lane].reverse(), back, -by, widest, bars?.[1]);
    const route = [...start.head, ...lane.slice(start.gone, lane.length - end.gone), ...end.head.reverse()], lead = (gid: string, turned: boolean, points: Point[]) => found.routes.set(gid, turned ? [...points].reverse() : points);
    found.lanes.push({ way, route, by });
    if (!way.via) { lead(way.parts[0].gid, way.parts[0].turned, route); return; }
    const { at, angle } = along(course, level ? mean : shares.get(way.via)!), to: Point = [at[0] - Math.sin(angle) * by, at[1] + Math.cos(angle) * by];
    const index = route.slice(1).reduce((best, p, i) => toSegment(to, route[i], p) < toSegment(to, route[best - 1], route[best]) - 1e-9 ? i + 1 : best, 1), spot = nearest(to, route[index - 1], route[index]).at;
    found.vias.set(way.via, spot);
    lead(way.parts[0].gid, way.parts[0].turned, [...route.slice(0, index), spot]);
    lead(way.parts[1].gid, way.parts[1].turned, [spot, ...route.slice(index)]);
  });
  return found;
}
