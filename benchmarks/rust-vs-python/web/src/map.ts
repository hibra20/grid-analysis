// The network map, drawn with the product's own building blocks: sanitizeSvg, SvgMapViewport (viewport culling),
// the heat background layer and the same id -> index preparation as components/views/NetworkMap.tsx.
import { sanitizeSvg } from '../../../../frontend/src/util/sanitizeSvg';
import { SvgMapViewport } from '../../../../frontend/src/util/svgMapViewport';
import { prepareHeatBackground, outlineEquipment } from '../../../../frontend/src/util/mapBackground';
import { load, parseServerTiming, settings, type Timed } from './data';

interface Paint {
  strokes: SVGElement[]; all: SVGElement[]; nodes: SVGGraphicsElement[]; heat: SVGGElement | null; hit: SVGGElement | null;
  visible: boolean;
}

const SHAPES = 'path,line,polyline,polygon,rect,circle,ellipse';
const COLOURS = ['#94a3b8', '#16a34a', '#eab308', '#f97316', '#dc2626', '#7f1d1d'];
const BASE: Record<number, number> = { 380: 320, 220: 140, 110: 45, 20: 8 };

export interface MapIndex { elementIds: string[]; figmaIds: string[]; kv: ArrayLike<number>; grid: ArrayLike<number>; grids: string[] }

/** Colour band of a value: missing, then five bands (per unit voltage, or the share of the usual size at that level). */
export function band(metric: string, value: number | null, kv: number): number {
  if (value === null || value !== value) return 0;
  if (metric === 'U') return value < 0.97 || value > 1.05 ? 4 : value < 0.99 || value > 1.03 ? 2 : 1;
  const scale = metric === 'I' ? BASE[kv] / (1.732 * kv) : metric === 'Q' ? BASE[kv] * 0.35 : BASE[kv];
  const share = Math.abs(value) / (scale || 1);
  return share < 0.5 ? 1 : share < 0.8 ? 2 : share < 1.1 ? 3 : share < 1.6 ? 4 : 5;
}

export class NetworkMap {
  paints: Paint[] = [];
  viewport!: SvgMapViewport<Paint>;
  background!: { ensure: (indices: Iterable<number>, interactive?: boolean) => void };
  svg!: SVGSVGElement;
  index!: MapIndex;
  view = { x: 0, y: 0, k: 1 };
  /** Bands of the values shown now, by map index. */
  bands = new Uint8Array(0);
  values: ArrayLike<number | null> | null = null;
  metric = 'P';
  /** 'viewport': as the product (heat layer of the visible equipment). 'all': recolour every element's own shapes. */
  mode: 'viewport' | 'all' = 'viewport';
  private applied = new Uint8Array(0);
  private hidden = new Uint8Array(0);
  readonly host: HTMLElement;

  constructor(host: HTMLElement) { this.host = host; }

  async load() {
    const timings: Record<string, number> = {};
    let mark = performance.now();
    const lap = (name: string) => { const now = performance.now(); timings[name] = now - mark; mark = now; };
    const response = await fetch(`${settings.api}/map/svg`, { cache: 'no-store' });
    const text = await response.text();
    timings.svgServerMs = parseServerTiming(response.headers.get('server-timing')).total;
    lap('svgFetchMs');
    const mapping: Timed = await load('/map/mapping');
    timings.mappingRequestMs = mapping.requestMs;
    timings.mappingDecodeMs = mapping.decodeMs;
    timings.mappingServerMs = mapping.server.total;
    timings.mappingBytes = mapping.bytes;
    timings.svgBytes = text.length;
    lap('mappingMs');
    const svg = sanitizeSvg(text);
    if (!svg) throw new Error('The drawing was rejected.');
    this.svg = svg;
    lap('sanitizeMs');
    const c = mapping.columns;
    this.index = { elementIds: c.element_id, figmaIds: c.figma_id, kv: c.kv, grid: c.grid, grids: mapping.meta.grids };
    const layers: Record<string, number> = {};
    this.index.figmaIds.forEach((id, i) => { layers[id] = i; });
    const count = this.index.figmaIds.length;
    this.paints = Array.from({ length: count }, () => ({ strokes: [], all: [], nodes: [], heat: null, hit: null, visible: true }));
    let matched = 0;
    for (const node of svg.querySelectorAll<SVGElement>('[id]')) {
      if (!Object.hasOwn(layers, node.id)) continue;
      const i = layers[node.id];
      node.setAttribute('data-index', String(i));
      const paint = this.paints[i];
      paint.nodes.push(node as SVGGraphicsElement);
      for (const shape of node.matches(SHAPES) ? [node] : node.querySelectorAll<SVGElement>(SHAPES)) {
        paint.all.push(shape);
        const stroke = shape.getAttribute('stroke');
        if (stroke && stroke !== 'none') paint.strokes.push(shape);
      }
      matched++;
    }
    if (matched !== count) throw new Error(`Only ${matched} of ${count} elements are in the drawing.`);
    this.bands = new Uint8Array(count);
    this.applied = new Uint8Array(count).fill(255);
    this.hidden = new Uint8Array(count);
    lap('idMappingMs');
    this.host.querySelector('svg')?.remove();
    this.host.appendChild(svg);
    svg.getBoundingClientRect();
    lap('domInsertMs');
    this.background = prepareHeatBackground(svg, this.paints);
    this.viewport = new SvgMapViewport(svg, this.paints);
    lap('viewportIndexMs');
    this.view = this.viewport.detail(this.host.clientWidth, this.host.clientHeight);
    this.apply();
    lap('firstViewMs');
    return { ...timings, elements: count, matched, domNodes: svg.querySelectorAll('*').length };
  }

  apply() {
    const changed = this.viewport.update(this.view, this.host.clientWidth, this.host.clientHeight);
    if (changed && this.mode === 'viewport') this.paint(changed);
  }

  /** The whole network in view (fit) or the product's starting zoom on a region. */
  show(where: 'overview' | 'detail') {
    this.view = where === 'overview' ? { x: 0, y: 0, k: 1 } : this.viewport.detail(this.host.clientWidth, this.host.clientHeight);
    this.apply();
  }

  /** New values for all elements (map order), or for `positions` only (a filtered answer). */
  setValues(metric: string, values: ArrayLike<number | null>, positions?: ArrayLike<number>) {
    this.metric = metric;
    const kv = this.index.kv;
    if (positions) {
      this.hidden.fill(1);
      for (let k = 0; k < positions.length; k++) {
        const i = positions[k] as number;
        this.hidden[i] = 0;
        this.bands[i] = band(metric, values[k], kv[i]);
      }
      this.values = null;
    } else {
      this.hidden.fill(0);
      for (let i = 0; i < this.bands.length; i++) this.bands[i] = band(metric, values[i], kv[i]);
      this.values = values;
    }
    this.paint();
  }

  paint(indices?: Set<number>) {
    if (this.mode === 'all') {
      for (let i = 0; i < this.paints.length; i++) {
        const want = this.hidden[i] ? 6 : this.bands[i];
        if (this.applied[i] === want) continue;
        this.applied[i] = want;
        const colour = want === 6 ? '#e2e8f0' : COLOURS[want];
        for (const shape of this.paints[i].strokes) shape.style.stroke = colour;
      }
      return;
    }
    const visible = indices ?? this.viewport.visible;
    if (!visible.size) return;
    // As the product: in the overview only critical equipment gets a result background, and only when needed.
    const overview = this.viewport.overview;
    if (overview) this.background.ensure([...visible].filter((i) => this.bands[i] >= 4 && !this.hidden[i]), false);
    else this.background.ensure(visible);
    for (const i of visible) {
      const heat = this.paints[i].heat;
      if (!heat) continue;
      const shown = !this.hidden[i] && this.bands[i] > 0 && (!overview || this.bands[i] >= 4);
      heat.style.color = COLOURS[this.bands[i]];
      heat.style.display = shown ? '' : 'none';
    }
  }

  setMode(mode: 'viewport' | 'all') {
    if (mode === this.mode) return;
    if (mode === 'all') for (const paint of this.paints) { if (paint.heat) paint.heat.style.display = 'none'; }
    this.mode = mode;
    this.applied.fill(255);
    this.paint();
  }

  indexAt(target: EventTarget | null): number | null {
    const node = target instanceof Element ? target.closest('[data-index]') : null;
    const index = node?.getAttribute('data-index');
    return index == null ? null : Number(index);
  }

  outline(i: number) { outlineEquipment(this.svg, this.paints[i]?.heat, 'hover'); }
}
