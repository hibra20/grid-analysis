import { PITCH } from './clean/shape';
import { Detours } from './detour';
import { ASSIGNED, along, beside, courseOf, distance, isSatellite, levelOf, LINES } from './model';
import type { Model } from './model';
import { MARGINS } from './morph';
import { beam, bundlesOf, FLAT, spacingOf, strandsOf, waysOf, type Lane } from './parallel';
import { COIL, drawUnits, levelGap, unitsBySite, type Bar, type DrawnUnit } from './station';
import type { Asset, NetLink, NetNode, Point, Site } from './types';
import { figmaId } from './uuid';

export interface SvgOptions { levels: number[]; map: boolean; stationNames: boolean; lineNames: boolean; edges?: boolean } // edges: false for other programs, see exportSvg; without the legend, too
type Values = Record<string, string | number | null | undefined>;

const LEVELS = [52, 110, 220, 380], LARGE = 'Large equipment', FRAMES = 'Station frames', LOOSE = 'loose elements', BORDER = 'CrossBorderConnections';
const DEVICES = ['VirtualNodes', 'Transformers', 'Busbars', 'Compensation', 'Loads', 'Generation'];
const GROUPS: Record<string, string> = { Load: 'Loads', Compensation: 'Compensation', Busbar: 'Busbars', 'Multipod node': 'VirtualNodes', 'Border node': 'VirtualNodes' };
const FONT = { 'font-family': 'Arial' }, INK = '#252523', HALO = { stroke: '#FFFFFF', 'stroke-width': 3, 'paint-order': 'stroke' };
const DERIVED = 'tie line name (derived)';

export const levelColour = (level: number | null) => level === 380 || (level ?? 0) > 500 ? '#D62027' : level === 220 ? '#008A45'
  : (level ?? 0) >= 130 ? '#1F6FB2' : (level ?? 0) >= 100 ? '#8E44AD' : '#7F8C8D';

// characters XML does not allow, and what has a meaning in it
const escape = (v: string | number) => String(v).replace(/[\u0000-\u001f\u007f\ufffe\uffff]/g, ' ')
  .replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);
const num = (v: number) => String(Math.round(v * 10) / 10 || 0);
const tag = (name: string, values: Values, inside: string | string[] = '') => {
  const attributes = Object.entries(values).map(([k, v]) => v === '' || v == null ? '' : ` ${k}="${typeof v === 'number' ? num(v) : escape(v)}"`).join('');
  const text = typeof inside === 'string' ? inside : inside.join('');
  return text ? `<${name}${attributes}>${text}</${name}>` : `<${name}${attributes}/>`;
};
const slug = (text: string) => ({ '?': 'Unknown', X: 'BorderNodes' }[text] ?? text).replace(/[^\p{L}\p{N}_]+/gu, '_').replace(/^_+|_+$/g, '') || 'None';
const toward = (a: Point, b: Point, away: number): Point => {
  const length = distance(a, b);
  return length > away ? [a[0] + (b[0] - a[0]) * away / length, a[1] + (b[1] - a[1]) * away / length] : a;
};

/** A multipod node has no voltage of its own in every file; its lines do. */
export const podLevel = (n: NetNode, around: NetLink[] = []) => levelOf(n.kv ?? around.find((l) => l.kv)?.kv ?? null);

/** Neighbouring stations get room for their busbar and name. The factor is the same everywhere, so distances stay true. */
export function roomFactor(points: Point[]): number {
  const size = 400, cells = new Map<string, Point[]>();
  for (const p of points) {
    const key = `${Math.floor(p[0] / size)} ${Math.floor(p[1] / size)}`;
    cells.set(key, [...cells.get(key) ?? [], p]);
  }
  const near = points.map((p) => {
    let best = size;
    for (let dx = -1; dx < 2; dx++) for (let dy = -1; dy < 2; dy++) {
      for (const q of cells.get(`${Math.floor(p[0] / size) + dx} ${Math.floor(p[1] / size) + dy}`) ?? []) {
        const d = distance(p, q);
        if (d > 0.5 && d < best) best = d;
      }
    }
    return best;
  }).sort((a, b) => a - b);
  if (near.length < 3) return 1;
  let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [x, y] of points) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  const most = 450 * Math.sqrt(near.length) / Math.max(x1 - x0, y1 - y0, 1);
  return Math.min(8, most, Math.max(0.25, 100 / near[Math.floor(near.length / 5)]));
}

/** How much larger the planning map is than the network it is made of. */
export function mapFactor(model: Model): number {
  if (model.plan) return 1;
  const nodes = new Map(model.data.nodes.filter(model.visible).map((n) => [n.id, n]));
  const heads = model.data.sites.flatMap((s) => { const k = s.stations.find((id) => nodes.has(id)); return k ? [k] : []; });
  return roomFactor((heads.length ? heads : [...nodes.keys()]).map((k) => model.position(nodes.get(k)!)));
}

class Occupied {
  private cells = new Map<string, number[][]>();
  private *around(box: number[]) {
    for (let x = Math.floor(box[0] / 80); x <= Math.floor(box[2] / 80); x++) for (let y = Math.floor(box[1] / 80); y <= Math.floor(box[3] / 80); y++) yield `${x} ${y}`;
  }
  free(box: number[]) {
    for (const c of this.around(box)) for (const o of this.cells.get(c) ?? []) if (o[0] < box[2] && box[0] < o[2] && o[1] < box[3] && box[1] < o[3]) return false;
    return true;
  }
  take(box: number[]) {
    for (const c of this.around(box)) { const cell = this.cells.get(c); if (cell) cell.push(box); else this.cells.set(c, [box]); }
  }
}

/** Every fourth track of the plan, level and upright, as one path. */
function gridLines(x0: number, y0: number, width: number, height: number): string {
  const step = 4 * PITCH, from = (v: number) => Math.ceil(v / step) * step;
  let d = '';
  for (let x = from(x0); x <= x0 + width; x += step) d += `M${x} ${num(y0)}L${x} ${num(y0 + height)}`;
  for (let y = from(y0); y <= y0 + height; y += step) d += `M${num(x0)} ${y}L${num(x0 + width)} ${y}`;
  return d;
}

/**
 * The network as a map GridHorizon can plan outages on, in the layer tree of docs/SVG-MAP.md: Network-Map-1-SVG, category
 * (Lines_380, Stations_380, Station frames, ...), country as container, _UUID object. Everything that is shown is in it, whatever
 * the zoom; equipment of the planning levels gets a data-code, the rest is marked data-planning="none".
 */
export function networkSvg(model: Model, options: SvgOptions): string {
  const { data } = model, levels = new Set(options.levels), halo = options.edges === false ? {} : HALO;
  const nodes = new Map(data.nodes.filter(model.visible).map((n) => [n.id, n]));
  const links = data.links.filter((l) => nodes.has(l.source) && nodes.has(l.target) && !model.hidden.src.has(l.src || 'OPC'));
  const plan = model.plan;
  const factor = mapFactor(model);
  const scaled = ([x, y]: Point): Point => [x * factor, y * factor];
  const at = new Map([...nodes].map(([id, n]) => [id, scaled(model.position(n))]));
  /** What belongs to a station keeps its place beside it, however far apart the stations are drawn. */
  const near = (id: string, host: string, size: number, within: number) => {
    const [x, y] = model.position(nodes.get(id)!), [hx, hy] = model.position(nodes.get(host)!), [px, py] = at.get(host)!;
    if (distance([x, y], [hx, hy]) <= within) at.set(id, [px + (x - hx) * size, py + (y - hy) * size]);
  };
  const homeOf = new Map(data.sites.flatMap((s) => s.stations.map((k) => [k, s] as const))), unitsAt = unitsBySite(data.sites, links, nodes);
  /** The voltage levels of a station stand below each other, the highest on top, unless they were moved apart. */
  for (const site of plan ? [] : data.sites) {
    const [first, ...others] = site.stations.filter((id) => nodes.has(id)).sort((a, b) => (nodes.get(b)!.kv ?? 0) - (nodes.get(a)!.kv ?? 0));
    if (!others.length) continue;
    const [x, y] = at.get(first)!, from = model.shifted(nodes.get(first)!), own = model.position(nodes.get(first)!);
    let down = y;
    others.forEach((k, i) => {
      const by = model.shifted(nodes.get(k)!), was = model.position(nodes.get(k)!), [dx, dy] = [by[0] - from[0], by[1] - from[1]];
      if (distance([was[0] - by[0], was[1] - by[1]], [own[0] - from[0], own[1] - from[1]]) > 60) return;
      down += levelGap([first, ...others][i], others.slice(i), unitsAt.get(site.id) ?? []);
      at.set(k, [x + dx * 2.2, down + dy * 2.2]);
    });
  }
  const settled = new Set([...nodes].filter(([, n]) => !isSatellite(n) && n.kind !== 'Transformer 3W').map(([id]) => id)), waiting = [...settled];
  const around = new Map<string, string[]>();
  for (const l of links) for (const [a, b] of [[l.source, l.target], [l.target, l.source]]) around.set(a, [...around.get(a) ?? [], b]);
  for (const host of plan ? [] : waiting) for (const k of around.get(host) ?? []) if (!settled.has(k)) { settled.add(k); near(k, host, 1, 90); waiting.push(k); }
  const place = (id: string) => at.get(id)!, node = (id: string) => nodes.get(id)!;

  const degree = new Map<string, number>(), linksAt = new Map<string, NetLink[]>(), pairs = new Map<string, number>(), routes = new Map<string, Point[]>();
  for (const l of links) {
    for (const k of [l.source, l.target]) {
      degree.set(k, (degree.get(k) ?? 0) + 1);
      const there = linksAt.get(k); if (there) there.push(l); else linksAt.set(k, [l]);
    }
    const turned = l.source > l.target, pair = turned ? `${l.target}|${l.source}` : `${l.source}|${l.target}`, position = LINES.has(l.kind) ? 0 : pairs.get(pair) ?? 0;
    const [a, b] = [place(l.source), place(l.target)];
    const inner = model.innerOf(l);
    const drawn = plan?.routes.get(l.gid);
    routes.set(l.gid, drawn ? drawn : inner && !plan ? [a, ...inner.map(scaled), b] : turned ? beside(b, a, position).reverse() : beside(a, b, position));
    pairs.set(pair, position + 1);
  }
  const half = (id: string) => 9 + Math.min(12, 3 * Math.sqrt(degree.get(id) ?? 0));
  const isPlanned = (id: string) => !!node(id).site && levels.has(levelOf(node(id).kv) ?? -1);
  if (![...nodes.keys()].some(isPlanned)) {
    const there = [...new Set([...nodes.values()].filter((n) => n.site).map((n) => levelOf(n.kv)).filter(Boolean))].sort((a, b) => b! - a!);
    throw new Error(`No station of ${options.levels.join(' or ')} kV is shown, so nothing on the map could be planned. ${there.length
      ? `Voltage levels shown: ${there.join(', ')} kV. Add one of them to the planning levels.` : 'No station has a known voltage.'}`);
  }

  const bars = new Map<string, Bar>(), drawnUnits = new Map<string, DrawnUnit>();
  for (const [id, unit] of plan?.units ?? []) drawnUnits.set(id, unit);
  for (const [k, [x1, y1, x2, y2]] of plan?.bars ?? []) bars.set(k, { x: (x1 + x2) / 2, y: (y1 + y2) / 2, half: (x2 - x1) / 2, left: x1, right: x2 });
  for (const site of plan ? [] : data.sites) {
    const members = site.stations.filter((k) => nodes.has(k)).map((k): [string, Bar] => { const [x, y] = place(k), h = half(k); return [k, { x, y, half: h, left: x - h, right: x + h }]; });
    for (const [id, unit] of drawUnits(new Map(members), unitsAt.get(site.id) ?? [])) drawnUnits.set(id, unit);
    for (const [k, bar] of members) bars.set(k, bar);
  }
  /** Where the files have no course for a line, it is led around the stations it does not end at. */
  const estimated = new Set(links.filter((l) => model.isEstimated(l)).map((l) => l.gid));
  const others = new Detours(estimated.size ? [...nodes.values()].filter((n) => !isSatellite(n) && n.kind !== 'Transformer 3W').map((n) => {
    const [x, y] = place(n.id), b = bars.get(n.id);
    return { id: model.homeOf(n.id), x: b ? (b.left + b.right) / 2 : x, y, r: b ? Math.max(24, (b.right - b.left) / 2 + 8) : 14 };
  }) : []);
  const guess = (ids: string[], [a, b]: Point[], width = 0) => model.mode === 'geo' ? others.course(a, b, ids.map((k) => model.homeOf(k)), width) : [a, b];
  for (const l of links) if (estimated.has(l.gid)) {
    const turned = l.source > l.target, [from, to] = turned ? [l.target, l.source] : [l.source, l.target], points = guess([from, to], [place(from), place(to)]);
    routes.set(l.gid, turned ? [...points].reverse() : points);
  }
  const course = (l: NetLink): Values => estimated.has(l.gid) ? { 'data-course': 'estimated' } : {}, thick = (l: NetLink) => estimated.has(l.gid) ? 2 : 3;
  /** Where lines side by side leave a busbar, others that leave it on the same side do so beside them. */
  const taken = new Map<string, { from: number; to: number; down: boolean; slope: number }[]>();
  /**
   * A line never runs across the other busbars of its station, which would look like a connection: it leaves at the side.
   * Several lines side by side are ``width`` wide; the busbar grows as far as they need it.
   */
  const leaving = (k: string, next: Point, width = 0): Point[] => {
    const own = bars.get(k), site = homeOf.get(k);
    if (!own || !site) return [place(k)];
    const others = site.stations.flatMap((o) => o !== k && bars.has(o) ? [bars.get(o)!] : []), coils = (unitsAt.get(site.id) ?? []).flatMap((u) => drawnUnits.get(u.id)!.coils);
    const [dx, dy] = [next[0] - own.x, next[1] - own.y], x = (y: number) => own.x + dx * (y - own.y) / dy, ahead = (y: number) => dy !== 0 && (y - own.y) / dy > 0 && (y - own.y) / dy < 1, wide = width / 2;
    if (!others.some((b) => ahead(b.y) && x(b.y) > b.left - 4 - wide && x(b.y) < b.right + 4 + wide) && !coils.some((c) => ahead(c[1]) && Math.abs(x(c[1]) - c[0]) < COIL + 3 + wide)) {
      const slope = dx / (Math.abs(dy) || 1e-6), down = dy > 0, steep = Math.abs(dy) / (Math.hypot(dx, dy) || 1), there = [...(taken.get(k) ?? []).filter((t) => t.down === down),
        ...width ? coils.filter((c) => (c[1] > own.y) === down).map((c) => ({ from: c[0], to: c[0], slope: 0 })) : []];
      let from = own.x;
      const room = width ? wide / Math.max(0.7, steep) : 0;
      if (!width || steep > FLAT) for (const t of there.sort((p, q) => slope > 0 ? p.to - q.to : q.from - p.from)) if (from + room > t.from - 6 && from - room < t.to + 6) from = slope > t.slope ? t.to + 6 + room : t.from - 6 - room;
      if (width && steep > FLAT) {
        taken.set(k, [...taken.get(k) ?? [], { from: from - room, to: from + room, down, slope }]);
        own.left = Math.min(own.left, from - room - 4); own.right = Math.max(own.right, from + room + 4);
      } else if (from !== own.x) { own.left = Math.min(own.left, from - 4); own.right = Math.max(own.right, from + 4); }
      return [from === own.x ? place(k) : [from, own.y]];
    }
    const right = dx >= 0, out = right ? 1 : -1, all = [own, ...others], edge = right ? Math.max(...all.map((b) => b.right), ...coils.map((c) => c[0] + COIL)) + 7 : Math.min(...all.map((b) => b.left), ...coils.map((c) => c[0] - COIL)) - 7;
    const middle = edge + out * wide, start: Point[] = width ? [[middle, own.y]] : [[right ? own.right : own.left, own.y], [edge, own.y]], back = (y: number) => edge + (next[0] - edge) * (y - own.y) / dy;
    // where it would come back under another busbar it first runs down beside all of them
    const under = others.filter((b) => ahead(b.y) && (right ? back(b.y) < b.right + 4 : back(b.y) > b.left - 4)).map((b) => b.y);
    if (under.length) { const y = dy > 0 ? Math.max(...under) + 8 + wide : Math.min(...under) - 8 - wide; if (ahead(y)) start.push([middle, y]); }
    if (width) { if (right) own.right = middle + wide + 4; else own.left = middle - wide - 4; }
    return start;
  };
  /** What is left of a course outside the stations at its ends. */
  const outside = (points: Point[], ends: string[]) => {
    const within = ends.flatMap((k) => { const all = (homeOf.get(k)?.stations ?? []).flatMap((o) => bars.has(o) ? [bars.get(o)!] : []); return all.length > 1 ? [all] : []; });
    return points.filter(([x, y], i, all) => !i || i === all.length - 1 || !within.some((b) => x > Math.min(...b.map((o) => o.left)) - 8 && x < Math.max(...b.map((o) => o.right)) + 8
      && y > Math.min(...b.map((o) => o.y)) - 8 && y < Math.max(...b.map((o) => o.y)) + 8));
  };
  const beamed = new Map<string, { lanes: Lane[]; index: number }>(), byGid = new Map(links.map((l) => [l.gid, l])), shownNodes = new Map([...nodes].map(([id, n]) => [id, { node: n }]));
  const ways = plan ? [] : waysOf(links.map((l) => ({ gid: l.gid, source: l.source, target: l.target, name: l.name, line: LINES.has(l.kind) })), (id) => node(id).kind === 'Border node');
  for (const bundle of bundlesOf(ways.filter((w) => model.isFree(w, shownNodes)))) {
    const spacing = spacingOf(bundle, distance(place(bundle[0].a), place(bundle[0].b)), 14, 20), known = (l: NetLink) => model.innerOf(l)?.map(scaled) ?? null;
    for (const strand of strandsOf(bundle, (w) => courseOf(w, byGid, place, known), place, spacing, (ids, points) => guess(ids, points, (bundle.length - 1) / 2 * spacing))) {
      const { ways: own, base } = strand, { a, b } = own[0], width = (own.length - 1) * spacing;
      if (own.length < 2) continue;
      const clear = outside(base, [a, b]), inner = clear.slice(1, -1), start = leaving(a, clear[1], width), end = leaving(b, clear[clear.length - 2], width).reverse();
      const { routes: led, vias, lanes } = beam({ ...strand, base: [...start, ...inner, ...end] }, spacing, place, [bars.get(a) ?? null, bars.get(b) ?? null]);
      led.forEach((points, gid) => routes.set(gid, points));
      lanes.forEach((lane, index) => lane.way.parts.forEach((p) => beamed.set(p.gid, { lanes, index })));
      vias.forEach((p, id) => at.set(id, p));
    }
  }
  for (const l of plan ? [] : links) {
    if (beamed.has(l.gid) || drawnUnits.has(l.aid ?? l.gid)) continue;
    if (homeOf.get(l.source) && homeOf.get(l.source) === homeOf.get(l.target)) continue;
    const route = model.bends[model.mode][l.gid] ? routes.get(l.gid)! : outside(routes.get(l.gid)!, [l.source, l.target]), last = route.length - 1;
    routes.set(l.gid, [...leaving(l.source, route[1]), ...route.slice(1, last), ...leaving(l.target, route[last - 1]).reverse()]);
  }

  const used = new Map<string, number>(), tree = new Map<string, Map<string, Map<string, string[]>>>();
  const count = (id: string) => { const n = (used.get(id) ?? 0) + 1; used.set(id, n); return n; };
  const uid = (code: string) => figmaId(`equipment:${code}`);
  const object = (key: string) => { const n = count(key); return figmaId(n > 1 ? `${key}#${n - 1}` : key); };
  const layer = (name: string, inside: string | string[], values: Values = {}) => {
    const id = slug(name).replace(/^(?=\d)/, '_'), n = count(id);
    return tag('g', { id: n > 1 ? `${id}_${n}` : id, 'data-name': name, ...values }, inside);
  };
  const part = (kind: string, name: string, inside: string | string[]) => layer(name, inside, { 'data-part': kind });
  /** A part that is a single element is that element: a group around it only makes the file and the tree in Figma longer. */
  const single = (kind: string, element: string, name = '') => {
    const id = slug(name), n = name ? count(id) : 0;
    return element.replace(/^<[a-z]+/, `$&${name ? ` id="${n > 1 ? `${id}_${n}` : id}" data-name="${name}"` : ''} data-part="${kind}"`);
  };
  const about = (type: string, id: string, code: string | null, values: Values): Values => ({
    'data-type': type, 'data-id': id, ...(code ? { 'data-code': code } : { 'data-planning': 'none' }),
    ...Object.fromEntries(Object.entries(values).map(([k, v]) => [`data-${k}`, v])) });
  const group = (id: string, type: string, code: string | null, values: Values, inside: string | string[]) =>
    tag('g', { id: object(`equipment:${id}`), ...about(type, id, code, values) }, inside);
  const put = (category: string, tso: string, text: string, kind = '') => {
    const country = tso === BORDER ? tso : `Country_${slug(tso || 'None')}`;
    if (!tree.has(category)) tree.set(category, new Map());
    const countries = tree.get(category)!;
    if (!countries.has(country)) countries.set(country, new Map());
    const kinds = countries.get(country)!, there = kinds.get(kind);
    if (there) there.push(text); else kinds.set(kind, [text]);
  };
  const back = { connections: [] as string[], lines: [] as string[], stations: [] as string[] };
  const voltage = (level: number | null): Values => level ? { 'data-name': `.${level}kV`, 'data-part': 'voltage' } : {};
  const path = (points: Point[], stroke: string, width = 3, dash = '', values: Values = {}) => tag('path', { ...values,
    d: points.map(([x, y], i) => `${i ? 'L' : 'M'}${num(x)} ${num(y)}`).join(' '), fill: 'none', stroke, 'stroke-width': width, 'stroke-dasharray': dash });
  const bar = (id: string, level: number | null) => {
    const { left, right, y } = bars.get(id)!, [x1, y1, x2, y2] = plan?.bars.get(id) ?? [left, y, right, y];
    return tag('line', { x1, y1, x2, y2, stroke: levelColour(level), 'stroke-width': 8 });
  };
  const substation = (id: string, drawn: string) => single('substation', drawn, (degree.get(id) ?? 0) > 2 ? 'substation-large' : 'substation-small');

  const siteOf = new Map<string, Site>(), leader = new Map<string, string>();
  for (const site of data.sites) {
    const members = site.stations.filter((k) => nodes.has(k)), first = members.some(isPlanned) ? site.id : members.length ? node(members[0]).aid! : '';
    for (const k of members) leader.set(k, first && uid(first));
  }
  const carriedBy = new Map<string, string>(), levelAt = new Map<string, string>(), pending = [...leader.keys()];
  for (const k of pending) for (const l of linksAt.get(k) ?? []) {
    const other = l.source === k ? l.target : l.source;
    if (!isSatellite(node(other)) || carriedBy.has(other)) continue;
    carriedBy.set(other, leader.get(k) ?? carriedBy.get(k)!);
    levelAt.set(other, levelAt.get(k) ?? uid(node(k).aid!));
    pending.push(other);
  }
  const follows = (k: string, id: string): Values => { const to = leader.get(k) ?? carriedBy.get(k); return to && to !== uid(id) ? { 'moves-with': to, level: levelAt.get(k) } : {}; };
  const space = new Occupied(), stationNames = new Map<string, string>(), lineNames = new Map<string, string[]>();
  for (const [id, [x, y]] of at) { const b = bars.get(id), own = plan?.bars.get(id); space.take(own ? [own[0] - 4, own[1] - 4, own[2] + 4, own[3] + 4] : [b ? b.left : x - 9, y - 6, b ? b.right : x + 9, y + 6]); }
  for (const { coils } of drawnUnits.values()) for (const [x, y] of coils) space.take([x - COIL - 1, y - COIL - 1, x + COIL + 1, y + COIL + 1]);
  const frames = new Map<string, number[]>();
  for (const [id, box] of plan?.frames ?? []) frames.set(id, box);
  for (const site of plan ? [] : data.sites) {
    const members = site.stations.filter((k) => nodes.has(k));
    if (members.length < 2) continue;
    const all = members.map((k) => bars.get(k)!), coils = (unitsAt.get(site.id) ?? []).flatMap((u) => drawnUnits.get(u.id)!.coils), ys = all.map((b) => b.y);
    const box = [Math.min(...all.map((b) => b.left), ...coils.map((c) => c[0] - COIL)) - 7, Math.min(...ys) - 11, Math.max(...all.map((b) => b.right), ...coils.map((c) => c[0] + COIL)) + 7, Math.max(...ys) + 11];
    if (box[2] - box[0] <= 160 && box[3] - box[1] <= 200) frames.set(site.id, box);
  }
  const framed = new Occupied();
  for (const box of frames.values()) framed.take(box);
  if (options.stationNames) {
    const weight = (s: Site) => s.stations.reduce((sum, k) => sum + (degree.get(k) ?? 0), 0);
    for (const site of [...data.sites].sort((a, b) => weight(b) - weight(a))) {
      const members = site.stations.filter((k) => nodes.has(k));
      if (!members.length) continue;
      const own = plan?.names.get(site.id) ?? plan?.names.get(members[0]);
      if (own) {
        stationNames.set(site.id, tag('text', { x: own.x, y: own.y, 'text-anchor': own.anchor, 'font-size': 12, ...FONT, fill: INK, ...halo, 'data-for': members.some(isPlanned) ? uid(site.id) : '' }, escape(site.name)));
        continue;
      }
      const top = members.reduce((a, b) => (node(b).kv ?? 0) > (node(a).kv ?? 0) ? b : a), [cx, cy] = place(top);
      const [x1, y1, x2, y2] = frames.get(site.id) ?? [bars.get(top)!.left, cy - 5, bars.get(top)!.right, cy + 5], width = site.name.length * 7, middle = frames.has(site.id) ? (x1 + x2) / 2 : cx;
      for (const [x, y, anchor] of [[x2 + 2, cy + 4, 'start'], [x1 - 2, cy + 4, 'end'], [middle, y1 - 4, 'middle'], [middle, y2 + 13, 'middle'],
        [x2 + 2, y1 - 2, 'start'], [x2 + 2, y2 + 10, 'start'], [x1 - 2, y1 - 2, 'end'], [x1 - 2, y2 + 10, 'end']] as const) {
        const left = x - (anchor === 'start' ? 0 : anchor === 'end' ? width : width / 2), box = [left, y - 10, left + width, y + 3];
        if (!space.free(box)) continue;
        space.take(box);
        stationNames.set(site.id, tag('text', { x, y, 'text-anchor': anchor, 'font-size': 12, ...FONT, fill: INK, ...halo,
          'data-for': members.some(isPlanned) ? uid(site.id) : '' }, escape(site.name)));
        break;
      }
    }
  }
  for (const site of data.sites) {
    const members = site.stations.filter((k) => nodes.has(k)).sort((a, b) => (node(b).kv ?? 0) - (node(a).kv ?? 0));
    let top: { id: string; kv: number | null; tso: string; values: Values; bus: string } | null = null;
    for (const k of members) {
      siteOf.set(k, site);
      const n = node(k), level = levelOf(n.kv), facts = { ...isPlanned(k) ? {} : follows(k, n.aid!), name: k, kv: n.kv, tso: n.tso, station: site.name, source: n.src, mrid: n.station_id };
      if (!isPlanned(k)) {
        if (level) put(`Stations_${level}`, n.tso, group(n.aid!, 'Station', null, facts, substation(k, bar(k, level))));
        else back.stations.push(tag('g', about('Station', n.aid!, null, facts), bar(k, level)));
        continue;
      }
      const inside = bar(k, level), bus = group(n.aid!, 'SS', n.aid!, { voltage: level, kind: 'Busbar', alias: model.stations.get(n.aid!)?.mrid_opc,
        ...(top ? { parent: uid(site.id) } : {}), ...facts }, substation(k, inside));
      if (top) put(`Stations_${level}`, n.tso, bus);
      else top = { id: k, kv: n.kv, tso: n.tso, values: { uuid: site.mrid_cgmes, operator: site.tso, kind: 'Station', ...facts, name: site.name }, bus };
    }
    if (top) put(`Stations_${levelOf(top.kv)}`, top.tso, group(site.id, 'UA', site.id, top.values, top.bus));
  }

  const facts = (l: NetLink): Values => {
    const a: Asset | undefined = model.assets.get(l.aid ?? ''), opc = a?.sources.opc?.mRID ?? '', ids = ([] as string[]).concat(a?.sources.cgmes?.mRID ?? []);
    const cgmes = ids.length === 1 ? ids[0] : '';
    return { mrid: cgmes || opc, uuid: cgmes || opc, alias: cgmes && opc !== cgmes ? opc : '', name: l.name, tso: l.tso, source: l.src || 'OPC',
      status: a?.matching.status, station: `${l.source} | ${l.target}`, kind: l.kind };
  };
  const without = ({ uuid: _uuid, alias: _alias, ...rest }: Values) => rest;
  const lineLevel = (l: NetLink) => {
    const own = levelOf(l.kv), ends = [l.source, l.target];
    if (own && levels.has(own)) return own;
    const near = ends.filter((k) => !l.dc || isPlanned(k)).map((k) => levelOf(node(k).kv) ?? 0);
    return l.dc || !l.kv ? Math.max(0, ...near) || own : own;
  };
  const collect = (wanted: (l: NetLink) => boolean) => {
    const found = new Map<string, NetLink[]>();
    for (const l of links) if (wanted(l)) found.set(l.aid ?? l.gid, [...found.get(l.aid ?? l.gid) ?? [], l]);
    return found;
  };

  if (options.lineNames) for (const l of links) {
    if (!LINES.has(l.kind) && l.kind !== 'Transformer') continue;
    const unit = drawnUnits.get(l.aid ?? l.gid);
    if (unit) {
      const id = l.aid ?? l.gid, name = l.name, x = Math.max(...unit.coils.map((c) => c[0])) + COIL + 2, y = unit.coils.reduce((sum, c) => sum + c[1], 0) / unit.coils.length + 3, box = [x, y - 9, x + name.length * 5.6, y + 2];
      if (lineNames.has(id) || !space.free(box)) continue;
      space.take(box);
      lineNames.set(id, [tag('text', { x, y, 'font-size': 10, ...FONT, fill: '#625C53', ...halo }, escape(name))]);
      continue;
    }
    const width = l.name.length * 5.6, beam = beamed.get(l.gid);
    if (beam) {
      // the names of lines side by side stand outside of them, one half on each side
      const { lanes, index } = beam, { way } = lanes[index], ends = [lanes[0], lanes[lanes.length - 1]], outer = index < Math.floor(lanes.length / 2) ? ends : ends.reverse();
      if (way.parts[0].gid !== l.gid) continue;
      for (const [lane, share] of outer.flatMap((o) => [0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74].map((t) => [o, t] as const))) {
        const { at: [px, py], angle } = along(lane.route, share), side = Math.sign(lane.by), [nx, ny] = [-Math.sin(angle) * side, Math.cos(angle) * side], corner = (v: number) => Math.max(-1, Math.min(1, 4 * v));
        const x = px + nx * 6 + corner(nx) * width / 2, y = py + ny * 6 + corner(ny) * 5.5, box = [x - width / 2, y - 5.5, x + width / 2, y + 5.5];
        if (!space.free(box) || !framed.free(box)) continue;
        space.take(box);
        const anchor = corner(nx) === 1 ? 'start' : corner(nx) === -1 ? 'end' : 'middle', id = l.aid ?? l.gid;
        lineNames.set(id, [...lineNames.get(id) ?? [], tag('text', { x: anchor === 'middle' ? x : px + nx * 6, y: y + 3.5, 'text-anchor': anchor, 'font-size': 10, ...FONT, fill: '#625C53', ...halo }, escape(l.name))]);
        break;
      }
      continue;
    }
    for (const share of [0.5, 0.35, 0.65]) {
      const { at: [x, y] } = along(routes.get(l.gid)!, share), box = [x - width / 2, y - 14, x + width / 2, y - 3];
      if (!space.free(box)) continue;
      space.take(box);
      const id = l.aid ?? l.gid, there = lineNames.get(id) ?? [];
      lineNames.set(id, [...there, tag('text', { x, y: y - 5, 'text-anchor': 'middle', 'font-size': 10, ...FONT, fill: '#625C53', ...halo }, escape(l.name))]);
      break;
    }
  }
  const named = (id: string, planned: boolean, kind: 'label' | 'text') => {
    const texts = lineNames.get(id);
    if (!texts) return [];
    const own = planned ? texts.map((t) => t.replace('<text', `<text data-for="${uid(id)}"`)) : texts;
    return own.length === 1 ? [single(kind, own[0])] : [part(kind, kind === 'text' ? 'Text' : 'label', own)];
  };

  for (const l of links) if (ASSIGNED.has(l.kind) || l.kind === 'Station coupling' || LINES.has(l.kind) && l.how === DERIVED) {
    const device = [l.source, l.target].find((k) => isSatellite(node(k)));
    back.connections.push(tag('g', { ...about('Connection', `${l.gid}-connection`, null, { kv: l.kv, name: l.name, tso: l.tso, kind: l.kind }), 'data-with': device && uid(node(device).aid!) },
      path(routes.get(l.gid)!, '#8A949E', 1.5, l.kind === 'Station coupling' ? '6 4' : '')));
  }
  for (const [aid, ls] of collect((l) => LINES.has(l.kind) && l.how !== DERIVED)) {
    const l = ls[0], level = lineLevel(l), sea = ls.some((x) => x.subsea), values = { ...facts(l), kv: l.kv, ...sea ? { conductor: 'cable' } : {} }, dash = l.dc ? '12 5' : sea ? '8 5' : '', paint = levelColour(level);
    const end = (k: string) => isPlanned(k) ? node(k).aid! : null;
    let text: string;
    if (!level) {
      back.lines.push(tag('g', about(l.kind, aid, null, without(values)), ls.map((x) => path(routes.get(x.gid)!, paint, thick(x), dash, course(x)))));
      continue;
    }
    const drawn = (x: NetLink) => path(routes.get(x.gid)!, paint, thick(x), dash, { ...voltage(level), ...course(x) });
    if (!levels.has(level)) text = group(aid, l.kind, null, without(values), [...ls.map(drawn), ...(level === 52 ? [] : named(aid, false, 'label'))]);
    else {
      const circuit: Values = { voltage: level, operator: l.tso, ...values }, inside: string[] = [];
      if (ls.length === 1) {
        const ends = [l.source, l.target].sort((a, b) => +!end(a) - +!end(b));
        ends.forEach((k, i) => {
          if (end(k)) circuit[i ? 'to' : 'from'] = end(k);
          else if (['Multipod node', 'Border node'].includes(node(k).kind)) circuit.junction = [circuit.junction, node(k).aid].filter(Boolean).join(' ');
        });
        inside.push(drawn(l));
      } else {
        const joints = new Map<string, string>();
        ls.forEach((x, i) => {
          const sides = [x.source, x.target].map((k) => {
            if (end(k)) return end(k)!;
            if (!joints.has(k)) {
              const id = `${aid}-V${joints.size + 1}`, [cx, cy] = place(k);
              joints.set(k, id);
              inside.push(group(id, 'VS', id, { circuit: uid(aid), name: k, tso: l.tso }, tag('circle', { ...voltage(level), cx, cy, r: 8, fill: paint })));
            }
            return joints.get(k)!;
          });
          inside.push(group(`${aid}-${i + 1}`, 'SKZ', `${aid}/${i + 1}`, { circuit: uid(aid), ...x.subsea ? { conductor: 'cable' } : {}, name: x.name, kv: x.kv, tso: x.tso, from: sides[0], to: sides[1] }, drawn(x)));
        });
      }
      text = group(aid, 'SK', aid, circuit, [...inside, ...named(aid, true, 'label')]);
    }
    const owners = new Set(ls.flatMap((x) => [node(x.source).tso, node(x.target).tso]));
    put(`Lines_${level}`, l.kind === 'Tie line' || owners.size > 1 ? BORDER : l.tso, text);
  }

  for (const [aid, ls] of collect((l) => l.kind === 'Transformer')) {
    const l = ls[0], ends = [...new Set(ls.flatMap((x) => [x.source, x.target]))], star = ends.find((k) => node(k).kind === 'Transformer 3W');
    const sides = ends.filter((k) => k !== star).sort((a, b) => (node(b).kv ?? 0) - (node(a).kv ?? 0));
    if (!sides.length) continue;
    const paint = (k: string) => levelColour(levelOf(node(k).kv)), dash = l.added ? '4 3' : '', inside: string[] = [];
    let spots: Point[], r: number;
    const unit = drawnUnits.get(aid);
    if (unit) {
      const { ends: order } = unitsAt.get(homeOf.get(sides[0])!.id)!.find((u) => u.id === aid)!;
      r = COIL;
      spots = sides.map((k) => unit.coils[order.indexOf(k)]);
      sides.forEach((k) => inside.push(path(unit.leads[order.indexOf(k)], paint(k), 2.5, dash)));
    } else if (star || sides.length < 2) {
      const [cx, cy] = star ? place(star) : along(routes.get(l.gid)!, 0.5).at;
      r = 8;
      spots = ([[0, -6.5], [-6, 4.5], [6, 4.5]] as Point[]).slice(0, sides.length).map(([dx, dy]) => [cx + dx, cy + dy]);
      sides.forEach((k, i) => inside.push(path([place(k), toward(spots[i], place(k), r)], paint(k), 2, dash)));
    } else {
      const route = l.source === sides[0] ? routes.get(l.gid)! : [...routes.get(l.gid)!].reverse();
      const length = route.slice(1).reduce((s, p, i) => s + distance(route[i], p), 0), { at: middle, angle } = along(route, 0.5);
      let done = 0, split = 1;
      while (split < route.length - 1 && done + distance(route[split - 1], route[split]) < length / 2) { done += distance(route[split - 1], route[split]); split += 1; }
      r = Math.max(4, Math.min(9, length / 4));
      spots = [-1, 1].map((s): Point => [middle[0] + Math.cos(angle) * r * 0.7 * s, middle[1] + Math.sin(angle) * r * 0.7 * s]);
      inside.push(path([...route.slice(0, split), toward(spots[0], route[split - 1], r)], paint(sides[0]), 2, dash),
        path([toward(spots[1], route[split], r), ...route.slice(split)], paint(sides[1]), 2, dash));
    }
    sides.slice(0, spots.length).forEach((k, i) => inside.push(tag('circle', { cx: spots[i][0], cy: spots[i][1], r, fill: 'none', stroke: paint(k), 'stroke-width': 2.5, 'stroke-dasharray': dash })));
    const home = sides.find(isPlanned), values = { ...facts(l), kv: node(sides[0]).kv, added: l.added ? 'yes' : '' };
    const parts = [part('vectors', 'main vectors', inside), ...named(aid, !!home, 'text')];
    put(LARGE, l.tso, home ? group(aid, 'TR', aid, { parent: uid(siteOf.get(home)!.id), ...values }, parts) : group(aid, 'Transformer', null, without(values), parts), 'Transformers');
  }

  const symbolOf = (n: NetNode) => data.symbols[n.symbol ?? ''] ? n.symbol! : data.symbols[n.kind] ? n.kind : null;
  const drawnSymbols = new Set<string>();
  for (const [id, n] of nodes) {
    const symbol = n.site || n.kind === 'Transformer 3W' ? null : symbolOf(n);
    if (!symbol) continue;
    const drawing = n.kind === 'Multipod node' ? data.symbols[symbol].replace(INK, levelColour(podLevel(n, linksAt.get(id)))) : data.symbols[symbol];
    drawnSymbols.add(symbol);
    const [x, y] = place(id);
    put(LARGE, n.tso, group(n.aid!, symbol, null,
      { ...follows(id, n.aid!), name: id, kv: n.kv, tso: n.tso, source: n.src, mrid: n.uid, siting: n.siting ? String(n.siting.value) : '', station: n.station, virtual: n.virtual },
      single('vectors', tag('g', { transform: `translate(${num(x)} ${num(y)}) scale(0.9)` }, drawing), 'main vectors')), GROUPS[n.cat] ?? 'Generation');
  }

  for (const site of data.sites) {
    const text = stationNames.get(site.id), box = frames.get(site.id);
    if (!text && !box) continue;
    const members = site.stations.filter((k) => nodes.has(k)), owner = node(members[0]);
    put(FRAMES, owner.tso, tag('g', { id: object(`frame:${site.id}`), 'data-name': `Frame ${site.name}`, ...members.some(isPlanned) ? { 'data-for': uid(site.id) } : { 'data-moves-with': leader.get(members[0]) } }, [
      box ? single('box', tag('rect', { x: box[0], y: box[1], width: box[2] - box[0], height: box[3] - box[1], rx: 4, fill: 'none', stroke: '#C4B5A2', 'stroke-width': 1 }), 'box') : '',
      text ? single('text', text) : '']));
  }

  let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const points of [at.values(), ...routes.values()]) for (const [x, y] of points) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  x0 -= MARGINS[0]; x1 += MARGINS[1]; y0 -= MARGINS[2]; y1 += MARGINS[3];
  const width = Math.max(x1 - x0, 400), height = Math.max(y1 - y0, 300);
  const legend: string[] = [], [lx, ly] = [x0 + 14, y0 + 20];
  const entry = (sign: string, text: string) => legend.push(tag('g', { 'data-legend': text }, [tag('g', {}, sign), tag('text', { x: lx + 26, y: ly + legend.length * 17 + 4, 'font-size': 11, ...FONT, fill: INK }, escape(text))]));
  for (const level of [...new Set([...nodes.values()].filter((n) => n.site && n.kv).map((n) => levelOf(n.kv)!))].sort((a, b) => b - a)) {
    const y = ly + legend.length * 17;
    entry(tag('line', { x1: lx, y1: y, x2: lx + 18, y2: y, stroke: levelColour(level), 'stroke-width': 6 }), `${level} kV${levels.has(level) ? '' : ' (not planned)'}`);
  }
  if (estimated.size) {
    const y = ly + legend.length * 17;
    entry(tag('line', { x1: lx, y1: y, x2: lx + 18, y2: y, stroke: INK, 'stroke-width': 2 }), 'Course estimated, not in the files');
  }
  for (const symbol of [...drawnSymbols].sort()) {
    entry(tag('g', { transform: `translate(${num(lx + 9)} ${num(ly + legend.length * 17)}) scale(0.7)` }, data.symbols[symbol]), symbol);
  }

  const drawnLevels = [...new Set([...LEVELS, ...[...tree.keys()].map((name) => Number(/^(?:Lines|Stations)_(\d+)$/.exec(name)?.[1])).filter(Boolean)])].sort((a, b) => a - b);
  const category = (name: string, key: string) => layer(name, [...tree.get(name) ?? []].sort((a, b) => +(b[0] === BORDER) - +(a[0] === BORDER) || (a[0] < b[0] ? -1 : 1))
    .map(([country, kinds]) => layer(country, [...kinds].sort((a, b) => DEVICES.indexOf(a[0]) - DEVICES.indexOf(b[0]))
      .map(([kind, items]) => kind ? layer(kind, items) : items.join('')))), { 'data-layer': key });

  // a plan has no map behind it, only the grid it is drawn on
  let ground: string[] = plan ? [tag('path', { id: 'Grid', d: gridLines(x0 - width, y0 - height, 3 * width, 3 * height), fill: 'none', stroke: '#E8E6E1', 'stroke-width': 1.5 })] : [], scale = '';
  let projection = '';
  if (options.map && model.mode === 'geo' && data.map) {
    const said = data.map.projection;
    if (said) projection = [...said.slice(0, 5), said[5] * factor].join(' ');
    const list = (points: Point[]) => points.map((p) => scaled(p).map(num).join(',')).join(' ');
    ground = [
      tag('rect', { id: 'Sea', x: x0 - 3 * width, y: y0 - 3 * height, width: 7 * width, height: 7 * height, fill: '#DCEBF3' }),
      tag('g', { id: 'Land' }, data.map.land.map((ring) => tag('polygon', { points: list(ring), fill: '#EEF1EC' }))),
      tag('g', { id: 'Borders' }, data.map.borders.map((line) => tag('polyline', { points: list(line), fill: 'none', stroke: '#A9B4BE', 'stroke-width': 2 }))),
      tag('g', { id: 'CountryNames' }, data.map.labels.map(([name, x, y]) => tag('text', { x: x * factor, y: y * factor, 'text-anchor': 'middle', 'font-size': 28, ...FONT,
        'font-weight': '700', fill: '#C3CBC0' }, escape(name.toUpperCase())))),
      tag('g', { id: 'SeaNames' }, (data.map.seas ?? []).map(([name, x, y]) => tag('text', { x: x * factor, y: y * factor, 'text-anchor': 'middle', 'font-size': 28, ...FONT,
        fill: '#7BA3B9' }, escape(name))))];
  }
  if (model.mode === 'geo' && data.scale) {
    const perKm = data.scale * factor, km = niceLength(width / perKm / 6), [sx, sy] = [x0 + 20, y1 - 20];
    scale = tag('g', { id: 'Scale' }, [path([[sx, sy - 6], [sx, sy], [sx + km * perKm, sy], [sx + km * perKm, sy - 6]], INK, 2),
      tag('text', { x: sx + km * perKm + 8, y: sy + 2, 'font-size': 12, ...FONT, fill: INK }, `${km} km`)]);
  }
  return '<?xml version="1.0" encoding="UTF-8"?>\n' + tag('svg', { xmlns: 'http://www.w3.org/2000/svg', viewBox: [x0, y0, width, height].map(num).join(' '),
    width, height, 'data-schema': 'gridplanner-svg/1', 'data-layout': plan ? 'single-line' : '', 'data-projection': projection, 'data-line-width': 3, ...(plan ? { 'data-grid': PITCH } : {}), 'data-planning-levels': [...levels].sort((a, b) => b - a).join(' ') }, [
    tag('title', {}, escape(`Network map – ${data.meta.tsos.join(', ')}`)),
    tag('rect', { id: 'background', x: x0, y: y0, width, height, fill: '#FFFFFF' }),
    tag('g', { id: 'Network-Map-1-SVG', 'data-name': 'Network-Map-1-SVG' }, [
      layer('Boundaries', ground), layer(LOOSE, [...back.connections, ...back.lines, ...back.stations]),
      ...drawnLevels.map((v) => category(`Lines_${v}`, `lines-${v}`)), ...drawnLevels.map((v) => category(`Stations_${v}`, `stations-${v}`)),
      category(FRAMES, 'station-frames'), category(LARGE, 'large-equipment'), layer('Transformers', ''),
      layer('Legend', options.edges === false ? scale : [...legend, scale])])]);
}

/** 1, 2 or 5 times a power of ten, not more than the length given. */
export function niceLength(km: number): number {
  const base = 10 ** Math.floor(Math.log10(km));
  return Number(([5, 2, 1].find((s) => s * base <= km * 1.000001)! * base).toPrecision(1));
}

export const hiddenSatellites = (n: NetNode, zoom: number) => isSatellite(n) && zoom * 30 < 14;
