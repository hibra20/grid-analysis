import { ASSIGNED, isSatellite, toSegment } from '../model';
import { COIL, unitsBySite, type DrawnUnit, type Unit } from '../station';
import type { NetLink, NetNode, Network, Point } from '../types';
import { place, type Cell, type Edge } from './place';
import { Router, steps, wayOf, type Box, type Port } from './route';
import { PITCH, pointShape, stationShape, toMap, type Device, type Level, type Shape } from './shape';

export interface Name { x: number; y: number; anchor: 'start' | 'middle' | 'end' }
/** What is drawn, in map units. */
export interface Plan {
  bars: Map<string, [number, number, number, number]>; at: Map<string, Point>; units: Map<string, DrawnUnit>; routes: Map<string, Point[]>;
  names: Map<string, Name>; frames: Map<string, [number, number, number, number]>;
}
export interface SavedPlan { pitch: number; places: Record<string, [number, number, Shape]>; paths: Record<string, Cell[]> }
export interface Quality { lines: number; crossings: number; bends: number; forced: number }

interface Station { id: string; name: string; levels: { node: NetNode; devices: Device[] }[]; units: Unit[]; point: boolean; x: number; y: number; shape: Shape; nets: number[] }
interface Line { gid: string; ends: [string, string]; at: [number, number] }

const MARGIN = 14, LANES = 12, HALF = PITCH / 2, PASSES = 3;
/** Free tracks between neighbouring columns and rows: a small plan is seen whole and stays compact, a large one is read
 * close up and needs the room; a very large one gets less of it, as every track costs time to route through. */
const gapOf = (stations: number) => stations < 60 ? 6 : stations <= 1500 ? 11 : 7;
const letters = (name: string) => Math.ceil((name.length * 6.8 + 6) / PITCH);

/** The network as a single-line plan: see docs/CLEAN-PLAN.md for its rules. */
export class CleanPlan {
  plan: Plan = { bars: new Map(), at: new Map(), units: new Map(), routes: new Map(), names: new Map(), frames: new Map() };
  ready = false;
  private stations: Station[] = [];
  private lines: Line[] = [];
  private stationOf = new Map<string, number>();
  private drawnUnits = new Set<string>();
  private router!: Router;

  constructor(private data: Network) { this.read(); }

  private read() {
    const { data } = this, byId = new Map(data.nodes.map((n) => [n.id, n])), around = new Map<string, NetLink[]>(data.nodes.map((n) => [n.id, []]));
    for (const l of data.links) { around.get(l.source)!.push(l); around.get(l.target)!.push(l); }
    const other = (l: NetLink, id: string) => l.source === id ? l.target : l.source;
    const hangs = (n: NetNode) => isSatellite(n) && !n.site && around.get(n.id)!.every((l) => ASSIGNED.has(l.kind)) && around.get(n.id)!.filter((l) => !isSatellite(byId.get(other(l, n.id))!)).length < 2;
    const units = unitsBySite(data.sites, data.links, byId), used = new Set<string>(), hung = new Set<string>();
    const devices = (id: string): Device[] => around.get(id)!.flatMap((l) => {
      const next = byId.get(other(l, id))!;
      if (used.has(next.id) || !ASSIGNED.has(l.kind) || !hangs(next)) return [];
      used.add(next.id); hung.add(l.gid);
      return [{ id: next.id, gid: l.gid, next: devices(next.id) }];
    });
    const add = (id: string, name: string, nodes: NetNode[], own: Unit[], point: boolean) => {
      for (const n of nodes) { this.stationOf.set(n.id, this.stations.length); used.add(n.id); }
      this.stations.push({ id, name, levels: nodes.map((node) => ({ node, devices: [] })), units: own, point, x: 0, y: 0, shape: pointShape(id), nets: [] });
    };
    for (const site of data.sites) add(site.id, site.name, site.stations.map((k) => byId.get(k)!).sort((a, b) => (b.kv ?? 0) - (a.kv ?? 0)), units.get(site.id) ?? [], false);
    for (const own of units.values()) for (const u of own) this.drawnUnits.add(u.id);
    const winding = (l: NetLink) => l.kind === 'Transformer' && this.drawnUnits.has(l.aid ?? l.gid);
    for (const n of data.nodes) if (!used.has(n.id) && !hangs(n)) { if (n.kind === 'Transformer 3W' && around.get(n.id)!.every(winding)) used.add(n.id); else add(n.id, n.id, [n], [], around.get(n.id)!.length <= 8); }
    for (const s of this.stations) for (const level of s.levels) if (!s.point) level.devices = devices(level.node.id);
    for (const s of this.stations) if (s.point) for (const d of devices(s.id)) this.release(d, s.id, add, byId, hung);
    for (const n of data.nodes) if (!used.has(n.id)) add(n.id, n.id, [n], [], true);
    for (const l of data.links) {
      if (hung.has(l.gid) || winding(l)) continue;
      const a = this.stationOf.get(l.source), b = this.stationOf.get(l.target);
      if (a === undefined || b === undefined || l.source === l.target) continue;
      this.stations[a].nets.push(this.lines.length); if (b !== a) this.stations[b].nets.push(this.lines.length);
      this.lines.push({ gid: l.gid, ends: [l.source, l.target], at: [a, b] });
    }
  }
  /** What hangs on a point has no busbar to hang on and stands by itself. */
  private release(d: Device, _host: string, add: (id: string, name: string, nodes: NetNode[], own: Unit[], point: boolean) => void, byId: Map<string, NetNode>, hung: Set<string>) {
    hung.delete(d.gid); add(d.id, d.id, [byId.get(d.id)!], [], true);
    for (const n of d.next) this.release(n, d.id, add, byId, hung);
  }

  /** How many lines leave each busbar upwards and downwards, or for an upright busbar to the left and to the right. */
  private shapeOf(s: Station, spot: (i: number) => Cell): Shape {
    if (s.point) return pointShape(s.id);
    const me = this.stations.indexOf(s), [cx, cy] = spot(me);
    let level = 0, upright = 0;
    const ways = new Map<string, Map<number, { way: Cell; count: number }>>(s.levels.map((l) => [l.node.id, new Map()]));
    for (const i of s.nets) {
      const { ends, at } = this.lines[i];
      for (const k of [0, 1]) if (at[k] === me) {
        const [ox, oy] = spot(at[1 - k]), way: Cell = [ox - cx, oy - cy];
        const there = ways.get(ends[k])!, bundle = there.get(at[1 - k]);
        if (bundle) bundle.count += 1; else there.set(at[1 - k], { way, count: 1 });
        const l = Math.hypot(...way) || 1; level += Math.abs(way[0]) / l; upright += Math.abs(way[1]) / l;
      }
    }
    const turn = s.levels.length === 1 && level > upright * 1.25;
    const levels = s.levels.map((l): Level => {
      const need = { up: 0, down: 0 }, unsure: number[] = [];
      for (const { way: [dx, dy], count } of ways.get(l.node.id)!.values()) { const [along, across] = turn ? [dy, dx] : [dx, dy]; if (Math.abs(across) < Math.abs(along) * 0.5) unsure.push(count); else need[across < 0 ? 'up' : 'down'] += count; }
      for (const count of unsure) need[need.up <= need.down ? 'up' : 'down'] += count;
      return { id: l.node.id, need, devices: l.devices };
    });
    return stationShape(levels, s.units, turn);
  }

  async arrange(progress: (share: number) => void = () => {}): Promise<Quality> {
    let since = Date.now();
    const breathe = async (share: number) => { if (Date.now() - since < 40) return; progress(share); await new Promise((go) => setTimeout(go)); since = Date.now(); };
    const parts = this.components(), cells: Cell[] = new Array(this.stations.length), sizes: { part: number[]; w: number; h: number }[] = [];
    for (const [n, part] of parts.entries()) {
      const index = new Map(part.map((i, k) => [i, k])), edges = new Map<string, Edge>();
      for (const i of part) for (const n of this.stations[i].nets) {
        const [a, b] = this.lines[n].at;
        if (a !== i || a === b) continue;
        const id = a < b ? `${a} ${b}` : `${b} ${a}`, there = edges.get(id);
        if (there) there.weight += 0.25; else edges.set(id, { a: index.get(a)!, b: index.get(b)!, weight: 1 });
      }
      const spots = part.map((i) => { const own = this.stations[i].levels.map((l) => l.node); return { x: own.reduce((s, m) => s + m.sx, 0) / own.length, y: own.reduce((s, m) => s + m.sy, 0) / own.length }; });
      const placing = place(spots, [...edges.values()], part.length > 1500 ? 5 : 10);
      let step = placing.next();
      while (!step.done) { await breathe(0.35 * (n + step.value) / parts.length); step = placing.next(); }
      step.value.forEach((c, k) => { cells[part[k]] = c; });
      sizes.push({ part, ...this.settle(part, cells, [...edges.values()]) });
    }
    this.shelve(sizes);
    this.build();
    const order = this.lines.map((_, i) => i), far = (i: number) => { const [a, b] = this.lines[i].at.map((s) => this.stations[s]); return Math.hypot(a.x - b.x, a.y - b.y); }, pair = (i: number) => [...this.lines[i].at].sort((a, b) => a - b).join(' ');
    order.sort((a, b) => far(a) - far(b) || (pair(a) < pair(b) ? -1 : pair(a) > pair(b) ? 1 : a - b));
    for (let pass = 0; pass < PASSES; pass++) for (const [n, i] of order.entries()) {
      if (pass && !this.poor(i)) continue;
      this.lead(i);
      await breathe(0.35 + 0.65 * (pass + n / order.length) / PASSES);
    }
    this.finish();
    return this.quality();
  }

  private poor(i: number) { const { gid } = this.lines[i], path = this.router.paths.get(gid)!; return path.length > 4 || this.router.forced.has(gid) || this.router.crossings(gid) > 0; }

  private components(): number[][] {
    const seen = new Set<number>(), found: number[][] = [];
    for (let i = 0; i < this.stations.length; i++) if (!seen.has(i)) {
      const part = [i]; seen.add(i);
      for (const k of part) for (const n of this.stations[k].nets) for (const o of this.lines[n].at) if (!seen.has(o)) { seen.add(o); part.push(o); }
      found.push(part);
    }
    return found.sort((a, b) => b.length - a.length);
  }

  /** The room a station takes with its name, around its middle. */
  private room(s: Station): Box {
    const [x0, y0, x1, y1] = s.shape.box, wide = s.point ? 0 : Math.min(9, letters(s.name));
    return this.uprightBar(s) ? { x0: Math.min(x0, -(wide >> 1)), y0: y0 - 1, x1: Math.max(x1, wide >> 1), y1 } : { x0, y0, x1: x1 + wide, y1 };
  }
  private uprightBar(s: Station) { const bar = Object.values(s.shape.bars)[0]; return !!bar && bar[0] === bar[2] && bar[1] !== bar[3]; }

  /** Columns and rows get the width their stations and the lines between them need. */
  private settle(part: number[], cells: Cell[], edges: Edge[]): { w: number; h: number } {
    for (const i of part) this.stations[i].shape = this.shapeOf(this.stations[i], (k) => cells[k]);
    const size = [0, 0];
    for (const axis of [0, 1] as const) {
      const count = Math.max(...part.map((i) => cells[i][axis])) + 1, across = Math.max(...part.map((i) => cells[i][1 - axis])) + 1, before = new Array(count).fill(0), after = new Array(count).fill(0), through = new Array(count).fill(0);
      for (const i of part) { const r = this.room(this.stations[i]), c = cells[i][axis]; before[c] = Math.max(before[c], -(axis ? r.y0 : r.x0)); after[c] = Math.max(after[c], axis ? r.y1 : r.x1); }
      for (const e of edges) { const [a, b] = [cells[part[e.a]], cells[part[e.b]]], [low, high] = [a[axis], b[axis]].sort((p, q) => p - q); if (a[1 - axis] !== b[1 - axis]) for (let c = low; c < high; c++) through[c] += e.weight; }
      const at: number[] = [];
      for (let c = 0; c < count; c++) at.push(c ? at[c - 1] + after[c - 1] + before[c] + gapOf(part.length) + Math.min(LANES, Math.round(3.5 * through[c - 1] / across)) : before[0]);
      for (const i of part) this.stations[i][axis ? 'y' : 'x'] = at[cells[i][axis]];
      size[axis] = at[count - 1] + after[count - 1];
    }
    return { w: size[0], h: size[1] };
  }

  /** The parts of a network that are not connected stand beside and below each other. */
  private shelve(sizes: { part: number[]; w: number; h: number }[]) {
    const area = sizes.reduce((s, p) => s + (p.w + 8) * (p.h + 6), 0), wide = Math.max(sizes[0]?.w ?? 0, Math.sqrt(area * 1.7));
    let x = 0, y = 0, high = 0;
    for (const { part, w, h } of sizes) {
      if (x && x + w > wide) { x = 0; y += high + 8; high = 0; }
      for (const i of part) { this.stations[i].x += x; this.stations[i].y += y; }
      x += w + 8; high = Math.max(high, h);
    }
  }

  private build(paths: Map<string, Cell[]> = new Map()) {
    let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
    const take = (a: number, b: number, c: number, d: number) => { x0 = Math.min(x0, a); y0 = Math.min(y0, b); x1 = Math.max(x1, c); y1 = Math.max(y1, d); };
    for (const s of this.stations) take(s.x + s.shape.box[0], s.y + s.shape.box[1], s.x + s.shape.box[2], s.y + s.shape.box[3]);
    for (const path of paths.values()) for (const [x, y] of path) take(x, y, x, y);
    this.router = new Router(x0 - MARGIN, y0 - MARGIN, x1 - x0 + 2 * MARGIN + 1, y1 - y0 + 2 * MARGIN + 1);
    this.stations.forEach((s, i) => {
      for (const b of s.shape.solid) this.router.block({ x0: s.x + b[0], y0: s.y + b[1], x1: s.x + b[2], y1: s.y + b[3] }, i + 1);
      if (s.point) return;
      const [, by0, bx1] = s.shape.box, wide = letters(s.name), name = this.uprightBar(s) ? [-(wide >> 1), by0 - 1, wide >> 1, by0 - 1] : [bx1 + 1, Object.values(s.shape.bars)[0][1], bx1 + wide, Object.values(s.shape.bars)[0][1]];
      this.router.avoid({ x0: s.x + name[0], y0: s.y + name[1], x1: s.x + name[2], y1: s.y + name[3] });
    });
    for (const [id, path] of paths) this.router.keep(id, path);
  }

  /** Lines between the same two stations leave on the same side and run beside each other. */
  private lead(i: number) {
    const { gid, ends, at } = this.lines[i], bundle = this.stations[at[0]].nets.filter((n) => n !== i && this.lines[n].at.includes(at[1]) && (at[0] !== at[1])), ways: [Set<number>, Set<number>] = [new Set(), new Set()], beside: Cell[][] = [];
    for (const n of bundle) {
      const path = this.router.paths.get(this.lines[n].gid);
      if (!path || path.length < 2) continue;
      beside.push(path);
      const turned = this.lines[n].at[0] !== at[0], last = path.length - 1, out = [wayOf(path[0], path[1]), wayOf(path[last], path[last - 1])];
      ways[0].add(out[turned ? 1 : 0]); ways[1].add(out[turned ? 0 : 1]);
    }
    const ports = (k: 0 | 1) => { const s = this.stations[at[k]]; return s.shape.ports[ends[k]].map(([x, y, way, cost]): Port => [x + s.x, y + s.y, way, (bundle.length && cost === 3 ? 9 : cost) + (ways[k].size && !ways[k].has(way) && !s.point ? 9 : 0)]); };
    this.router.lead({ id: gid, from: ports(0), to: ports(1), own: [at[0] + 1, at[1] + 1] }, beside);
  }

  quality(): Quality {
    let crossings = 0, bends = 0;
    for (const { gid } of this.lines) { crossings += this.router.crossings(gid); bends += Math.max(0, this.router.paths.get(gid)!.length - 2); }
    return { lines: this.lines.length, crossings: crossings / 2, bends, forced: this.router.forced.size };
  }

  stationIdOf(node: string): string | null { const i = this.stationOf.get(node) ?? this.stations.findIndex((s) => s.shape.devices[node]); return this.stations[i]?.id ?? null; }

  /** Moves a station to the nearest free place on the grid and leads its lines anew. */
  move(id: string, dx: number, dy: number): boolean {
    const me = this.stations.findIndex((o) => o.id === id), s = this.stations[me];
    if (!s) return false;
    const wish: Cell = [s.x + Math.round(dx / PITCH), s.y + Math.round(dy / PITCH)], box = (o: Station, x = o.x, y = o.y) => [x + o.shape.box[0], y + o.shape.box[1], x + o.shape.box[2], y + o.shape.box[3]];
    const others = this.stations.filter((o) => o !== s).map((o) => box(o)), free = (x: number, y: number) => { const b = box(s, x, y); return others.every((o) => o[0] - 3 > b[2] || o[2] + 3 < b[0] || o[1] - 3 > b[3] || o[3] + 3 < b[1]); };
    s.shape = this.shapeOf(s, (i) => i === me ? wish : [this.stations[i].x, this.stations[i].y]);
    let best: Cell = wish, least = Infinity;
    for (let ring = 0; ring < 200 && ring <= least; ring++) for (let x = -ring; x <= ring; x++) for (let y = -ring; y <= ring; y++) if (Math.max(Math.abs(x), Math.abs(y)) === ring && Math.hypot(x, y) < least && free(wish[0] + x, wish[1] + y)) { least = Math.hypot(x, y); best = [wish[0] + x, wish[1] + y]; }
    [s.x, s.y] = best;
    const mine = new Set(s.nets), [x0, y0, x1, y1] = box(s), paths = new Map(this.router.paths);
    this.lines.forEach((l, i) => { if (steps(paths.get(l.gid) ?? []).some(([x, y]) => x >= x0 - 1 && x <= x1 + 1 && y >= y0 - 1 && y <= y1 + 1)) mine.add(i); });
    for (const i of mine) paths.delete(this.lines[i].gid);
    this.build(paths);
    for (let pass = 0; pass < 2; pass++) for (const i of mine) this.lead(i);
    this.finish();
    return true;
  }

  /** Moves the part of a line that was taken hold of sideways; the line keeps its directions. */
  shift(gid: string, at: Point, by: Point): boolean {
    const path = this.router.paths.get(gid);
    if (!path) return false;
    const next = shifted(path, [at[0] / PITCH, at[1] / PITCH], [by[0] / PITCH, by[1] / PITCH]);
    if (!next) return false;
    this.router.keep(gid, next); this.finish();
    return true;
  }

  save(): SavedPlan {
    return { pitch: PITCH, places: Object.fromEntries(this.stations.map((s) => [s.id, [s.x, s.y, s.shape]])), paths: Object.fromEntries(this.router.paths) };
  }
  restore(saved: SavedPlan): boolean {
    const whole = Number.isInteger, cells = (path: unknown) => Array.isArray(path) && path.length > 1 && path.every((c) => Array.isArray(c) && c.length === 2 && c.every(whole));
    if (saved.pitch !== PITCH || !saved.places || !saved.paths || !this.stations.every((s) => { const [x, y, shape] = saved.places[s.id] ?? []; return whole(x) && whole(y) && shape && s.levels.every((l) => shape.ports?.[l.node.id] && (s.point || shape.bars?.[l.node.id])); }) || !this.lines.every((l) => cells(saved.paths[l.gid]))) return false;
    for (const s of this.stations) [s.x, s.y, s.shape] = structuredClone(saved.places[s.id]);
    this.build(new Map(this.lines.map((l) => [l.gid, saved.paths[l.gid]])));
    this.finish();
    return true;
  }

  private finish() {
    const plan: Plan = { bars: new Map(), at: new Map(), units: new Map(), routes: new Map(), names: new Map(), frames: new Map() };
    for (const s of this.stations) {
      const here = ([x, y]: Cell): Point => toMap([x + s.x, y + s.y]), { shape } = s;
      for (const [id, [x0, y0, x1, y1]] of Object.entries(shape.bars)) {
        const [a, b] = [here([x0, y0]), here([x1, y1])], up = x0 === x1 && y0 !== y1;
        plan.bars.set(id, up ? [a[0], a[1] - HALF, b[0], b[1] + HALF] : [a[0] - HALF, a[1], b[0] + HALF, b[1]]);
        plan.at.set(id, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]);
      }
      for (const [id, c] of Object.entries(shape.devices)) plan.at.set(id, here(c));
      for (const [gid, path] of Object.entries(shape.stubs)) plan.routes.set(gid, path.map(here));
      const [ox, oy] = here([0, 0]), moved = ([x, y]: Point): Point => [x + ox, y + oy];
      for (const [id, u] of Object.entries(shape.units)) plan.units.set(id, { coils: u.coils.map(moved), leads: u.leads.map(([a, b]) => [moved(a), moved(b)]) });
      if (s.levels.length > 1) {
        const bars = s.levels.map((l) => plan.bars.get(l.node.id)!), coils = s.units.flatMap((u) => plan.units.get(u.id)!.coils);
        plan.frames.set(s.id, [Math.min(...bars.map((b) => b[0]), ...coils.map((c) => c[0] - COIL)) - 6, Math.min(...bars.map((b) => b[1])) - 11, Math.max(...bars.map((b) => b[2]), ...coils.map((c) => c[0] + COIL)) + 6, Math.max(...bars.map((b) => b[3])) + 11]);
      }
    }
    for (const n of this.data.nodes) if (!plan.at.has(n.id)) { const u = this.data.links.find((l) => l.source === n.id || l.target === n.id), drawn = u && plan.units.get(u.aid ?? u.gid); plan.at.set(n.id, drawn ? drawn.coils[0] : [0, 0]); }
    for (const { gid } of this.lines) plan.routes.set(gid, this.router.paths.get(gid)!.map(toMap));
    this.name(plan);
    this.plan = plan; this.ready = true;
  }

  /** Every name stands where no line, busbar or other name is. */
  private name(plan: Plan) {
    const size = 12, cells = new Map<string, number[][]>(), over = (b: number[]) => { const keys: string[] = []; for (let x = Math.floor(b[0] / 64); x <= Math.floor(b[2] / 64); x++) for (let y = Math.floor(b[1] / 64); y <= Math.floor(b[3] / 64); y++) keys.push(`${x} ${y}`); return keys; };
    const take = (b: number[]) => { for (const k of over(b)) { const there = cells.get(k); if (there) there.push(b); else cells.set(k, [b]); } };
    const hits = (b: number[]) => { const found = new Set<number[]>(); for (const k of over(b)) for (const o of cells.get(k) ?? []) if (o[0] < b[2] && b[0] < o[2] && o[1] < b[3] && b[1] < o[3]) found.add(o); return found.size; };
    for (const route of plan.routes.values()) for (const [i, [x, y], all] of steps(route.map(([a, b]): Cell => [a / PITCH, b / PITCH])).map((p, i, all) => [i, p, all] as const)) { take([x * PITCH - 4, y * PITCH - 4, x * PITCH + 4, y * PITCH + 4]); if (i) { const [mx, my] = [(x + all[i - 1][0]) * HALF, (y + all[i - 1][1]) * HALF]; take([mx - 4, my - 4, mx + 4, my + 4]); } }
    for (const [x0, y0, x1, y1] of plan.bars.values()) take([x0 - 4, y0 - 4, x1 + 4, y1 + 4]);
    for (const s of this.stations) for (const id of Object.keys(s.shape.devices)) { const [x, y] = plan.at.get(id)!; take([x - 9, y - 9, x + 9, y + 9]); }
    for (const u of plan.units.values()) for (const [x, y] of u.coils) take([x - COIL, y - COIL, x + COIL, y + COIL]);
    for (const s of [...this.stations].sort((a, b) => b.nets.length - a.nets.length)) {
      if (s.point) continue;
      const bars = s.levels.map((l) => plan.bars.get(l.node.id)!), [x0, y0, x1, y1] = [Math.min(...bars.map((b) => b[0])), Math.min(...bars.map((b) => b[1])), Math.max(...bars.map((b) => b[2])), Math.max(...bars.map((b) => b[3]))], top = bars[0], wide = s.name.length * 6.8, mx = (x0 + x1) / 2, my = (top[1] + top[3]) / 2;
      const spots: Name[] = this.uprightBar(s) ? [{ x: mx, y: y0 - 8, anchor: 'middle' }, { x: mx, y: y1 + 17, anchor: 'middle' }, { x: x1 + 8, y: my + 4, anchor: 'start' }, { x: x0 - 8, y: my + 4, anchor: 'end' }]
        : [{ x: top[2] + 6, y: my + 4, anchor: 'start' }, { x: top[0] - 6, y: my + 4, anchor: 'end' }, { x: mx, y: y0 - 8, anchor: 'middle' }, { x: mx, y: y1 + 17, anchor: 'middle' }];
      spots.push({ x: x1 + 7, y: y0 - 7, anchor: 'start' }, { x: x1 + 7, y: y1 + 15, anchor: 'start' }, { x: x0 - 7, y: y0 - 7, anchor: 'end' }, { x: x0 - 7, y: y1 + 15, anchor: 'end' });
      const box = ({ x, y, anchor }: Name) => { const left = x - (anchor === 'start' ? 0 : anchor === 'end' ? wide : wide / 2); return [left, y - size + 2, left + wide, y + 2]; };
      let best = spots[0], least = Infinity;
      for (const spot of spots) { const n = hits(box(spot)); if (n < least) { least = n; best = spot; } if (!n) break; }
      take(box(best)); plan.names.set(s.id, best);
    }
  }
}

/** A line with one of its straight parts moved to a parallel track, or null if there is no room for that. */
export function shifted(path: Cell[], at: Point, by: Point): Cell[] | null {
  let part = 0, near = Infinity;
  for (let i = 1; i < path.length; i++) { const d = toSegment(at, path[i - 1], path[i]); if (d < near) { near = d; part = i - 1; } }
  const [a, b] = [path[part], path[part + 1]], way: Cell = [Math.sign(b[0] - a[0]), Math.sign(b[1] - a[1])], slanted = way[0] !== 0 && way[1] !== 0;
  const off = Math.round((by[1] * way[0] - by[0] * way[1]) / (slanted ? 1 : way[0] ** 2 + way[1] ** 2)), side: Cell = slanted ? [0, off * way[0]] : [-way[1] * off, way[0] * off];
  if (!off) return path;
  const moved = ([x, y]: Cell): Cell => [x + side[0], y + side[1]];
  const joint = (outer: Cell | undefined, corner: Cell, along: 1 | -1): Cell[] | null => {
    if (outer) {
      const dx = Math.sign(corner[0] - outer[0]), dy = Math.sign(corner[1] - outer[1]), cross = dx * way[1] - dy * way[0], from = moved(corner);
      if (cross) { const t = ((from[0] - outer[0]) * way[1] - (from[1] - outer[1]) * way[0]) / cross; return t >= 1 && Number.isInteger(t) ? [[outer[0] + dx * t, outer[1] + dy * t]] : null; }
    }
    if (slanted) return null;
    const far = Math.abs(off), start: Cell = [corner[0] + way[0] * along, corner[1] + way[1] * along], end = moved([corner[0] + way[0] * along * (1 + far), corner[1] + way[1] * along * (1 + far)]);
    return along > 0 ? [corner, start, end] : [end, start, corner];
  };
  const [before, after] = [joint(path[part - 1], a, 1), joint(path[part + 2], b, -1)];
  if (!before || !after) return null;
  const next = [...path.slice(0, part), ...before, ...after, ...path.slice(part + 2)], [p, q] = [before[before.length - 1], after[0]];
  return Math.sign(q[0] - p[0]) === way[0] && Math.sign(q[1] - p[1]) === way[1] ? next : null;
}
