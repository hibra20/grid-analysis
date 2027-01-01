import { ASSIGNED, catColour, distance, kvClass, type Model } from './model';
import type { Box } from '../map/viewbox';
import type { Point } from './types';

/** Screen pixels per unit of the network, and where its origin is on the screen. */
export interface Zoom { k: number; x: number; y: number }
export const MARGINS = [190, 130, 60, 60]; // left, right, above and below the network on the planning map
export interface Colours { paper: string; sea?: string; land: string; border: string }
export interface Morph {
  nodes: { a: Point; b: Point; bar: [number, number, number, number] | undefined; colour: string; site: boolean }[];
  links: { a: Point[]; b: Point[]; colour: string }[];
  geo: Point[]; plan: Point[]; // where everything is in the two views
}
/** The network on its way as it is seen on one screen; the pairs are for the map and for the plan. */
export interface Picture { way: Morph; zoom: [Zoom, Zoom]; lines: [number, number]; size: { w: number; h: number }; ratio: number; ground: ReturnType<typeof groundOf>; colours: Colours }

/** How far along a line each of its points is, from 0 to 1. */
function shares(route: Point[]): number[] {
  let sum = 0;
  const far = route.map((p, i) => sum += i ? distance(route[i - 1], p) : 0);
  return far.map((d, i) => i === route.length - 1 ? 1 : sum ? d / sum : 0);
}

/** Two courses with the same number of points, so that they can be blended; both keep all their corners. */
export function matched(a: Point[], b: Point[]): [Point[], Point[]] {
  const [sa, sb] = [shares(a), shares(b)], all = [...new Set([...sa, ...sb])].sort((x, y) => x - y);
  const at = (route: Point[], own: number[]) => {
    let i = 1;
    return all.map((share): Point => {
      while (i < route.length - 1 && own[i] < share) i++;
      const p = route[i - 1], q = route[i], part = own[i] - own[i - 1], t = part ? Math.min(1, (share - own[i - 1]) / part) : 0;
      return share === own[i] ? q : [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t];
    });
  };
  return [at(a, sa), at(b, sb)];
}

/** What travels between the geographic map and the arranged single-line plan. */
export function morphOf(model: Model): Morph {
  const { data } = model, map = model.in('geo'), plan = model.in('schematic').plan!;
  const view = map.view(), routes = new Map(view.links.map((x) => [x.link.gid, map.route(x)]));
  const place = new Map(data.nodes.map((n) => [n.id, view.nodes.get(map.viewId(n.id))?.at ?? [n.x, n.y] as Point]));
  const shown = (id: string) => model.visible(model.byId.get(id)!);
  return {
    nodes: data.nodes.filter(model.visible).map((n) => ({ a: place.get(n.id)!, b: plan.at.get(n.id)!, bar: plan.bars.get(n.id), colour: catColour(n.cat), site: !!n.site })),
    links: data.links.filter((l) => shown(l.source) && shown(l.target)).map((l) => {
      const [a, b] = matched(routes.get(l.gid) ?? [place.get(l.source)!, place.get(l.target)!], plan.routes.get(l.gid) ?? [plan.at.get(l.source)!, plan.at.get(l.target)!]);
      return { a, b, colour: ASSIGNED.has(l.kind) ? '#8a949e' : catColour(kvClass(l.kv ?? model.byId.get(l.source)!.kv)) };
    }),
    geo: [...place.values()], plan: [...plan.at.values()],
  };
}

/** What the planning map of one of the two views shows at first: the network with its margins. */
export function boxOf({ nodes, links }: Morph, end: 'a' | 'b', factor: number): Box {
  let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
  const add = ([x, y]: Point) => { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); };
  nodes.forEach((n) => add(n[end])); links.forEach((l) => l[end].forEach(add));
  const [left, right, up, down] = MARGINS;
  return { x: x0 * factor - left, y: y0 * factor - up, w: Math.max((x1 - x0) * factor + left + right, 400), h: Math.max((y1 - y0) * factor + up + down, 300) };
}

/** Land and borders behind the geographic map. */
export function groundOf(model: Model): { land: Path2D; borders: Path2D } | null {
  const { map } = model.data;
  if (!map) return null;
  const land = new Path2D(), borders = new Path2D();
  const add = (path: Path2D, points: Point[]) => points.forEach(([x, y], i) => i ? path.lineTo(x, y) : path.moveTo(x, y));
  map.land.forEach((ring) => { add(land, ring); land.closePath(); });
  map.borders.forEach((line) => add(borders, line));
  return { land, borders };
}

/** Every station on its way from its place on the map (t = 0) to its busbar in the plan (t = 1). */
export function paintMorph(c: CanvasRenderingContext2D, { way: { nodes, links }, zoom: [za, zb], lines, size: { w, h }, ratio, ground, colours }: Picture, t: number) {
  const mix = (a: Point, b: Point): Point => [(a[0] * za.k + za.x) * (1 - t) + (b[0] * zb.k + zb.x) * t, (a[1] * za.k + za.y) * (1 - t) + (b[1] * zb.k + zb.y) * t];
  c.setTransform(ratio, 0, 0, ratio, 0, 0);
  c.globalAlpha = 1; c.fillStyle = colours.paper; c.fillRect(0, 0, w, h);
  if (ground) {
    c.globalAlpha = 1 - t;
    if (colours.sea) { c.fillStyle = colours.sea; c.fillRect(0, 0, w, h); }
    c.setTransform(ratio * za.k, 0, 0, ratio * za.k, ratio * za.x, ratio * za.y);
    c.fillStyle = colours.land; c.fill(ground.land);
    c.strokeStyle = colours.border; c.lineWidth = 1.2 / za.k; c.stroke(ground.borders);
    c.setTransform(ratio, 0, 0, ratio, 0, 0);
    c.globalAlpha = 1;
  }
  c.lineWidth = lines[0] * (1 - t) + lines[1] * t; c.lineJoin = 'round'; c.setLineDash([]);
  for (const l of links) {
    c.beginPath(); c.strokeStyle = l.colour;
    l.a.forEach((p, i) => { const [x, y] = mix(p, l.b[i]); if (i) c.lineTo(x, y); else c.moveTo(x, y); });
    c.stroke();
  }
  for (const n of nodes) {
    const [x, y] = mix(n.a, n.b), r = n.site ? 6 : 3;
    const bw = n.bar ? Math.max(3, (n.bar[2] - n.bar[0]) * zb.k) : 2 * r, bh = n.bar ? Math.max(3, (n.bar[3] - n.bar[1]) * zb.k) : 2 * r;
    const wide = 2 * r * (1 - t) + bw * t, high = 2 * r * (1 - t) + bh * t;
    c.beginPath(); c.roundRect(x - wide / 2, y - high / 2, wide, high, Math.min(wide, high) / 2 * (1 - t) + 1);
    c.fillStyle = n.colour; c.fill();
  }
}
