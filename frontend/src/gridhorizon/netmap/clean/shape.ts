import { COIL, drawUnits, type Bar, type DrawnUnit, type Unit } from '../station';
import type { Point } from '../types';
import type { Cell } from './place';

/** Distance of two neighbouring tracks in map units. Everything in a clean plan lies on this grid. */
export const PITCH = 24;
/** East, then clockwise in steps of 45 degrees; y points down. */
export const WAYS: Cell[] = [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];

export interface Device { id: string; gid: string; next: Device[] }
export interface Need { up: number; down: number }
export interface Level { id: string; need: Need; devices: Device[] }
/** A station in its own coordinates, in tracks; only its transformers are in map units. */
export interface Shape {
  bars: Record<string, [number, number, number, number]>; ports: Record<string, [number, number, number, number][]>; // x, y, way, extra cost
  units: Record<string, DrawnUnit>; devices: Record<string, Cell>; stubs: Record<string, Cell[]>; solid: [number, number, number, number][];
  box: [number, number, number, number];
}

const UP = 6, DOWN = 2, EAST = 0, WEST = 4;

export function pointShape(id: string): Shape {
  return { bars: {}, ports: { [id]: WAYS.map((_, way) => [0, 0, way, 0]) }, units: {}, devices: { [id]: [0, 0] }, stubs: {}, solid: [[0, 0, 0, 0]], box: [0, 0, 0, 0] };
}

/** Columns for so many lines side by side, with a free track between them. */
const roomy = (n: number) => Math.max(0, 2 * n - 1);
const columnsOf = (d: Device): number => Math.max(2, d.next.reduce((sum, n) => sum + columnsOf(n), 0));

/** A device hangs on a short line of its own; what hangs on it again is one step further out. */
function hang(shape: Shape, d: Device, x: number, y: number, way: 1 | -1, from: Cell) {
  shape.devices[d.id] = [x, y];
  shape.stubs[d.gid] = from[0] === x ? [from, [x, y]] : [from, [from[0], from[1] + way], ...chamfer(from[0], x, from[1] + way, way), [x, y]];
  shape.solid.push([x, y, x, y]);
  let at = x;
  for (const n of d.next) { hang(shape, n, at, y + 4 * way, way, [x, y]); at += columnsOf(n); }
}
const chamfer = (from: number, to: number, y: number, way: 1 | -1): Cell[] => { const s = Math.sign(to - from); return [[from + s, y + way], [to - s, y + way], [to, y + 2 * way]]; };
const depth = (d: Device): number => 2 + Math.max(0, ...d.next.map((n) => 2 + depth(n)));

function single(level: Level): Shape {
  const { id, need, devices } = level, below = need.down <= need.up, wide = devices.reduce((sum, d) => sum + columnsOf(d), 0);
  const free = Math.max(1, roomy(below ? need.down : need.up)) + (devices.length ? 1 : 0), side = (below ? need.down : need.up) || devices.length > 1 ? free + wide : wide;
  const size = Math.max(3, roomy(need.up), roomy(need.down), side) | 1, left = -(size - 1) / 2, right = -left;
  const shape: Shape = { bars: { [id]: [left, 0, right, 0] }, ports: { [id]: [] }, units: {}, devices: {}, stubs: {}, solid: [[left, 0, right, 0]], box: [left, 0, right, 0] };
  const used = new Set<number>(), way = below ? 1 : -1;
  let [a, b] = [left, right];
  devices.forEach((d, i) => {
    const columns = columnsOf(d), x = i % 2 && devices.length > 1 ? b - columns + 1 + (d.next.length ? 0 : 1) : a;
    if (i % 2) b -= columns; else a += columns;
    used.add(x); hang(shape, d, x, 2 * way, way, [x, 0]);
  });
  for (let x = left; x <= right; x++) for (const go of [UP, DOWN]) if (!(used.has(x) && go === (below ? DOWN : UP))) shape.ports[id].push([x, 0, go, Math.abs(x) * 0.15]);
  shape.ports[id].push([right, 0, EAST, 3], [left, 0, WEST, 3]);
  if (devices.length) { const far = Math.max(...devices.map(depth)); if (below) shape.box[3] = far; else shape.box[1] = -far; }
  return shape;
}

const turned = (shape: Shape): Shape => {
  const cell = ([x, y]: Cell): Cell => [y, x], box = ([a, b, c, d]: [number, number, number, number]): [number, number, number, number] => [b, a, d, c];
  const each = <T, R>(o: Record<string, T>, f: (v: T) => R) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, f(v)]));
  return { bars: each(shape.bars, box), ports: each(shape.ports, (all) => all.map(([x, y, way, cost]) => [y, x, (10 - way) % 8, cost])), units: shape.units,
    devices: each(shape.devices, cell), stubs: each(shape.stubs, (p) => p.map(cell)), solid: shape.solid.map(box), box: box(shape.box) };
};

/**
 * Busbars below each other, the transformers straight between them. A line of an inner side leaves on a piece of busbar
 * that is longer than the busbars it has to pass: upwards on the left, downwards on the right.
 */
function stacked(levels: Level[], units: Unit[]): Shape {
  const rows = [0]; for (let i = 1; i < levels.length; i++) rows.push(rows[i - 1] + 2);
  const middle = Math.round(rows[rows.length - 1] / 2), last = levels.length - 1;
  const bars = new Map(levels.map((l, i): [string, Bar] => [l.id, { x: 0, y: (rows[i] - middle) * PITCH, half: 9, left: -9, right: 9 }])), drawn = drawUnits(bars, units), coils = [...drawn.values()].flatMap((u) => u.coils);
  const shape: Shape = { bars: {}, ports: {}, units: Object.fromEntries(drawn), devices: {}, stubs: {}, solid: [], box: [0, 0, 0, 0] };
  const all = [...bars.values()], cl = Math.floor(Math.min(...all.map((b) => b.left), ...coils.map((c) => c[0] - COIL)) / PITCH), cr = Math.ceil(Math.max(...all.map((b) => b.right), ...coils.map((c) => c[0] + COIL)) / PITCH);
  const oneSide = units.some((u) => u.ends.length > 2 || Math.abs(levels.findIndex((l) => l.id === u.ends[0]) - levels.findIndex((l) => l.id === u.ends[1])) > 1);
  const spans = levels.map((l) => { const b = bars.get(l.id)!; return [Math.floor((b.left + 7) / PITCH), Math.ceil((b.right - 7) / PITCH)]; });
  const needs = levels.map((l, i) => i && i < last && oneSide ? { up: l.need.up + l.need.down, down: 0 } : l.need), wide = (l: Level) => l.devices.reduce((sum, d) => sum + columnsOf(d), 0);
  const port = (i: number, x: number, way: number, cost = 0) => shape.ports[levels[i].id].push([x, rows[i] - middle, way, cost]);
  levels.forEach((l) => { shape.ports[l.id] = []; });
  let edge = Math.min(cl, spans[0][0]);
  for (let i = 1; i <= last; i++) {
    const own = i < last ? wide(levels[i]) : 0, columns = roomy(needs[i].up) + (needs[i].up && own ? 1 : 0) + own;
    if (!columns) continue;
    let x = edge - 1 - columns;
    spans[i][0] = x;
    for (const d of i < last ? levels[i].devices : []) { hang(shape, d, x, rows[i] - middle - 2, -1, [x, rows[i] - middle]); x += columnsOf(d); }
    for (let k = 0; k < needs[i].up; k++) port(i, x + 2 * k, UP);
    edge = spans[i][0];
  }
  edge = Math.max(cr, spans[last][1]);
  for (let i = last - 1; i >= 0; i--) {
    if (!needs[i].down) continue;
    for (let k = 0; k < needs[i].down; k++) port(i, edge + 2 + 2 * k, DOWN);
    edge = spans[i][1] = edge + 1 + roomy(needs[i].down);
  }
  for (const [i, way, more] of [[0, UP, needs[0].up], [last, DOWN, needs[last].down]] as const) {
    const own = levels[i].devices, size = roomy(more) + wide(levels[i]) + (own.length && more ? 1 : 0), span = spans[i];
    if (i) span[0] = Math.min(span[0], span[1] - size + 1); else span[1] = Math.max(span[1], span[0] + size - 1);
    const used = new Set<number>();
    let [a, b] = span;
    own.forEach((d, n) => { const c = columnsOf(d), x = n % 2 ? b - c + 1 + (d.next.length ? 0 : 1) : a, s = way === UP ? -1 : 1; if (n % 2) b -= c; else a += c; used.add(x); hang(shape, d, x, rows[i] - middle + 2 * s, s, [x, rows[i] - middle]); });
    for (let x = span[0]; x <= span[1]; x++) if (!used.has(x)) port(i, x, way, Math.abs(x - (span[0] + span[1]) / 2) * 0.1);
  }
  levels.forEach((l, i) => {
    const y = rows[i] - middle, [a, b] = spans[i];
    shape.bars[l.id] = [a, y, b, y]; shape.solid.push([a, y, b, y]);
    port(i, b, EAST, 3); port(i, a, WEST, 3);
  });
  shape.solid.push([cl, rows[0] - middle, cr, rows[last] - middle]);
  const cells = [...shape.solid];
  shape.box = [Math.min(...cells.map((c) => c[0])), Math.min(...cells.map((c) => c[1])), Math.max(...cells.map((c) => c[2])), Math.max(...cells.map((c) => c[3]))];
  return shape;
}

export function stationShape(levels: Level[], units: Unit[], upright: boolean): Shape {
  return levels.length === 1 ? upright ? turned(single(levels[0])) : single(levels[0]) : stacked(levels, units);
}

export const toMap = ([x, y]: Cell): Point => [x * PITCH, y * PITCH];
