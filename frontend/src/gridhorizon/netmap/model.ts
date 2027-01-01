import { CleanPlan, type Plan, type SavedPlan } from './clean';
import { Detours } from './detour';
import { beam, bundlesOf, spacingOf, strandsOf, waysOf, type Way } from './parallel';
import type { Bends, Mode, NetLink, NetNode, Network, Point } from './types';

export const LINES = new Set(['Line', 'Tie line']);
export const ASSIGNED = new Set(['Assignment', 'Busbar', 'Generating field']);
const SATELLITES = new Set(['Busbar', 'Generating field', 'Generation', 'Load', 'Compensation', 'Equivalent injection', 'Converter']);
const PALETTE: Record<string, string> = {
  '380/400 kV': '#d62027', '220/225 kV': '#008a45', '150 kV': '#1f6fb2', '110 kV': '#8e44ad', '< 100 kV': '#7f8c8d', unknown: '#7f8c8d',
  'Generating field': '#e67e22', Generation: '#d4a90c', Load: '#5d6d7e', Compensation: '#a04000', 'Equivalent injection': '#7b7d7d',
  Converter: '#6c3483', Transformer: '#252523', Busbar: '#16a085', 'Border node': '#34495e', Foreign: '#95a5a6', 'Multipod node': '#252523',
};

/** Lines the files have no course for. On the geographic map theirs is estimated. */
export const isEstimated = (l: NetLink) => LINES.has(l.kind) && !l.route;

/** The voltage levels of an open station stand below each other, the highest on top, this far apart. */
export const LEVEL_STEP = 22;

export const kvClass = (kv: number | null) => !kv ? 'unknown' : kv >= 300 ? '380/400 kV' : kv >= 200 ? '220/225 kV'
  : kv >= 130 ? '150 kV' : kv >= 100 ? '110 kV' : '< 100 kV';
export const catColour = (cat: string) => PALETTE[cat] ?? `hsl(${[...cat].reduce((a, c) => a + c.charCodeAt(0), 0) * 47 % 360} 55% 45%)`;
export const sourceOf = (x: { src?: string }) => x.src || 'OPC';
export const isSatellite = (n: NetNode) => SATELLITES.has(n.cat) && !n.apart;
/** The class outages are planned in. */
export const levelOf = (kv: number | null) => !kv ? null : kv >= 300 && kv <= 500 ? 380 : kv >= 200 && kv < 300 ? 220 : Math.round(kv);

/** The voltage levels that are planned on: the chosen ones the network has, otherwise 380 and 220 kV or its two highest. */
export function planningLevels(data: Network): number[] {
  const there = [...new Set(data.nodes.filter((n) => n.site && n.kv).map((n) => levelOf(n.kv)!))].sort((a, b) => b - a);
  const chosen = data.meta.options?.levels?.map((kv) => levelOf(kv)!), own = there.filter((v) => chosen?.some((c) => Math.abs(c - v) < 0.12 * Math.max(c, v)));
  return own.length ? own : there.some((v) => v === 380 || v === 220) ? [380, 220] : there.slice(0, 2);
}

export const distance = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1]);

export function kilometres(a: NetNode, b: NetNode): number | null {
  if (a.lat == null || b.lat == null || a.lon == null || b.lon == null) return null;
  const rad = Math.PI / 180, h = Math.sin((b.lat - a.lat) * rad / 2) ** 2
    + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin((b.lon - a.lon) * rad / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}

/** The n-th of several connections between the same two places runs beside the first; lines are drawn by parallel.ts. */
export function beside(a: Point, b: Point, place: number): Point[] {
  if (!place) return [a, b];
  const length = distance(a, b) || 1;
  const side = Math.min(26, length * 0.18) * Math.floor((place + 1) / 2) * (place % 2 ? 1 : -1);
  const nx = -(b[1] - a[1]) / length * side, ny = (b[0] - a[0]) / length * side;
  return [a, ...[0.2, 0.8].map((t): Point => [a[0] + (b[0] - a[0]) * t + nx, a[1] + (b[1] - a[1]) * t + ny]), b];
}

export function along(points: Point[], share: number): { at: Point; angle: number } {
  let rest = points.slice(1).reduce((sum, p, i) => sum + distance(points[i], p), 0) * share;
  let last = points.length - 1;
  while (last > 1 && !distance(points[last - 1], points[last])) last--;
  for (let i = 1; i <= last; i++) {
    const a = points[i - 1], b = points[i], length = distance(a, b);
    if (i === last) rest = Math.min(rest, length); // the sum of the parts may differ in the last digit
    if (length && rest <= length) return { at: [a[0] + (b[0] - a[0]) * rest / length, a[1] + (b[1] - a[1]) * rest / length], angle: Math.atan2(b[1] - a[1], b[0] - a[0]) };
    rest -= length;
  }
  return { at: points[0], angle: 0 };
}

export function toSegment(p: Point, a: Point, b: Point): number {
  const dx = b[0] - a[0], dy = b[1] - a[1], length = dx * dx + dy * dy;
  const t = length ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length)) : 0;
  return Math.hypot(p[0] - a[0] - dx * t, p[1] - a[1] - dy * t);
}

/** The course of a circuit from its first to its second end where the files have one for every part of it. */
export function courseOf(w: Way, links: Map<string, NetLink>, at: (id: string) => Point, inner: (l: NetLink) => Point[] | null): Point[] | null {
  const parts = w.parts.map((p) => { const points = inner(links.get(p.gid)!); return points && (p.turned ? [...points].reverse() : points); });
  return parts.every((p) => p) ? [at(w.a), ...parts[0]!, ...w.via ? [at(w.via), ...parts[1]!] : [], at(w.b)] : null;
}

export interface Filters { tso: Set<string>; cat: Set<string>; src: Set<string>; loose: boolean }
export interface ViewNode {
  id: string; name: string; node: NetNode | null; members: NetNode[]; inside: NetLink[]; kind: string; cat: string; tso: string;
  kv: number | null; deg: number; satellite: boolean; at: Point;
}
export interface ViewLink { index: number; link: NetLink; a: ViewNode; b: ViewNode; place: number; turned: boolean; lines: number; bundle?: Bundle } // the n-th of so many between its ends
/** The lines between the same two places, drawn side by side. */
interface Bundle { ways: Way[]; nodes: Map<string, ViewNode>; links: Map<string, NetLink>; free: Map<string, number> } // the side of a line in its own direction that is free for its name, 0 between others
export interface View { nodes: Map<string, ViewNode>; links: ViewLink[]; at: Map<string, ViewLink[]> }

/** The network as it is arranged: positions, bends and what belongs to one station. */
export class Model {
  byId = new Map<string, NetNode>();
  groupOf = new Map<string, string>();
  siteName = new Map<string, string>();
  assets; stations;
  bends: Bends = { geo: {}, schematic: {} };
  mode: Mode;
  collapsed = new Set<string>();
  dragging = false; // only the lines of what is dragged are led anew
  round = false; // stations outlined as circles
  pixel = 1; // the size of a screen pixel: lines side by side stay equally far apart on the screen, like the symbols
  private single: CleanPlan | null = null;
  private first: SavedPlan | null = null; // the single-line plan as it was generated
  private planMoved = false;
  hidden: Filters = { tso: new Set(), cat: new Set(), src: new Set(), loose: false };
  private original: [number, number, number, number][];
  private placeOf: Map<NetNode, number>;
  private stacked = new Map<NetNode, Record<Mode, Point>>();
  private detours: Detours | null = null; // for the places as they are now

  constructor(public data: Network) {
    this.mode = data.geo ? 'geo' : 'schematic';
    data.nodes.forEach((n) => this.byId.set(n.id, n));
    this.original = data.nodes.map((n) => [n.x, n.y, n.sx, n.sy]);
    this.placeOf = new Map(data.nodes.map((n, i) => [n, i]));
    this.assets = new Map(data.assets.map((a) => [a.id, a]));
    this.stations = new Map(data.stations.map((s) => [s.id, s]));
    const around = new Map<string, string[]>();
    for (const l of data.links) {
      around.set(l.source, [...around.get(l.source) ?? [], l.target]);
      around.set(l.target, [...around.get(l.target) ?? [], l.source]);
    }
    for (const site of data.sites) if (site.stations.length > 1) {
      this.siteName.set(site.id, site.name);
      site.stations.forEach((id) => this.groupOf.set(id, site.id));
    }
    for (const site of data.sites) {
      const [first, ...others] = site.stations.map((id) => this.byId.get(id)!).sort((a, b) => (b.kv ?? 0) - (a.kv ?? 0));
      others.forEach((n, i) => {
        const by = (dx: number, dy: number): Point => Math.hypot(dx, dy) > 60 ? [0, 0] : [dx, dy + LEVEL_STEP * (i + 1)];
        this.stacked.set(n, { geo: by(first.x - n.x, first.y - n.y), schematic: by(first.sx - n.sx, first.sy - n.sy) });
      });
    }
    for (const n of data.nodes) if (n.kind === 'Transformer 3W') {
      const homes = new Set((around.get(n.id) ?? []).map((id) => this.groupOf.get(id)));
      const [home] = homes;
      if (homes.size === 1 && home) this.groupOf.set(n.id, home);
    }
  }

  /** The same network seen in one of its two views; this one stays as it is. */
  in(mode: Mode): Model { return mode === this.mode ? this : Object.create(this, { mode: { value: mode } }); }
  /** Everything the drawing of this view depends on, to tell whether it has to be drawn again. */
  state(): string {
    const { tso, cat, src, loose } = this.hidden;
    return JSON.stringify([[tso, cat, src].map((s) => [...s].sort()), loose, this.data.nodes.map((n) => this.mode === 'geo' ? [n.x, n.y] : [n.sx, n.sy]), this.bends[this.mode], this.plan && this.single!.save()]);
  }

  /** The single-line plan, once it is arranged and as long as the schematic view is chosen. */
  get plan(): Plan | null { return this.mode === 'schematic' && this.single?.ready ? this.single.plan : null; }
  get arranged() { return !!this.single?.ready; }
  private arranging: Promise<void> | null = null;
  private watching = new Set<(share: number) => void>();
  /** Arranges the plan once, however many ask for it. */
  async arrange(progress?: (share: number) => void) {
    if (this.arranged) return;
    if (progress) this.watching.add(progress);
    this.arranging ??= (async () => {
      const single = new CleanPlan(this.data);
      await single.arrange((share) => this.watching.forEach((tell) => tell(share)));
      if (!this.arranged) { this.single = single; this.first = single.save(); }
    })();
    try { await this.arranging; } finally { this.arranging = null; this.watching.clear(); }
  }
  /** Moves stations of the plan and leads their lines anew. */
  shiftStations(ids: string[], dx: number, dy: number) { for (const id of ids) if (this.single!.move(id, dx, dy)) this.planMoved = true; }
  shiftLine(gid: string, at: Point, by: Point) { if (this.single!.shift(gid, at, by)) this.planMoved = true; }
  stationIn(id: string) { return this.single!.stationIdOf(id); }

  position(n: NetNode): Point { return this.plan?.at.get(n.id) ?? (this.mode === 'geo' ? [n.x, n.y] : [n.sx, n.sy]); }
  move(n: NetNode, dx: number, dy: number) {
    if (!this.dragging) this.detours = null;
    if (this.mode === 'geo') { n.x += dx; n.y += dy; } else { n.sx += dx; n.sy += dy; }
  }
  /** After dragging, everything finds its way past the new places. */
  dropped() { this.dragging = false; this.detours = null; }
  /** How far it was moved from where it was generated. */
  shifted(n: NetNode): Point { const i = this.placeOf.get(n)!, [x, y, sx, sy] = this.original[i]; return this.mode === 'geo' ? [n.x - x, n.y - y] : [n.sx - sx, n.sy - sy]; }
  get moved() { return this.planMoved || this.data.nodes.some((n, i) => [n.x, n.y, n.sx, n.sy].some((v, k) => v !== this.original[i][k])) || Object.values(this.bends).some((b) => Object.keys(b).length > 0); }
  snapshot() {
    const places = this.data.nodes.map((n): [number, number, number, number] => [n.x, n.y, n.sx, n.sy]), bends = structuredClone(this.bends), plan = this.single?.ready ? this.single.save() : null, planMoved = this.planMoved;
    return () => { this.detours = null; if (plan) { this.single!.restore(plan); this.planMoved = planMoved; } this.data.nodes.forEach((n, i) => { [n.x, n.y, n.sx, n.sy] = places[i]; }); this.bends = bends; };
  }
  reset() {
    this.detours = null;
    this.data.nodes.forEach((n, i) => { [n.x, n.y, n.sx, n.sy] = this.original[i]; });
    this.bends = { geo: {}, schematic: {} };
    if (this.first) this.single!.restore(this.first);
    this.planMoved = false;
  }

  visible = (n: NetNode) => !this.hidden.tso.has(n.tso || '') && !this.hidden.cat.has(n.cat) && !(this.hidden.loose && n.loose);
  viewId(id: string) {
    if (this.plan) return id;
    const group = this.groupOf.get(id);
    return group && this.collapsed.has(group) ? group : id;
  }

  view(): View {
    this.detours = null;
    const nodes = new Map<string, ViewNode>(), links: ViewLink[] = [], at = new Map<string, ViewLink[]>(), places = new Map<string, number>();
    const shown = (n: NetNode) => {
      const id = this.viewId(n.id);
      let found = nodes.get(id);
      if (!found) {
        const own = id === n.id;
        nodes.set(id, found = { id, name: own ? n.id : this.siteName.get(id)!, node: own ? n : null, members: [], inside: [],
          kind: own ? n.kind : 'Station group', cat: n.cat, tso: n.tso, kv: n.kv, deg: 0, satellite: own && isSatellite(n), at: [0, 0] });
        at.set(id, []);
      }
      if (n.kind !== 'Transformer 3W' || found.node) found.members.push(n);
      return found;
    };
    for (const n of this.data.nodes) if (this.visible(n)) shown(n);
    for (const v of nodes.values()) {
      if (!v.node) {
        v.members.sort((a, b) => (b.kv ?? 0) - (a.kv ?? 0));
        if (v.members[0]) { v.kv = v.members[0].kv; v.cat = kvClass(v.kv); v.tso = v.members[0].tso; }
      }
      this.locate(v);
    }
    this.data.links.forEach((link, index) => {
      const s = this.byId.get(link.source)!, t = this.byId.get(link.target)!;
      if (!this.visible(s) || !this.visible(t) || this.hidden.src.has(sourceOf(link))) return;
      const a = nodes.get(this.viewId(s.id))!, b = nodes.get(this.viewId(t.id))!;
      if (a === b) { a.inside.push(link); return; }
      const turned = a.id > b.id, pair = turned ? `${b.id}|${a.id}` : `${a.id}|${b.id}`, place = places.get(pair) ?? 0;
      places.set(pair, place + 1);
      const found = { index, link, a, b, place, turned, lines: 1 };
      links.push(found);
      at.get(a.id)!.push(found); at.get(b.id)!.push(found);
      a.deg += 1; b.deg += 1;
    });
    for (const x of links) x.lines = places.get(x.turned ? `${x.b.id}|${x.a.id}` : `${x.a.id}|${x.b.id}`)!;
    const byGid = new Map(links.map((x) => [x.link.gid, x])), ways = this.plan ? [] : waysOf(links.map((x) => ({ gid: x.link.gid, source: x.a.id, target: x.b.id, name: x.link.name, line: LINES.has(x.link.kind) })), (id) => nodes.get(id)!.kind === 'Border node');
    for (const own of bundlesOf(ways)) {
      const lines = own.flatMap((w) => w.parts.map((p) => byGid.get(p.gid)!)), bundle = { ways: own, nodes, links: new Map(lines.map((x) => [x.link.gid, x.link])), free: new Map() };
      for (const x of lines) x.bundle = bundle;
      this.lay(bundle);
    }
    return { nodes, links, at };
  }

  locate(v: ViewNode) {
    const points = v.members.map((n) => this.position(n));
    const [dx, dy] = !this.plan && v.node && this.stacked.get(v.node)?.[this.mode] || [0, 0];
    v.at = [points.reduce((s, p) => s + p[0], 0) / points.length + dx, points.reduce((s, p) => s + p[1], 0) / points.length + dy];
  }

  route(x: ViewLink): Point[] {
    const drawn = this.plan?.routes.get(x.link.gid);
    if (drawn) return drawn;
    const lane = x.bundle && this.lay(x.bundle).get(x.link.gid);
    if (lane) return lane;
    const inner = this.innerOf(x.link);
    if (inner) return [x.a.at, ...inner, x.b.at];
    const [a, b] = x.turned ? [x.b, x.a] : [x.a, x.b], points = this.isEstimated(x.link) ? this.around([a.id, b.id], [a.at, b.at], 0) : beside(a.at, b.at, LINES.has(x.link.kind) ? 0 : x.place);
    return x.turned ? [...points].reverse() : points;
  }

  /** The points between the ends of a line: where the user bent it, otherwise the ones of the files. */
  innerOf(l: NetLink): Point[] | null { return this.bends[this.mode][l.gid] ?? (this.mode === 'geo' && l.route ? l.route.slice(1, -1) : null); }
  /** Whether a circuit may be put beside others: what the user arranged stays where it is. */
  isFree(w: Way, nodes: Map<string, { node: NetNode | null }>) { return !w.parts.some((p) => this.bends[this.mode][p.gid]) && !(w.via && this.shifted(nodes.get(w.via)!.node!).some((d) => Math.abs(d) > 1e-6)); }

  /** The courses of the lines of a bundle as everything is placed now; its border nodes move onto their lines. */
  private lay({ ways, nodes, links, free: open }: Bundle): Map<string, Point[]> {
    const found = new Map<string, Point[]>(), at = (id: string) => { const v = nodes.get(id)!; return v.kind === 'Border node' ? this.position(v.node!) : v.at; };
    const free = ways.filter((w) => this.isFree(w, nodes));
    open.clear();
    if (free.length < 2) return found;
    const spacing = spacingOf(free, distance(at(free[0].a), at(free[0].b)), 11 * this.pixel, 18 * this.pixel);
    for (const strand of strandsOf(free, (w) => courseOf(w, links, at, (l) => this.innerOf(l)), at, spacing, (ids, [a, b]) => this.mode === 'geo' ? this.around(ids, [a, b], (free.length - 1) / 2 * spacing) : [a, b])) {
      if (strand.ways.length < 2) continue;
      const { routes, vias, lanes } = beam(strand, spacing, at);
      lanes.forEach(({ way, by }, i) => way.parts.forEach((p) => open.set(p.gid, i && i < lanes.length - 1 ? 0 : Math.sign(by) * (p.turned ? -1 : 1))));
      routes.forEach((points, gid) => found.set(gid, points));
      vias.forEach((p, id) => { nodes.get(id)!.at = p; });
    }
    return found;
  }

  /** Whether the course shown is a guess: the files have none and nobody bent the line. */
  isEstimated(l: NetLink) { return this.mode === 'geo' && isEstimated(l) && !this.bends.geo[l.gid]; }

  /** What belongs to one station counts as one place for the lines that go past. */
  homeOf(id: string) { return this.groupOf.get(id) ?? id; }

  private around(ends: string[], [a, b]: [Point, Point], width: number): Point[] {
    this.detours ??= new Detours(this.data.nodes.filter((n) => this.visible(n) && !isSatellite(n) && n.kind !== 'Transformer 3W').map((n) => {
      const [x, y] = this.position(n), [dx, dy] = this.stacked.get(n)?.[this.mode] ?? [0, 0];
      return { id: this.homeOf(n.id), x: x + dx, y: y + dy, r: n.site ? 18 : 10 };
    }));
    return this.detours.course(a, b, ends.map((id) => this.homeOf(id)), width);
  }

  /** A bend where the line was grabbed; the line keeps the course it had. */
  addBend(x: ViewLink, p: Point): number {
    const route = this.route(x);
    let best = 0, nearest = Infinity;
    for (let i = 1; i < route.length; i++) {
      const d = toSegment(p, route[i - 1], route[i]);
      if (d < nearest) { nearest = d; best = i; }
    }
    const inner = route.slice(1, -1);
    inner.splice(best - 1, 0, p);
    this.bends[this.mode][x.link.gid] = inner;
    return best - 1;
  }
  moveBend(gid: string, index: number, p: Point) { this.bends[this.mode][gid][index] = p; }
  removeBend(x: ViewLink, index: number) {
    const inner = this.route(x).slice(1, -1);
    inner.splice(index, 1);
    this.bends[this.mode][x.link.gid] = inner;
  }

  saveLayout() {
    return JSON.stringify({ format: 'gridhorizon-layout/1',
      positions: Object.fromEntries(this.data.nodes.map((n) => [n.id, [n.x, n.y, n.sx, n.sy].map((v) => Math.round(v * 10) / 10)])), bends: this.bends,
      ...(this.single?.ready ? { plan: this.single.save() } : {}) });
  }
  /** Also reads the layouts of the earlier version, which had positions only. */
  loadLayout(text: string): number {
    const saved = JSON.parse(text) as Record<string, unknown>, own = saved.format === 'gridhorizon-layout/1';
    const positions = (own ? saved.positions : saved) as Record<string, unknown> | undefined;
    if (!positions || typeof positions !== 'object') throw new Error('no positions');
    const number = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
    const point = (v: unknown): v is Point => Array.isArray(v) && v.length === 2 && v.every(number);
    this.detours = null;
    let count = 0;
    for (const n of this.data.nodes) {
      const p = positions[n.id];
      if (Array.isArray(p) && p.length === 4 && p.every(number)) { [n.x, n.y, n.sx, n.sy] = p; count += 1; }
    }
    if (!count) throw new Error('no position fits');
    const known = new Set(this.data.links.map((l) => l.gid)), bends = (own ? saved.bends : null) as Partial<Bends> | null;
    for (const mode of ['geo', 'schematic'] as const) {
      this.bends[mode] = Object.fromEntries(Object.entries(bends?.[mode] ?? {}).filter(([id, points]) => known.has(id) && Array.isArray(points) && points.every(point)));
    }
    if (own && saved.plan) {
      const single = new CleanPlan(this.data);
      if (single.restore(saved.plan as SavedPlan)) { this.single = single; this.first ??= single.save(); this.planMoved = true; }
    }
    return count;
  }
}
