export type Cell = [number, number];
export interface Spot { x: number; y: number }
export interface Edge { a: number; b: number; weight: number }

const CROSSING = 6, OVER = 9, SKEW = 1.4, STRAIGHT = 1.6, TURNED = 1.1, DRIFT = 0.05, NEAR = 0.62;

const key = (c: number, r: number) => (c + 5000) * 10007 + r + 5000;
const side = (ax: number, ay: number, bx: number, by: number, px: number, py: number) => Math.sign((bx - ax) * (py - ay) - (by - ay) * (px - ax));

function away(px: number, py: number, ax: number, ay: number, bx: number, by: number): number {
  const dx = bx - ax, dy = by - ay, t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(px - ax - t * dx, py - ay - t * dy);
}

/**
 * One connected network on a grid of cells, one station each. It starts from where the stations are and then improves:
 * few crossings, short lines that run level, upright or at 45 degrees, straight through stations with two lines, and
 * north stays north.
 */
export function* place(spots: Spot[], edges: Edge[], passes: number): Generator<number, Cell[]> {
  const count = spots.length;
  if (count === 1) return [[0, 0]];
  const near = spots.map((p, i) => { let best = Infinity; for (let j = 0; j < count; j++) if (j !== i) { const d = Math.hypot(p.x - spots[j].x, p.y - spots[j].y); if (d < best && d > 1e-6) best = d; } return best; }).filter(Number.isFinite).sort((a, b) => a - b);
  const size = (near[near.length >> 1] || 1) * 1.05, [ox, oy] = [Math.min(...bounds(spots, 'x')), Math.min(...bounds(spots, 'y'))];
  const wish = spots.map((p): Cell => [(p.x - ox) / size, (p.y - oy) / size]);
  const at: Cell[] = new Array(count), taken = new Map<number, number>(), around: number[][] = spots.map(() => []);
  edges.forEach((e, i) => { around[e.a].push(i); around[e.b].push(i); });
  for (const i of [...spots.keys()].sort((a, b) => around[b].length - around[a].length || a - b)) {
    const [wc, wr] = wish[i];
    let best: Cell | null = null, least = Infinity;
    for (let ring = 0; ring < 400 && (!best || ring <= least + 1); ring++) for (let dc = -ring; dc <= ring; dc++) for (let dr = -ring; dr <= ring; dr++) {
      if (Math.max(Math.abs(dc), Math.abs(dr)) !== ring) continue;
      const c = Math.round(wc) + dc, r = Math.round(wr) + dr, d = Math.hypot(c - wc, r - wr);
      if (d < least && !taken.has(key(c, r))) { least = d; best = [c, r]; }
    }
    at[i] = best!; taken.set(key(...best!), i);
  }

  const buckets = new Map<number, number[]>(), covered: number[][] = edges.map(() => []);
  const cells = (e: Edge) => {
    const [ac, ar] = at[e.a], [bc, br] = at[e.b], steps = Math.max(Math.abs(bc - ac), Math.abs(br - ar)) * 2 || 1, found = new Set<number>();
    for (let i = 0; i <= steps; i++) { const c = ac + (bc - ac) * i / steps, r = ar + (br - ar) * i / steps; for (const x of [Math.floor(c), Math.ceil(c)]) for (const y of [Math.floor(r), Math.ceil(r)]) found.add(key(x, y)); }
    return [...found];
  };
  const enter = (i: number) => { covered[i] = cells(edges[i]); for (const k of covered[i]) { const there = buckets.get(k); if (there) there.push(i); else buckets.set(k, [i]); } };
  const leave = (i: number) => { for (const k of covered[i]) { const there = buckets.get(k)!; there.splice(there.indexOf(i), 1); } };
  edges.forEach((_, i) => enter(i));

  const stamp = new Int32Array(edges.length);
  let mark = 0;
  const lineCost = (i: number) => {
    const { a, b, weight } = edges[i], [ac, ar] = at[a], [bc, br] = at[b], dx = Math.abs(bc - ac), dy = Math.abs(br - ar), long = Math.max(dx, dy), short = Math.min(dx, dy);
    let cost = weight * (long + 0.42 * short + SKEW * Math.min(1, short, long - short));
    const wx = wish[b][0] - wish[a][0], wy = wish[b][1] - wish[a][1], was = Math.hypot(wx, wy), now = Math.hypot(bc - ac, br - ar);
    if (was > 0.3) cost += TURNED * (1 - (wx * (bc - ac) + wy * (br - ar)) / (was * now));
    mark += 1; stamp[i] = mark;
    for (const k of covered[i]) {
      const v = taken.get(k);
      if (v !== undefined && v !== a && v !== b && away(at[v][0], at[v][1], ac, ar, bc, br) < NEAR) cost += OVER;
      for (const j of buckets.get(k) ?? []) {
        if (stamp[j] === mark) continue;
        stamp[j] = mark;
        const { a: c, b: d } = edges[j];
        if (c === a || c === b || d === a || d === b) continue;
        const [cc, cr] = at[c], [dc, dr] = at[d];
        if (side(ac, ar, bc, br, cc, cr) * side(ac, ar, bc, br, dc, dr) < 0 && side(cc, cr, dc, dr, ac, ar) * side(cc, cr, dc, dr, bc, br) < 0) cost += CROSSING;
      }
    }
    return cost;
  };
  const nodeCost = (v: number) => {
    const [c, r] = at[v];
    let cost = DRIFT * Math.hypot(c - wish[v][0], r - wish[v][1]);
    const ways = around[v].map((i) => { const o = edges[i].a === v ? edges[i].b : edges[i].a, dx = at[o][0] - c, dy = at[o][1] - r, l = Math.hypot(dx, dy) || 1; return [dx / l, dy / l]; });
    if (ways.length === 2) cost += STRAIGHT * (1 + ways[0][0] * ways[1][0] + ways[0][1] * ways[1][1]) / 2;
    for (let i = 0; i < ways.length; i++) for (let j = 0; j < i; j++) if (ways[i][0] * ways[j][0] + ways[i][1] * ways[j][1] > 0.96) cost += 3;
    for (const i of buckets.get(key(c, r)) ?? []) {
      const { a, b } = edges[i];
      if (a !== v && b !== v && away(c, r, at[a][0], at[a][1], at[b][0], at[b][1]) < NEAR) cost += OVER;
    }
    return cost;
  };
  const cost = (moving: number[]) => {
    const lines = new Set(moving.flatMap((v) => around[v])), nodes = new Set(moving);
    for (const i of lines) { nodes.add(edges[i].a); nodes.add(edges[i].b); }
    let sum = 0;
    for (const i of lines) sum += lineCost(i);
    for (const v of nodes) sum += nodeCost(v);
    return sum;
  };
  const move = (v: number, to: Cell, other: number | undefined) => {
    const from = at[v], lines = new Set([...around[v], ...other === undefined ? [] : around[other]]);
    lines.forEach(leave);
    taken.delete(key(...from)); at[v] = to; taken.set(key(...to), v);
    if (other !== undefined) { at[other] = from; taken.set(key(...from), other); }
    lines.forEach(enter);
  };
  for (let pass = 0; pass < passes; pass++) {
    let changed = 0;
    const reach = pass < 2 ? 3 : 2;
    for (let n = 0; n < count; n++) {
      const v = pass % 2 ? count - 1 - n : n, [c, r] = at[v], tried = new Set<number>([key(c, r)]), choices: Cell[] = [];
      const add = (x: number, y: number) => { const k = key(x, y); if (!tried.has(k)) { tried.add(k); choices.push([x, y]); } };
      for (let dc = -reach; dc <= reach; dc++) for (let dr = -reach; dr <= reach; dr++) add(c + dc, r + dr);
      for (const i of around[v]) { const o = edges[i].a === v ? edges[i].b : edges[i].a, [x, y] = at[o]; for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) add(x + dx, y + dy); }
      let best: Cell | null = null, gain = 0.01;
      const before = new Map<number, number>();
      for (const to of choices) {
        const other = taken.get(key(...to)), pair = other === undefined ? [v] : [v, other], k = other ?? -1;
        if (!before.has(k)) before.set(k, cost(pair));
        move(v, to, other);
        const better = before.get(k)! - cost(pair);
        move(v, [c, r], other);
        if (better > gain) { gain = better; best = to; }
      }
      if (best) { move(v, best, taken.get(key(...best))); changed += 1; }
      yield (pass + n / count) / passes;
    }
    if (changed < count / 200) break;
  }
  return packed(at);
}

function bounds(spots: Spot[], axis: 'x' | 'y'): [number] { let least = Infinity; for (const p of spots) least = Math.min(least, p[axis]); return [least]; }

/** Rows and columns without a station are taken out, so that empty regions take no room. */
function packed(at: Cell[]): Cell[] {
  const index = (axis: 0 | 1) => new Map([...new Set(at.map((c) => c[axis]))].sort((a, b) => a - b).map((v, i) => [v, i]));
  const [columns, rows] = [index(0), index(1)];
  return at.map(([c, r]) => [columns.get(c)!, rows.get(r)!]);
}
