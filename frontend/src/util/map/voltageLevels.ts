/**
 * Voltage levels on the network map: the drawing is recoloured by the nominal voltage stored with each element, so
 * the level is readable even when the SVG itself is drawn in one colour. `color` is chosen for the white drawing
 * area (light theme), `colorDark` for the dark sheet (>= 3:1 against #0c1518, validated as a dark categorical
 * palette); the widths add a second cue (red and green alone are not enough for everybody).
 */
export interface VoltageLevel { id: string; label: string; hint: string; color: string; colorDark: string; widthFactor: number }

/** Highest level first; the first entry whose `min` is reached applies. 345 kV (US) counts as extra-high voltage. */
const LEVELS: readonly (VoltageLevel & { min: number })[] = [
  { id: 'ehv', min: 300, label: '380 kV', hint: 'ab 300 kV', color: '#d3262a', colorDark: '#f2646f', widthFactor: 1.5 },
  { id: 'hv220', min: 200, label: '220 kV', hint: '200 – 299 kV', color: '#12843a', colorDark: '#1f9d57', widthFactor: 1.25 },
  { id: 'hv110', min: 100, label: '110 kV', hint: '100 – 199 kV', color: '#1769d1', colorDark: '#4a98f0', widthFactor: 1 },
  { id: 'mv60', min: 30, label: '30 – 60 kV', hint: '30 – 99 kV', color: '#c86400', colorDark: '#cf8a1a', widthFactor: 1 },
  { id: 'mv', min: 0, label: 'bis 20 kV', hint: 'unter 30 kV', color: '#7a45d1', colorDark: '#a07df0', widthFactor: 1 },
];

export const VOLTAGE_LEGEND: readonly VoltageLevel[] = LEVELS;

/** The colour of a level on the sheet of the active theme. */
export function levelColour(level: VoltageLevel, isLight: boolean): string {
  return isLight ? level.color : level.colorDark;
}

export function voltageLevelOf(kv: number | null | undefined): VoltageLevel | null {
  if (kv == null || !Number.isFinite(kv) || kv <= 0) return null;
  return LEVELS.find(level => kv >= level.min) ?? null;
}

const UNPAINTED = new Set(['none', 'white', '#fff', '#ffffff', 'transparent']);
const BASE_WIDTH = 'data-base-stroke-width';

interface Point { x: number; y: number }
interface Box { left: number; right: number; top: number; bottom: number }
interface Busbar { box: Box; kv: number }

const TRANSFORMERS = new Set(['ElmTr2', 'ElmTr3']);
const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
const gap = (p: Point, box: Box) => Math.hypot(Math.max(box.left - p.x, 0, p.x - box.right), Math.max(box.top - p.y, 0, p.y - box.bottom));

/** The drawn box of a shape; null when it is not rendered. */
function boxOf(shape: SVGElement): Box | null {
  const box = shape.getBoundingClientRect?.();
  return box && (box.width || box.height) ? box : null;
}

/** The two ends of a lead; null for a closed outline such as a winding. */
function endsOf(shape: SVGElement): [Point, Point] | null {
  const path = shape as SVGGeometryElement;
  if (typeof path.getTotalLength !== 'function') return null;
  const length = path.getTotalLength();
  const start = path.getPointAtLength(0), end = path.getPointAtLength(length);
  if (distance(start, end) <= length / 2) return null;
  const matrix = path.getScreenCTM();
  return matrix ? [start.matrixTransform(matrix), end.matrixTransform(matrix)] : [start, end];
}

/**
 * The busbar nearest to a point, of equally near ones the first. A large drawing has thousands of busbars and
 * transformers, so only the busbars around the point are compared: they are filed in the cells of a grid, and the
 * cells are searched ring by ring until no further ring can hold a nearer one.
 */
function busbarSearch(busbars: readonly Busbar[]): (p: Point) => Busbar {
  let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
  for (const { box } of busbars) {
    left = Math.min(left, box.left); top = Math.min(top, box.top);
    right = Math.max(right, box.right); bottom = Math.max(bottom, box.bottom);
  }
  // About one busbar per cell. A point outside of all busbars starts at the nearest cell.
  const size = Math.max(right - left, bottom - top) / Math.ceil(Math.sqrt(busbars.length)) || 1;
  const cell = (at: number, from: number, to: number) => Math.floor((Math.min(to, Math.max(from, at)) - from) / size);
  const columns = cell(right, left, right) + 1, rows = cell(bottom, top, bottom) + 1;
  const cells: number[][] = Array.from({ length: columns * rows }, () => []);
  busbars.forEach(({ box }, i) => {
    for (let y = cell(box.top, top, bottom); y <= cell(box.bottom, top, bottom); y += 1) {
      for (let x = cell(box.left, left, right); x <= cell(box.right, left, right); x += 1) cells[y * columns + x].push(i);
    }
  });
  return (p) => {
    const cx = cell(p.x, left, right), cy = cell(p.y, top, bottom);
    let best = -1, bestGap = Infinity;
    for (let ring = 0; ; ring += 1) {
      for (let y = Math.max(0, cy - ring); y <= Math.min(rows - 1, cy + ring); y += 1) {
        // The top and bottom row of the ring are new as a whole, of the rows between only both ends.
        const step = Math.abs(y - cy) === ring ? 1 : 2 * ring;
        for (let x = cx - ring; x <= cx + ring; x += step) {
          if (x < 0 || x >= columns) continue;
          for (const i of cells[y * columns + x]) {
            const d = gap(p, busbars[i].box);
            if (d < bestGap || (d === bestGap && i < best)) { best = i; bestGap = d; }
          }
        }
      }
      // What the cells further out hold is at least `ring` cells away.
      if (bestGap < ring * size || ring >= Math.max(columns, rows)) return busbars[best];
    }
  };
}

/**
 * For every shape of a transformer the voltage of the busbar its side is drawn to: a lead takes the busbar it ends at,
 * a winding the side of the nearest lead. Null where the drawing does not show it.
 */
function sideVoltages(shapes: readonly SVGElement[], nearest: ((p: Point) => Busbar) | null): (number | null)[] {
  const centres = shapes.map(shape => {
    const box = boxOf(shape);
    return box ? { x: (box.left + box.right) / 2, y: (box.top + box.bottom) / 2 } : null;
  });
  const ends = shapes.map(endsOf);
  const body = centres.filter((centre, i): centre is Point => centre !== null && ends[i] === null);
  const points = body.length ? body : centres.filter((centre): centre is Point => centre !== null);
  if (!points.length || !nearest) return shapes.map(() => null);
  const symbol = { x: points.reduce((sum, p) => sum + p.x, 0) / points.length, y: points.reduce((sum, p) => sum + p.y, 0) / points.length };
  const leads = new Map<number, { inner: Point; kv: number }>();
  ends.forEach((pair, i) => {
    if (!pair) return;
    const [inner, outer] = distance(pair[0], symbol) <= distance(pair[1], symbol) ? pair : [pair[1], pair[0]];
    const bus = nearest(outer);
    // A lead that stops far from every busbar says nothing about its side.
    if (gap(outer, bus.box) <= distance(inner, outer)) leads.set(i, { inner, kv: bus.kv });
  });
  const sides = [...leads.values()];
  return centres.map((centre, i) => {
    const lead = leads.get(i);
    if (lead) return lead.kv;
    if (!centre) return null;
    if (sides.length < 2) return nearest(centre).kv;
    return sides.reduce((best, side) => distance(side.inner, centre) < distance(best.inner, centre) ? side : best).kv;
  });
}

/** The side voltages of every transformer, read from the drawing before anything is restyled. */
function transformerSides(paints: readonly { all: readonly SVGElement[] }[], elements: readonly (readonly unknown[])[]): Map<number, (number | null)[]> {
  const transformers = paints.flatMap((_, i) => TRANSFORMERS.has(String(elements[i]?.[4])) ? [i] : []);
  const sides = new Map<number, (number | null)[]>();
  if (!transformers.length) return sides;
  const busbars = paints.flatMap((paint, i) => {
    const kv = elements[i]?.[3] as number | null | undefined;
    if (elements[i]?.[4] !== 'ElmTerm' || !voltageLevelOf(kv)) return [];
    return paint.all.flatMap(shape => { const box = boxOf(shape); return box ? [{ box, kv: kv as number }] : []; });
  });
  const nearest = busbars.length ? busbarSearch(busbars) : null;
  for (const i of transformers) sides.set(i, sideVoltages(paints[i].all, nearest));
  return sides;
}

function paintShape(shape: SVGElement, level: VoltageLevel, isLight: boolean): void {
  const colour = levelColour(level, isLight);
  const stroke = shape.getAttribute('stroke');
  if (stroke && stroke !== 'none') {
    shape.style.stroke = colour;
    const base = shape.getAttribute(BASE_WIDTH) ?? shape.getAttribute('stroke-width');
    if (base !== null) {
      shape.setAttribute(BASE_WIDTH, base);
      const width = parseFloat(base);
      if (Number.isFinite(width)) shape.style.strokeWidth = String(+(width * level.widthFactor).toFixed(2));
    }
  }
  const fill = shape.getAttribute('fill');
  if (fill && !UNPAINTED.has(fill.trim().toLowerCase())) shape.style.fill = colour;
}

/**
 * Recolours the drawing per element (colours of the light or dark sheet): strokes (lines, transformers, symbols) and filled shapes (busbars) take the
 * colour of the voltage level. Each side of a transformer takes the level of the busbar it is drawn to. Elements
 * without a stored voltage keep the drawing's own colours. Idempotent.
 */
export function paintVoltageLevels(paints: readonly { all: readonly SVGElement[] }[], elements: readonly (readonly unknown[])[], isLight = true): void {
  const transformers = transformerSides(paints, elements);
  paints.forEach((paint, index) => {
    const own = voltageLevelOf(elements[index]?.[3] as number | null | undefined);
    const sides = transformers.get(index)?.map(voltageLevelOf);
    if (sides?.some(level => level !== null)) {
      paint.all.forEach((shape, i) => { const level = sides[i] ?? own; if (level) paintShape(shape, level, isLight); });
      return;
    }
    // Sides unknown: a drawing that already colours the windings differently is kept as it is, because the stored
    // voltage of a transformer describes one side only.
    if (sides && new Set(paint.all.map(shape => shape.getAttribute('stroke')?.trim().toLowerCase())
      .filter(stroke => stroke && !UNPAINTED.has(stroke))).size > 1) return;
    if (own) for (const shape of paint.all) paintShape(shape, own, isLight);
  });
}

/** The stroke colours of the map generator by nominal voltage; greys below 100 kV say no level. */
const GENERATED: Record<string, number> = { '#d62027': 380, '#008a45': 220, '#1f6fb2': 132, '#8e44ad': 110 };

/** Gives drawn objects of a generated map that have no element the colours of the legend as well. */
export function paintGeneratedLevels(svg: SVGSVGElement, isLight = true): void {
  if (!svg.getAttribute('data-schema')?.startsWith('gridplanner-svg/')) return;
  for (const shape of svg.querySelectorAll<SVGElement>('[data-map-object] [stroke]')) {
    if (shape.closest('[data-index],[data-map-object]')?.hasAttribute('data-index')) continue;
    const level = voltageLevelOf(GENERATED[shape.getAttribute('stroke')?.toLowerCase() ?? '']);
    if (level) paintShape(shape, level, isLight);
  }
}
