/**
 * The "road" of one circuit: hovering a line or transformer greys the whole map and draws the circuit with the
 * busbars at both ends on top, so it is clear where it starts and where it ends.
 */
export interface RoadTerminal { terminal: string; bus_id: string; bus_name: string; nominal_kv: number | null }
export interface RoadEnd { index: number; label: string }

export const isCircuit = (className: string | null): boolean => /^Elm(Lne|Tr\d|Zpu)$/.test(className ?? '');

export function roadEnds(terminals: readonly RoadTerminal[], elementIndex: ReadonlyMap<string, number>): RoadEnd[] {
  const ends = new Map<number, RoadEnd>();
  for (const { bus_id, bus_name, nominal_kv } of terminals) {
    const index = elementIndex.get(bus_id);
    if (index !== undefined) ends.set(index, { index, label: nominal_kv == null ? bus_name : `${bus_name} · ${nominal_kv} kV` });
  }
  return [...ends.values()];
}

interface Point { x: number; y: number }
interface Box { x: number; y: number; width: number; height: number }

/** For results without a connection model: the busbar nearest to each drawn point, if it is within `tolerance`. */
export function drawnEnds(points: readonly Point[], busbars: readonly { index: number; box: Box }[], tolerance: number): number[] {
  const found = new Set<number>();
  for (const { x, y } of points) {
    let best: number | null = null, near = tolerance;
    for (const { index, box } of busbars) {
      const distance = Math.hypot(Math.max(box.x - x, 0, x - box.x - box.width), Math.max(box.y - y, 0, y - box.y - box.height));
      if (distance <= near) { best = index; near = distance; }
    }
    if (best !== null) found.add(best);
  }
  return [...found];
}

/** Where the lines of an element start and stop, in the coordinates of the drawing. */
export function shapeEnds(svg: SVGSVGElement, shapes: readonly SVGElement[]): Point[] {
  const toRoot = svg.getCTM()?.inverse();
  if (!toRoot) return [];
  return shapes.flatMap(shape => {
    if (!(shape instanceof SVGGeometryElement) || !['path', 'line', 'polyline'].includes(shape.localName)) return [];
    const matrix = shape.getCTM();
    if (!matrix) return [];
    const m = toRoot.multiply(matrix);
    return [0, shape.getTotalLength()].map(at => shape.getPointAtLength(at).matrixTransform(m));
  });
}

const NS = 'http://www.w3.org/2000/svg';
/** Widths are screen pixels (non-scaling strokes), so the road looks the same at every zoom. */
const CASING = [['#111418', 16], ['#ffd34d', 11]] as const;

export function clearRoad(svg: SVGSVGElement): void {
  svg.querySelector('[data-road]')?.remove();
}

/** `line` are the drawn shapes of the circuit, `ends` those of the busbars it connects. */
export function drawRoad(svg: SVGSVGElement, line: readonly SVGElement[], ends: readonly { shapes: readonly SVGElement[]; label: string }[]): void {
  clearRoad(svg);
  const toRoot = svg.getCTM()?.inverse();
  if (!toRoot) return;
  const pixel = 1 / Math.hypot(toRoot.inverse().a, toRoot.inverse().b);
  const layer = document.createElementNS(NS, 'g');
  layer.setAttribute('data-road', 'true');
  layer.setAttribute('aria-hidden', 'true');
  layer.style.pointerEvents = 'none';

  const veil = document.createElementNS(NS, 'rect');
  for (const [name, value] of [['x', -1e7], ['y', -1e7], ['width', 2e7], ['height', 2e7]] as const) veil.setAttribute(name, String(value));
  veil.style.cssText = 'fill:#d6d4d0;fill-opacity:.86;stroke:none';
  layer.append(veil);

  /** A copy of the shape in the coordinates of the drawing; null while the shape is culled or filtered out. */
  const copy = (shape: SVGElement, stroke: string | null, width: number | null): SVGElement | null => {
    const matrix = shape instanceof SVGGraphicsElement ? shape.getCTM() : null;
    if (!matrix) return null;
    const style = getComputedStyle(shape);
    const clone = shape.cloneNode(false) as SVGElement;
    for (const { name } of Array.from(clone.attributes)) {
      if (['id', 'class', 'style', 'transform', 'filter', 'mask', 'clip-path'].includes(name) || name.startsWith('data-')) clone.removeAttribute(name);
    }
    const m = toRoot.multiply(matrix);
    clone.setAttribute('transform', `matrix(${m.a} ${m.b} ${m.c} ${m.d} ${m.e} ${m.f})`);
    clone.setAttribute('vector-effect', 'non-scaling-stroke');
    clone.style.fill = stroke ? 'none' : style.fill;
    clone.style.stroke = stroke ?? style.stroke;
    clone.style.strokeWidth = `${width ?? Math.max(3, parseFloat(style.strokeWidth) || 0)}px`;
    clone.style.strokeLinecap = 'round';
    clone.style.strokeLinejoin = 'round';
    return clone;
  };
  const add = (shapes: readonly SVGElement[], stroke: string | null, width: number | null) => {
    for (const shape of shapes) { const clone = copy(shape, stroke, width); if (clone) layer.append(clone); }
  };

  for (const [colour, width] of CASING) add(line, colour, width);
  add(line, null, null);
  for (const end of ends) {
    for (const [colour, width] of CASING) add(end.shapes, colour, width);
    add(end.shapes, null, null);
  }
  svg.append(layer);

  // Ring and name at both ends, placed after the layer is in the drawing so the copies can be measured.
  for (const end of ends) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const shape of end.shapes) {
      if (!(shape instanceof SVGGraphicsElement)) continue;
      const matrix = shape.getCTM();
      if (!matrix) continue;
      const box = shape.getBBox(), m = toRoot.multiply(matrix);
      for (const [x, y] of [[box.x, box.y], [box.x + box.width, box.y], [box.x, box.y + box.height], [box.x + box.width, box.y + box.height]]) {
        const p = new DOMPoint(x, y).matrixTransform(m);
        x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x); y1 = Math.max(y1, p.y);
      }
    }
    if (x0 > x1) continue;
    const ring = document.createElementNS(NS, 'circle');
    const radius = Math.max(Math.hypot(x1 - x0, y1 - y0) / 2 + 6 * pixel, 14 * pixel);
    ring.setAttribute('cx', String((x0 + x1) / 2));
    ring.setAttribute('cy', String((y0 + y1) / 2));
    ring.setAttribute('r', String(radius));
    ring.setAttribute('vector-effect', 'non-scaling-stroke');
    ring.style.cssText = 'fill:none;stroke:#111418;stroke-width:2.5px';
    const text = document.createElementNS(NS, 'text');
    text.textContent = end.label;
    text.setAttribute('x', String((x0 + x1) / 2));
    text.setAttribute('y', String((y0 + y1) / 2 - radius - 6 * pixel));
    text.setAttribute('text-anchor', 'middle');
    text.style.cssText = `font:700 ${13 * pixel}px system-ui;fill:#111418;stroke:#fff;stroke-width:${4 * pixel}px;paint-order:stroke`;
    layer.append(ring, text);
  }
}
