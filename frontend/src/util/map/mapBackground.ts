import { DARK_PAPER, mapIsDark } from './mapTheme';

const HEAT_EXTRA_WIDTH = 12;

/** Theme accent for the selection outline, read from the live CSS variable. */
function mapAccent(name: string, fallback: string): string {
  if (typeof document === 'undefined') return fallback;
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}
type OutlineKind = 'hover' | 'selected';
const outlines = new WeakMap<SVGSVGElement, Partial<Record<OutlineKind, SVGGElement>>>();

export function clearMapBackground(svg:SVGSVGElement,paints:{heat:SVGGElement|null;hit:SVGGElement|null}[]):void {
  svg.querySelectorAll('[data-heat-background],[data-map-hit-targets],[data-equipment-outline],[data-cost-labels],[data-plot-outlines]').forEach(node=>node.remove());
  outlines.delete(svg);
  for(const paint of paints){paint.heat=null;paint.hit=null;}
}

/** Additional comparison contours preserve the drawing's voltage colours and result backgrounds. */
export function outlineMapPlots(svg: SVGSVGElement, entries: { heat: SVGGElement; color: string; label: string }[]): void {
  svg.querySelector('[data-plot-outlines]')?.remove();
  if (!entries.length) return;
  const ns = 'http://www.w3.org/2000/svg';
  const layer = document.createElementNS(ns, 'g');
  layer.setAttribute('data-plot-outlines', 'true');
  layer.setAttribute('aria-hidden', 'true');
  layer.style.pointerEvents = 'none';
  const labels: { x: number; y: number }[] = [];
  // The separating halo is the sheet colour: white on the light sheet, the dark surface on the dark sheet.
  const halo = mapIsDark() ? DARK_PAPER : '#ffffff';
  for (const { heat, color, label } of entries) {
    for (const [stroke, extra] of [[halo, 8], [color, 4]] as const) {
      for (const source of Array.from(heat.children)) {
        const clone = source.cloneNode(false) as SVGElement;
        clone.style.stroke = stroke;
        clone.style.strokeOpacity = '1';
        clone.style.strokeWidth = String(Math.max(1, parseFloat((source as SVGElement).style.strokeWidth) - HEAT_EXTRA_WIDTH + extra));
        layer.append(clone);
      }
    }
    const bounds = heat.getBBox();
    const position = { x: bounds.x + bounds.width / 2, y: bounds.y - 8 };
    while (labels.some(label => Math.abs(label.x - position.x) < 32 && Math.abs(label.y - position.y) < 16)) position.y -= 18;
    labels.push(position);
    const text = document.createElementNS(ns, 'text');
    text.textContent = label;
    text.setAttribute('x', String(position.x));
    text.setAttribute('y', String(position.y));
    text.setAttribute('text-anchor', 'middle');
    text.style.cssText = `font:700 12px system-ui;fill:${color};stroke:${halo};stroke-width:4px;paint-order:stroke;`;
    layer.append(text);
  }
  entries[0].heat.parentNode?.appendChild(layer);
}

/** A single result layer below all equipment, above the SVG's own background.
 * Geometry is copied once; native voltage colours, labels and hit targets stay untouched.
 */
export function prepareHeatBackground(svg: SVGSVGElement, paints: { all: SVGElement[]; heat: SVGGElement | null; hit:SVGGElement|null }[]): {ensure:(indices:Iterable<number>,interactive?:boolean)=>void} {
  const shapes = paints.flatMap(paint => paint.all);
  if (!shapes.length) return {ensure:()=>undefined};
  let parent: Element = shapes[0].parentElement ?? svg;
  while (!shapes.every(shape => parent.contains(shape)) && parent.parentElement) parent = parent.parentElement;
  const ns = 'http://www.w3.org/2000/svg';
  const background = document.createElementNS(ns, 'g');
  background.setAttribute('data-heat-background', 'true');
  background.setAttribute('aria-hidden', 'true');
  background.style.pointerEvents = 'none';
  // Insert before the equipment-containing child, after any preceding solid background.
  let before = parent.firstElementChild;
  if (before && !before.contains(shapes[0])) {
    const equipmentChildren = new Set<Element>();
    for (const shape of shapes) {
      let child: Element = shape;
      while (child.parentElement && child.parentElement !== parent) child = child.parentElement;
      equipmentChildren.add(child);
    }
    while (before && !equipmentChildren.has(before)) before = before.nextElementSibling;
  }
  parent.insertBefore(background, before);
  const hits=document.createElementNS(ns,'g');
  hits.setAttribute('data-map-hit-targets','true');
  hits.setAttribute('aria-hidden','true');
  parent.insertBefore(hits,background.nextSibling);
  // Create geometry on demand for the viewport, not two full copies of every equipment on initial load.
  const ensure=(indices:Iterable<number>,interactive=true)=>{
  let inverse: DOMMatrix | undefined;
  const heatFragment=document.createDocumentFragment();
  const hitFragment=document.createDocumentFragment();
  for (const index of indices) {
    const paint=paints[index];if(!paint)continue;
    if(paint.heat&&(!interactive||paint.hit))continue;
    const group = document.createElementNS(ns, 'g');
    group.style.display = 'none';
    if (!paint.heat && !inverse) inverse = background.getCTM()?.inverse();
    if(!paint.heat && !inverse)continue;
    if(!paint.heat && inverse)for (const shape of paint.all) {
      if (!(shape instanceof SVGGraphicsElement)) continue;
      const matrix = shape.getCTM();
      if (!matrix) continue;
      const width = Number.parseFloat(getComputedStyle(shape).strokeWidth) || 2;
      const clone = shape.cloneNode(false) as SVGElement;
      for (const attribute of Array.from(clone.attributes)) {
        if (['id', 'class', 'style', 'transform', 'filter', 'mask', 'clip-path'].includes(attribute.name) || attribute.name.startsWith('data-')) clone.removeAttribute(attribute.name);
      }
      const m = inverse.multiply(matrix);
      clone.setAttribute('transform', `matrix(${m.a} ${m.b} ${m.c} ${m.d} ${m.e} ${m.f})`);
      clone.style.fill = 'none';
      clone.style.stroke = 'currentColor';
      clone.style.strokeWidth = String(width + HEAT_EXTRA_WIDTH);
      clone.style.strokeOpacity = '1';
      clone.style.strokeDasharray = 'none';
      clone.style.strokeLinecap = 'round';
      clone.style.strokeLinejoin = 'round';
      clone.style.opacity = '1';
      group.append(clone);
    }
    if(!paint.heat){
      if (group.childElementCount === 1) {
        (group.firstElementChild as SVGElement).style.strokeOpacity = 'inherit';
        group.style.strokeOpacity = '0.22';
      } else {
        group.style.opacity = '0.22';
      }
      heatFragment.append(group);paint.heat=group;
    }
    if(interactive&&!paint.hit){
      const hitGroup=document.createElementNS(ns,'g');
      hitGroup.setAttribute('data-index',String(index));hitGroup.setAttribute('data-map-hit','true');
      for(const source of Array.from(paint.heat.children)){
        const hit=source.cloneNode(false) as SVGElement;
        hit.style.stroke='transparent';
        hit.style.strokeWidth=String(parseFloat((source as SVGElement).style.strokeWidth)-HEAT_EXTRA_WIDTH+10);
        hit.style.pointerEvents='stroke';hitGroup.append(hit);
      }
      hitFragment.append(hitGroup);paint.hit=hitGroup;
    }
  }
  background.append(heatFragment);
  hits.append(hitFragment);
  };
  return {ensure};
}

/** Sheet-coloured separation plus a contrasting contour (dark on white, light on the dark sheet) makes hover/selection visible without recolouring the SVG. */
export function outlineEquipment(svg:SVGSVGElement, heat:SVGGElement|null, kind:OutlineKind):void {
  const current = outlines.get(svg) ?? {};
  current[kind]?.remove();
  delete current[kind];
  if(!heat)return;
  const outline=document.createElementNS('http://www.w3.org/2000/svg','g');
  outline.setAttribute('data-equipment-outline',kind);
  outline.setAttribute('aria-hidden','true');
  outline.style.pointerEvents='none';
  outline.style.opacity=kind==='hover'?'0.65':'0.85';
  const dark=mapIsDark();
  const contour=kind==='hover'?(dark?'#f3f1e9':'#0e0e0e'):mapAccent('--grid-info',dark?'#62b6cb':'#3f6f9a');
  for(const [colour,extra] of [[dark?DARK_PAPER:'#ffffff',6],[contour,3]] as const){
    for(const source of Array.from(heat.children)){
      const clone=source.cloneNode(false) as SVGElement;
      clone.style.strokeOpacity='1';
      clone.style.stroke=colour;
      clone.style.strokeWidth=String(Math.max(1,parseFloat((source as SVGElement).style.strokeWidth)-HEAT_EXTRA_WIDTH+extra));
      outline.append(clone);
    }
  }
  heat.parentNode?.appendChild(outline);
  current[kind] = outline;
  outlines.set(svg, current);
}
