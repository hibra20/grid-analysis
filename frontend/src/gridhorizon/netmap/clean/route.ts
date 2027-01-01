import type { Cell } from './place';
import { WAYS } from './shape';

export type Port = [number, number, number, number]; // x, y, way out of the busbar, extra cost
export interface Net { id: string; from: Port[]; to: Port[]; own: [number, number] }
export interface Box { x0: number; y0: number; x1: number; y1: number }

const BEND = 2.6, CROSS = 7, SLANTED = 5, CROWD = 0.7, BESIDE = 0.82, RIM = 1.2, TIGHT = 1.2, EARLY = 3, FORCED = 60, EAGER = 1.08, DIAGONAL = Math.SQRT2;
const FULL = 9;

/**
 * Leads lines over a grid of tracks. A track carries one line; two lines meet only where both run straight on and cross.
 * A line changes its direction by 45 degrees at a time, so there is no sharp corner.
 */
export class Router {
  private owner: Int32Array; private second: Int32Array; private axis: Int8Array; private slants: Uint8Array;
  private crowd: Uint8Array; private solid: Uint8Array; private rim: Int32Array; private soft: Uint8Array; private near: Int32Array;
  private best: Float32Array; private from: Int32Array; private seen: Int32Array; private closed: Int32Array; private goal: Int32Array; private goalWays: Uint8Array;
  private run = 0; private bundle = 0;
  private heads: number[] = []; private item = new Int32Array(1 << 16); private next = new Int32Array(1 << 16); private filled = 0; private lowest = 0; private base = 0;
  readonly paths = new Map<string, Cell[]>();
  private numbers = new Map<string, number>(); private ids: string[] = [''];
  forced = new Set<string>();

  constructor(private x0: number, private y0: number, private w: number, private h: number) {
    const n = w * h;
    this.owner = new Int32Array(n); this.second = new Int32Array(n); this.axis = new Int8Array(n).fill(-1); this.slants = new Uint8Array(n);
    this.crowd = new Uint8Array(n); this.solid = new Uint8Array(n); this.rim = new Int32Array(n); this.soft = new Uint8Array(n); this.near = new Int32Array(n);
    this.best = new Float32Array(n * 8); this.from = new Int32Array(n * 8); this.seen = new Int32Array(n * 8); this.closed = new Int32Array(n * 8);
    this.goal = new Int32Array(n); this.goalWays = new Uint8Array(n);
  }

  private at(x: number, y: number) { return (y - this.y0) * this.w + x - this.x0; }
  private holds(x: number, y: number) { return x >= this.x0 && y >= this.y0 && x < this.x0 + this.w && y < this.y0 + this.h; }
  private each({ x0, y0, x1, y1 }: Box, act: (v: number) => void) { for (let y = Math.max(y0, this.y0); y <= Math.min(y1, this.y0 + this.h - 1); y++) for (let x = Math.max(x0, this.x0); x <= Math.min(x1, this.x0 + this.w - 1); x++) act(this.at(x, y)); }

  /** What no line may run across, and the rim that is kept for the lines of this station. */
  block(box: Box, station: number, add = true) {
    this.each(box, (v) => { this.solid[v] = add ? 1 : 0; });
    this.each({ x0: box.x0 - 1, y0: box.y0 - 1, x1: box.x1 + 1, y1: box.y1 + 1 }, (v) => { this.rim[v] = add ? this.rim[v] && this.rim[v] !== station ? -1 : station : 0; });
  }
  /** Where names stand: lines go round it if that is not far. */
  avoid(box: Box) { this.each(box, (v) => { this.soft[v] = 1; }); }

  private number(id: string) { let n = this.numbers.get(id); if (!n) { n = this.ids.length; this.ids.push(id); this.numbers.set(id, n); } return n; }

  private mark(id: string, path: Cell[], on: boolean) {
    const n = this.number(id), points = steps(path);
    for (let i = 0; i < points.length; i++) {
      const [x, y] = points[i], v = this.at(x, y), before = points[i - 1], after = points[i + 1];
      const inner = before && after, straight = inner && after[0] - x === x - before[0] && after[1] - y === y - before[1];
      if (inner) {
        if (on) {
          if (this.owner[v]) { this.second[v] = n; this.axis[v] = FULL; } else { this.owner[v] = n; this.axis[v] = straight ? axisOf(after[0] - x, after[1] - y) : FULL; }
        } else {
          if (this.second[v] === n) this.second[v] = 0; else if (this.owner[v] === n) { this.owner[v] = this.second[v]; this.second[v] = 0; }
          this.axis[v] = this.owner[v] ? this.axisAt(this.owner[v], x, y) : -1;
        }
        for (const [dx, dy] of WAYS) if (this.holds(x + dx, y + dy)) this.crowd[this.at(x + dx, y + dy)] += on ? 1 : -1;
      }
      if (after && after[0] !== x && after[1] !== y) {
        const cell = this.at(Math.min(x, after[0]), Math.min(y, after[1])), bit = (after[0] - x) * (after[1] - y) > 0 ? 1 : 2;
        if (on) this.slants[cell] |= bit; else this.slants[cell] &= ~bit;
      }
    }
  }
  private axisAt(n: number, x: number, y: number) {
    const points = steps(this.paths.get(this.ids[n]) ?? []), i = points.findIndex((p) => p[0] === x && p[1] === y), [a, b] = [points[i - 1], points[i + 1]];
    return a && b && b[0] - x === x - a[0] && b[1] - y === y - a[1] ? axisOf(b[0] - x, b[1] - y) : FULL;
  }

  keep(id: string, path: Cell[]) { this.drop(id); this.paths.set(id, path); this.mark(id, path, true); }
  drop(id: string) { const path = this.paths.get(id); if (path) { this.paths.delete(id); this.mark(id, path, false); } }

  /** What is waiting, sorted into steps of an eighth, which is all the order the search needs. */
  private push(key: number, item: number) {
    const slot = Math.max(this.lowest, (key - this.base) * 8 | 0);
    if (this.filled === this.item.length) { const [i, n] = [this.item, this.next]; this.item = new Int32Array(i.length * 2); this.item.set(i); this.next = new Int32Array(n.length * 2); this.next.set(n); }
    while (this.heads.length <= slot) this.heads.push(-1);
    this.item[this.filled] = item; this.next[this.filled] = this.heads[slot]; this.heads[slot] = this.filled++;
  }
  private pop(): number {
    while (this.lowest < this.heads.length && this.heads[this.lowest] < 0) this.lowest += 1;
    if (this.lowest >= this.heads.length) return -1;
    const at = this.heads[this.lowest];
    this.heads[this.lowest] = this.next[at];
    return this.item[at];
  }

  /** The best way for a line, or null. `beside` are lines between the same two stations, which it accompanies. */
  search(net: Net, beside: Cell[][] = [], force = false): Cell[] | null {
    const run = ++this.run, { w, x0, y0 } = this, [stationA, stationB] = net.own;
    this.heads.length = 0; this.filled = 0; this.lowest = 0;
    const bundle = ++this.bundle;
    // it keeps one track free between itself and them
    for (const path of beside) for (const [x, y] of steps(path)) for (const [dx, dy] of WAYS) if (this.holds(x + 2 * dx, y + 2 * dy)) this.near[this.at(x + 2 * dx, y + 2 * dy)] = bundle;
    let gx0 = Infinity, gy0 = Infinity, gx1 = -Infinity, gy1 = -Infinity;
    const toll = new Map<number, number>();
    for (const [x, y, way, cost] of net.to) {
      if (!this.holds(x, y)) continue;
      const v = this.at(x, y);
      if (this.goal[v] !== run) { this.goal[v] = run; this.goalWays[v] = 0; }
      this.goalWays[v] |= 1 << (way + 4) % 8; toll.set(v * 8 + (way + 4) % 8, cost);
      gx0 = Math.min(gx0, x); gy0 = Math.min(gy0, y); gx1 = Math.max(gx1, x); gy1 = Math.max(gy1, y);
    }
    const left = (x: number, y: number) => { const dx = Math.max(gx0 - x, 0, x - gx1), dy = Math.max(gy0 - y, 0, y - gy1); return (Math.max(dx, dy) + (DIAGONAL - 1) * Math.min(dx, dy)) * (beside.length ? BESIDE : 1) * EAGER; };
    this.base = Math.min(...net.from.map(([x, y]) => left(x, y)));
    const closed = this.closed;
    for (const [x, y, way, cost] of net.from) {
      if (!this.holds(x, y)) continue;
      const s = this.at(x, y) * 8 + way;
      if (this.seen[s] === run && this.best[s] <= cost) continue;
      this.seen[s] = run; this.best[s] = cost; this.from[s] = -1;
      this.push(cost + left(x, y), s);
    }
    for (let s = this.pop(); s >= 0; s = this.pop()) {
      if (closed[s] === run) continue;
      closed[s] = run;
      const v = s >> 3, way = s & 7, x = v % w + x0, y = (v / w | 0) + y0, cost = this.best[s], first = this.from[s] === -1;
      if (!first && this.goal[v] === run && this.goalWays[v] & 1 << way) return this.trace(s);
      const crossing = !first && this.owner[v] > 0;
      for (let turn = first || crossing ? 0 : -1; turn <= (first || crossing ? 0 : 1); turn++) {
        const d = way + turn + 8 & 7, [dx, dy] = WAYS[d], nx = x + dx, ny = y + dy;
        if (!this.holds(nx, ny)) continue;
        const to = this.at(nx, ny), end = this.goal[to] === run && (this.goalWays[to] & 1 << d) !== 0;
        let more = dx && dy ? DIAGONAL : 1;
        if (turn) more += BEND + Math.min(3, this.crowd[v]) * TIGHT + (this.rim[v] ? EARLY : 0);
        if (end) more += toll.get(to * 8 + d) ?? 0;
        else {
          if (this.solid[to]) continue;
          const rim = this.rim[to];
          if (rim) { if (rim !== stationA && rim !== stationB) { if (!force) continue; more += FORCED; } else more += RIM; }
          if (this.owner[to]) {
            if (this.axis[to] === FULL || this.axis[to] === d % 4 || rim) { if (!force || this.second[to]) continue; more += FORCED; }
            more += CROSS + ((this.axis[to] - d) % 2 ? SLANTED : 0);
          } else if (this.near[to] === bundle && beside.length && !this.crowd[to]) more *= BESIDE;
          else more += Math.min(3, this.crowd[to]) * CROWD;
          if (this.soft[to]) more += 1.5;
        }
        if (dx && dy) { const cell = this.at(Math.min(x, nx), Math.min(y, ny)); if (this.slants[cell] & (dx * dy > 0 ? 2 : 1)) more += CROSS; }
        const next = to * 8 + d, sum = cost + more;
        if (this.seen[next] === run && (this.best[next] <= sum || closed[next] === run)) continue;
        this.seen[next] = run; this.best[next] = sum; this.from[next] = s;
        this.push(sum + left(nx, ny), next);
      }
    }
    return null;
  }

  private trace(end: number): Cell[] {
    const found: Cell[] = [];
    for (let s = end; s >= 0; s = this.from[s]) { const v = s >> 3; found.push([v % this.w + this.x0, (v / this.w | 0) + this.y0]); }
    return simple(found.reverse());
  }

  /** Leads a line, or leads it anew if it is there. */
  lead(net: Net, beside: Cell[][] = []): Cell[] {
    this.drop(net.id);
    let path = this.search(net, beside);
    this.forced.delete(net.id);
    if (!path) { this.forced.add(net.id); path = this.search(net, beside, true) ?? [[net.from[0][0], net.from[0][1]], [net.to[0][0], net.to[0][1]]]; }
    if (aligned(path)) { this.paths.set(net.id, path); this.mark(net.id, path, true); } else this.paths.set(net.id, path);
    return path;
  }

  crossings(id: string): number {
    let found = 0;
    const path = steps(this.paths.get(id) ?? []);
    for (let i = 1; i < path.length; i++) {
      const [x, y] = path[i], [px, py] = path[i - 1];
      if (i < path.length - 1 && this.second[this.at(x, y)]) found += 1;
      if (x !== px && y !== py && this.slants[this.at(Math.min(x, px), Math.min(y, py))] === 3) found += 1;
    }
    return found;
  }
}

export const wayOf = ([ax, ay]: Cell, [bx, by]: Cell) => WAYS.findIndex(([dx, dy]) => dx === Math.sign(bx - ax) && dy === Math.sign(by - ay));
const axisOf = (dx: number, dy: number) => wayOf([0, 0], [dx, dy]) % 4;
const aligned = (path: Cell[]) => path.every((p, i) => !i || p[0] === path[i - 1][0] || p[1] === path[i - 1][1] || Math.abs(p[0] - path[i - 1][0]) === Math.abs(p[1] - path[i - 1][1]));

/** Every point of the grid a line runs over. */
export function steps(path: Cell[]): Cell[] {
  if (!path.length || !aligned(path)) return [];
  const found: Cell[] = [path[0]];
  for (let i = 1; i < path.length; i++) {
    let [x, y] = path[i - 1];
    const [tx, ty] = path[i], dx = Math.sign(tx - x), dy = Math.sign(ty - y);
    while (x !== tx || y !== ty) { x += dx; y += dy; found.push([x, y]); }
  }
  return found;
}

/** Without the points where nothing changes. */
function simple(path: Cell[]): Cell[] {
  return path.filter((p, i) => !i || i === path.length - 1 || Math.sign(p[0] - path[i - 1][0]) !== Math.sign(path[i + 1][0] - p[0]) || Math.sign(p[1] - path[i - 1][1]) !== Math.sign(path[i + 1][1] - p[1]));
}
