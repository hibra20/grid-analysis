import type { NetLink, NetNode, Point, Site } from './types';

export const COIL = 6, GAP = 46, NEAR = 26, COLUMN = 18;
export interface Bar { x: number; y: number; half: number; left: number; right: number }
export interface Unit { id: string; ends: string[] } // the busbars it joins, highest voltage first
export interface DrawnUnit { coils: Point[]; leads: [Point, Point][] } // one of each for every winding, in the order of its ends

/** How far the voltage levels of a station stand apart, so that a transformer with a line on each side fits between them. */
export const levelGap = (upper: string, lower: string[], units: Unit[]) => units.some((u) => u.ends.includes(upper) && u.ends.some((e) => lower.includes(e))) ? GAP : NEAR;

/** The transformers whose windings all end at the same station, by station. */
export function unitsBySite(sites: Site[], links: NetLink[], nodes: Map<string, NetNode>): Map<string, Unit[]> {
  const home = new Map(sites.flatMap((s) => s.stations.map((k) => [k, s.id] as const))), windings = new Map<string, Set<string>>(), found = new Map<string, Unit[]>();
  for (const l of links) if (l.kind === 'Transformer') { const id = l.aid ?? l.gid; windings.set(id, new Set([...windings.get(id) ?? [], l.source, l.target])); }
  for (const [id, all] of windings) {
    const ends = [...all].filter((k) => nodes.get(k)!.kind !== 'Transformer 3W').sort((a, b) => (nodes.get(b)!.kv ?? 0) - (nodes.get(a)!.kv ?? 0)), site = home.get(ends[0]);
    if (site && ends.length > 1 && ends.length < 4 && ends.every((k) => home.get(k) === site)) found.set(site, [...found.get(site) ?? [], { id, ends }]);
  }
  return found;
}

const touch = (coil: Point, toward: Point): Point => {
  const length = Math.hypot(toward[0] - coil[0], toward[1] - coil[1]) || 1;
  return [coil[0] + (toward[0] - coil[0]) * COIL / length, coil[1] + (toward[1] - coil[1]) * COIL / length];
};

/**
 * Transformers of one station between its busbars: straight from busbar to busbar, side by side, with a line of its own
 * on every side. Busbars grow as far as the transformers need them.
 */
export function drawUnits(bars: Map<string, Bar>, units: Unit[]): Map<string, DrawnUnit> {
  const found = new Map<string, DrawnUnit>(), order = [...bars.entries()].sort((a, b) => a[1].y - b[1].y), between = new Map<string, Unit[]>();
  const place = (id: string) => order.findIndex(([k]) => k === id), reach = (bar: Bar, x: number) => { bar.left = Math.min(bar.left, x - 5); bar.right = Math.max(bar.right, x + 5); };
  const lead = (coil: Point, id: string, x = coil[0]): [Point, Point] => {
    const bar = bars.get(id)!, to: Point = [Math.max(bar.left, Math.min(bar.right, x)), bar.y];
    return [to, touch(coil, to)];
  };
  const middle = (a: string, b: string) => (bars.get(a)!.y + bars.get(b)!.y) / 2;
  const next = (u: Unit) => { const at = u.ends.map(place).sort((a, b) => a - b); return at[at.length - 1] - at[0] === at.length - 1; };
  const two = units.filter((u) => u.ends.length === 2), three = units.filter((u) => u.ends.length === 3);

  for (const u of two.filter(next)) { const key = [...u.ends].sort((a, b) => place(a) - place(b)).join('\n'); between.set(key, [...between.get(key) ?? [], u]); }
  for (const [key, list] of between) for (const id of key.split('\n')) reachBoth(bars.get(id)!, ((list.length - 1) / 2) * COLUMN);
  function reachBoth(bar: Bar, x: number) { reach(bar, bar.x - x); reach(bar, bar.x + x); }
  const pair = (u: Unit, x: number) => {
    const [a, b] = u.ends, way = bars.get(b)!.y < bars.get(a)!.y ? -1 : 1, y = middle(a, b);
    for (const id of u.ends) reach(bars.get(id)!, x);
    const coils: Point[] = [[x, y - 0.7 * COIL * way], [x, y + 0.7 * COIL * way]];
    found.set(u.id, { coils, leads: coils.map((c, i) => lead(c, u.ends[i])) });
  };
  for (const [key, list] of between) {
    const [a, b] = key.split('\n').map((id) => bars.get(id)!), x = Math.abs(a.x - b.x) > a.half + b.half ? null : (a.x + b.x) / 2;
    list.forEach((u, i) => pair(u, (x ?? (a.x + b.x) / 2) + (i - (list.length - 1) / 2) * COLUMN));
  }

  const outside = (ends: string[]) => { const at = ends.map(place), inner = order.slice(Math.min(...at) + 1, Math.max(...at)).map(([, bar]) => bar); return { right: Math.max(...inner.map((b) => b.right)), left: Math.min(...inner.map((b) => b.left)) }; };
  three.forEach((u, i) => {
    const [a, b, c] = [...u.ends].sort((p, q) => place(p) - place(q)), side = i % 2 ? -1 : 1, bar = bars.get(b)!;
    const inner = i < 2 ? (side > 0 ? bar.right : bar.left) - side * 3 : bar.x + side * Math.ceil((i - 1) / 2) * COLUMN;
    const x = inner + side * COIL, y = middle(a, b), at: Record<string, Point> = { [a]: [x, y - 5.5], [b]: [inner, y + 4.5], [c]: [x + side * COIL, y + 4.5] };
    reach(bars.get(a)!, x); reach(bars.get(c)!, x + side * COIL);
    found.set(u.id, { coils: u.ends.map((id) => at[id]), leads: u.ends.map((id) => lead(at[id], id)) });
  });
  /** The lead of one transformer never runs across a busbar it is not connected to. */
  const across = (u: Unit, x: number) => {
    const span = (ends: string[]) => ends.map((id) => bars.get(id)!.y).sort((a, b) => a - b), [top, bottom] = span(u.ends);
    let hits = [...bars.values()].filter((b) => b.y > top && b.y < bottom && x > b.left - 4 && x < b.right + 4).length;
    for (const [id, { coils }] of found) for (const end of u.ends) {
      const { y } = bars.get(end)!, other = units.find((o) => o.id === id)!, [a, b] = span(other.ends), far = Math.max(...coils.map((c) => c[0] * Math.sign(x))) * Math.sign(x);
      if (y > a && y < b && !other.ends.includes(end) && Math.sign(far - bars.get(end)!.x) === Math.sign(x - bars.get(end)!.x) && Math.abs(far) < Math.abs(x)) hits += 1;
    }
    return hits;
  };
  const wide = two.filter((u) => !next(u));
  wide.forEach((u, i) => {
    const { right, left } = outside(u.ends), taken = three.length ? 2 * COLUMN : 0, choices = [right + 13 + taken + i * COLUMN, left - 13 - taken - i * COLUMN];
    pair(u, i && across(u, choices[1]) < across(u, choices[0]) ? choices[1] : choices[0]);
  });
  return found;
}
