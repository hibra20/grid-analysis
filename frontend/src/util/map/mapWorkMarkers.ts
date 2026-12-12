import type { MapBox } from './mapViewport';

export interface WorkCluster { key: string; x: number; y: number; index: number; count: number }
export function workMarkerClusters(boxes: MapBox[], planned: ReadonlySet<number>, visible: ReadonlySet<number>,
  view: MapBox, width: number, height: number, mask: Uint8Array | null): WorkCluster[] {
  if (!planned.size || width <= 0 || height <= 0 || view.width <= 0 || view.height <= 0) return [];
  const cells = new Map<string, WorkCluster>();
  const candidates = planned.size < visible.size ? planned : visible;
  for (const index of candidates) {
    if (!planned.has(index) || !visible.has(index) || (mask && !mask[index])) continue;
    const box = boxes[index];
    if (!box) continue;
    const x = box.x + box.width / 2, y = box.y + box.height / 2;
    const px = (x - view.x) / view.width * width, py = (y - view.y) / view.height * height;
    if (px < 0 || px > width || py < 0 || py > height) continue;
    const key = `${Math.floor(px / 36)}:${Math.floor(py / 36)}`;
    const existing = cells.get(key);
    if (existing) existing.count++;
    else cells.set(key, { key, x, y, index, count: 1 });
  }
  return [...cells.values()];
}

const NS = 'http://www.w3.org/2000/svg';
const BUBBLE_WIDTH = 32, BUBBLE_HEIGHT = 38, BUBBLE_GAP = 10;
let symbolSequence = 0;
function svgElement<K extends keyof SVGElementTagNameMap>(tag: K, attributes: Record<string, string>) {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

/** `work` = planned switching (construction barrier), `overload` = loading above the limit (warning triangle). */
export type MarkerKind = 'work' | 'overload';
export const OVERLOAD_ICON = ['m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3', 'M12 9v4', 'M12 17h.01'];
export const WORK_ICON = ['M17 14v7', 'M7 14v7', 'M17 3v3', 'M7 3v3', 'M10 14 2.3 6.3', 'm14 6 7.7 7.7', 'm8 6 8 8'];

/** One shared symbol and reused viewport clusters; no geometry cloning, animation or network requests. */
export class MapWorkMarkers {
  private layer: SVGGElement;
  private defs = svgElement('defs', { 'data-map-work-symbol': 'true' });
  private nodes = new Map<string, { group: SVGGElement; text: SVGTextElement }>();
  private symbolId = `map-work-${++symbolSequence}`;
  private svg: SVGSVGElement;
  private boxes: MapBox[];
  private kind: MarkerKind;
  constructor(svg: SVGSVGElement, boxes: MapBox[], kind: MarkerKind = 'work') {
    this.svg=svg; this.boxes=boxes; this.kind=kind;
    this.layer = svgElement('g', { [`data-map-${kind}-markers`]: 'true', 'aria-hidden': 'true', 'pointer-events': 'none' });
    // A chat bubble (32 x 30) whose tail ends at the bottom centre of a 32 x 38 symbol; the tail tip is the anchor.
    const symbol = svgElement('symbol', { id: this.symbolId, viewBox: `0 0 ${BUBBLE_WIDTH} ${BUBBLE_HEIGHT}`, fill: 'none', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
    symbol.append(svgElement('path', { d: 'M8 1h16a7 7 0 0 1 7 7v14a7 7 0 0 1-7 7h-4.5L16 37l-3.5-8H8a7 7 0 0 1-7-7V8a7 7 0 0 1 7-7z', class: 'map-work-marker__background' }));
    const icon = svgElement('g', { transform: 'translate(6 5) scale(.83)' });
    if (kind === 'work') icon.append(svgElement('rect', { x: '2', y: '6', width: '20', height: '8', rx: '1' }));
    for (const d of kind === 'work' ? WORK_ICON : OVERLOAD_ICON) icon.append(svgElement('path', { d }));
    symbol.append(icon);
    this.defs.append(symbol); svg.append(this.defs, this.layer);
  }
  update(planned: ReadonlySet<number>, visible: ReadonlySet<number>, width: number, height: number, mask: Uint8Array | null): void {
    const base = this.svg.viewBox.baseVal;
    const clusters = workMarkerClusters(this.boxes, planned, visible, base, width, height, mask);
    const keep = new Set(clusters.map(cluster => cluster.key));
    for (const [key, node] of this.nodes) if (!keep.has(key)) { node.group.remove(); this.nodes.delete(key); }
    for (const cluster of clusters) {
      let node = this.nodes.get(cluster.key);
      if (!node) {
        const group = svgElement('g', { class: `map-work-marker map-work-marker--${this.kind}` });
        const use = svgElement('use', { href: `#${this.symbolId}`, width: String(BUBBLE_WIDTH), height: String(BUBBLE_HEIGHT), overflow: 'visible' });
        const text = svgElement('text', { x: String(BUBBLE_WIDTH), y: '2', class: 'map-work-marker__count', 'text-anchor': 'middle' });
        group.append(use, text); this.layer.append(group);
        node = { group, text }; this.nodes.set(cluster.key, node);
      }
      const transform = `translate(${cluster.x} ${cluster.y}) scale(${base.width / width} ${base.height / height}) translate(${-BUBBLE_WIDTH / 2} ${-(BUBBLE_HEIGHT + BUBBLE_GAP)})`;
      if (node.group.getAttribute('transform') !== transform) node.group.setAttribute('transform', transform);
      const count = String(cluster.count);
      if (node.group.getAttribute('data-work-count') !== count) {
        node.group.setAttribute('data-work-count', count);
        node.text.textContent = cluster.count > 1 ? count : '';
      }
      node.group.setAttribute('data-work-index', String(cluster.index));
    }
  }
  dispose(): void { this.layer.remove(); this.defs.remove(); this.nodes.clear(); }
}
