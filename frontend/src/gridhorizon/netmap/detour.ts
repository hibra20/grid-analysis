import type { Point } from './types';

/** A place lines keep away from: a station with its busbars and name, or a single node. */
export interface Place { id: string; x: number; y: number; r: number }

interface Spot extends Place { free: number } // how far away the next place is

const CELL = 160, TURNS = 24, LONGEST = 1.35, CLEAR = 1.15;
const apart = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const lengthOf = (points: Point[]) => points.slice(1).reduce((sum, p, i) => sum + apart(points[i], p), 0);

/** The point of a stretch that is nearest to p, and where on the stretch it is. */
export function nearest(p: Point, a: Point, b: Point): { at: Point; share: number } {
  const dx = b[0] - a[0], dy = b[1] - a[1], length = dx * dx + dy * dy;
  const share = length ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length)) : 0;
  return { at: [a[0] + dx * share, a[1] + dy * share], share };
}

/** Leads lines whose course is not known around the stations they do not end at. */
export class Detours {
  private cells = new Map<string, Spot[]>();
  private known = new Map<string, Point[]>();

  constructor(places: Place[]) {
    const widest = places.reduce((most, p) => Math.max(most, p.r), 0);
    const raw = new Map<string, Place[]>(), key = (x: number, y: number) => `${Math.floor(x / CELL)} ${Math.floor(y / CELL)}`;
    for (const p of places) { const cell = raw.get(key(p.x, p.y)); if (cell) cell.push(p); else raw.set(key(p.x, p.y), [p]); }
    const reach = Math.ceil(2 * widest / CELL);
    for (const p of places) {
      // between two stations close to each other a line still finds its way
      let free = Infinity;
      const cx = Math.floor(p.x / CELL), cy = Math.floor(p.y / CELL);
      for (let x = cx - reach; x <= cx + reach; x++) for (let y = cy - reach; y <= cy + reach; y++) {
        for (const q of raw.get(`${x} ${y}`) ?? []) if (q !== p && q.id !== p.id) free = Math.min(free, Math.hypot(p.x - q.x, p.y - q.y));
      }
      const r = Math.min(p.r, 0.45 * free);
      if (r < 1) continue;
      const own = { ...p, r, free };
      for (let x = Math.floor((p.x - r) / CELL); x <= Math.floor((p.x + r) / CELL); x++) for (let y = Math.floor((p.y - r) / CELL); y <= Math.floor((p.y + r) / CELL); y++) {
        const cell = this.cells.get(`${x} ${y}`);
        if (cell) cell.push(own); else this.cells.set(`${x} ${y}`, [own]);
      }
    }
  }

  private along(a: Point, b: Point): Set<Spot> {
    const found = new Set<Spot>(), steps = Math.max(1, Math.ceil(apart(a, b) / (CELL / 2)));
    let last = '';
    for (let i = 0; i <= steps; i++) {
      const cx = Math.floor((a[0] + (b[0] - a[0]) * i / steps) / CELL), cy = Math.floor((a[1] + (b[1] - a[1]) * i / steps) / CELL);
      if (last === `${cx} ${cy}`) continue;
      last = `${cx} ${cy}`;
      for (let x = cx - 1; x <= cx + 1; x++) for (let y = cy - 1; y <= cy + 1; y++) for (const p of this.cells.get(`${x} ${y}`) ?? []) found.add(p);
    }
    return found;
  }

  /**
   * The course from a to b past everything but its own ends; a straight line where nothing is in the way. ``width`` is the
   * room that several lines side by side need on each side of it.
   */
  course(a: Point, b: Point, ends: string[], width = 0): Point[] {
    const key = `${ends.join('|')}|${a}|${b}|${width}`, there = this.known.get(key);
    if (there) return there;
    const found = this.find(a, b, new Set(ends), width);
    this.known.set(key, found);
    return found;
  }

  private find(a: Point, b: Point, own: Set<string>, width: number): Point[] {
    /** Near its own ends a line has no room to give way, so less is asked for there. */
    const room = (p: Spot) => Math.min(p.r + width, Math.max(p.r, 0.6 * p.free), 0.7 * apart(a, [p.x, p.y]), 0.7 * apart(b, [p.x, p.y]));
    const crossed = (points: Point[]) => {
      let worst: { place: Spot; need: number; index: number; at: Point; share: number } | null = null, most = 0.02, sum = 0;
      for (let i = 1; i < points.length; i++) for (const place of this.along(points[i - 1], points[i])) {
        if (own.has(place.id)) continue;
        const need = room(place), { at, share } = nearest([place.x, place.y], points[i - 1], points[i]), lack = need < 1 ? 0 : 1 - apart(at, [place.x, place.y]) / need;
        if (lack <= 0.02) continue;
        sum += lack;
        if (lack > most) { most = lack; worst = { place, need, index: i, at, share }; }
      }
      return { worst, sum };
    };
    const straight = apart(a, b);
    let points: Point[] = [a, b], state = crossed(points), best = points, least = state.sum;
    for (let turn = 0; turn < TURNS && state.worst; turn++) {
      const { place, need, index, at, share } = state.worst, from = points[index - 1], to = points[index], length = apart(from, to) || 1;
      const pass = (side: number, away: number): Point => [place.x - (to[1] - from[1]) / length * side * away, place.y + (to[0] - from[0]) / length * side * away];
      const side = (at[0] - place.x) * -(to[1] - from[1]) + (at[1] - place.y) * (to[0] - from[0]) >= 0 ? 1 : -1;
      // a bend that is too close itself is moved, otherwise a new one is made
      const bend = share < 0.02 && index > 1 ? index - 1 : share > 0.98 && index < points.length - 1 ? index : 0;
      const next = [side, -side].map((s) => {
        const course = [...points];
        if (bend) {
          const [x, y] = points[bend], away = apart([x, y], [place.x, place.y]);
          course[bend] = away > 0.1 && s === side ? [place.x + (x - place.x) / away * need * CLEAR, place.y + (y - place.y) / away * need * CLEAR] : pass(s, need * CLEAR);
        } else course.splice(index, 0, pass(s, need * CLEAR));
        return { course, state: crossed(course), length: lengthOf(course) };
      }).filter((c) => c.length <= LONGEST * straight).sort((p, q) => p.state.sum - q.state.sum || p.length - q.length)[0];
      if (!next) break;
      points = next.course; state = next.state;
      if (state.sum < least - 1e-6) { best = points; least = state.sum; }
    }
    // bends that turned out not to be needed
    for (let i = best.length - 2; i > 0; i--) {
      const without = best.filter((_, k) => k !== i);
      if (crossed(without).sum <= least + 1e-6) best = without;
    }
    return best;
  }
}
