/** What the network variations of the calculation do to the drawn equipment over time (GET /maps/{name}/variations). */
export type VariationState = 'not_built' | 'removed' | 'out_of_service';
export interface MapVariations {
  /** The expansion stages by activation time. */
  stages: { t: number; label: string }[];
  /** Each state holds from its start up to, not including, its end; null is no limit. */
  objects: { layers: string[]; name: string; class_name: string; states: [number | null, number | null, VariationState, string][] }[];
  /** Changed lines and transformers that the map does not show; the list is cut, the total is not. */
  not_drawn: { name: string; class_name: string }[];
  not_drawn_total: number;
}

export interface NetworkState {
  /** Drawn object -> its state; objects without an entry are there as usual. */
  layers: Map<string, VariationState>;
  counts: Record<VariationState, number>;
  /** The stages in force, and the next one. */
  inForce: MapVariations['stages'];
  next: MapVariations['stages'][number] | null;
}

/** The network at one time. Without a time nothing is left out. */
export function networkAt(variations: MapVariations, t: number | null): NetworkState {
  const layers = new Map<string, VariationState>();
  const counts = { not_built: 0, removed: 0, out_of_service: 0 };
  if (t === null) return { layers, counts, inForce: [], next: null };
  for (const object of variations.objects) {
    const found = object.states.find(([start, end]) => (start === null || start <= t) && (end === null || t < end));
    if (!found) continue;
    counts[found[2]] += 1;
    for (const layer of object.layers) layers.set(layer, found[2]);
  }
  return { layers, counts, inForce: variations.stages.filter(stage => stage.t <= t), next: variations.stages.find(stage => stage.t > t) ?? null };
}

/** Indices of the matched elements by what the map has to do with them. */
export function variedElements(state: NetworkState | null, layerIndex: Record<string, number>): { absent: Set<number>; off: Set<number> } {
  const absent = new Set<number>(), off = new Set<number>();
  for (const [layer, kind] of state?.layers ?? []) {
    if (!Object.hasOwn(layerIndex, layer)) continue;
    (kind === 'out_of_service' ? off : absent).add(layerIndex[layer]);
  }
  return { absent, off };
}

/** The drawn objects a variation can change, looked up once per drawing. */
export function variedNodes(svg: Pick<SVGSVGElement, 'querySelectorAll'>, variations: MapVariations): Map<string, Element> {
  const wanted = new Set(variations.objects.flatMap(object => object.layers));
  const found = new Map<string, Element>();
  if (wanted.size) for (const node of svg.querySelectorAll('[id]')) if (wanted.has(node.id)) found.set(node.id, node);
  return found;
}

/** mapVariations.css hides `absent` and dashes `off`; filters and the viewport keep their own inline styles. */
export function showVariations(nodes: ReadonlyMap<string, Element>, state: NetworkState | null): void {
  for (const [layer, node] of nodes) {
    const kind = state?.layers.get(layer);
    const value = kind === undefined ? null : kind === 'out_of_service' ? 'off' : 'absent';
    if (node.getAttribute('data-variation') === value) continue;
    if (value === null) node.removeAttribute('data-variation');
    else node.setAttribute('data-variation', value);
  }
}

/** The stages that took effect last; several can have the same time. */
export function latestStages(state: NetworkState): string {
  const last = state.inForce.at(-1);
  return state.inForce.filter(stage => stage.t === last?.t).map(stage => stage.label).join(', ');
}

const COUNTED: [VariationState, string][] = [['not_built', 'noch nicht gebaut'], ['removed', 'zurückgebaut'], ['out_of_service', 'außer Betrieb']];
/** "2 noch nicht gebaut · 1 zurückgebaut"; empty when everything is there. */
export function variationSummary(state: NetworkState): string {
  return COUNTED.filter(([kind]) => state.counts[kind] > 0).map(([kind, text]) => `${state.counts[kind].toLocaleString('de-DE')} ${text}`).join(' · ');
}

/** Position (0..1) of every stage on a slider that steps through `times`; a stage outside of them has none. */
export function stageMarks(stages: MapVariations['stages'], times: readonly number[]): { at: number; label: string }[] {
  const marks = new Map<number, string[]>();
  for (const stage of stages) {
    if (times.length < 2 || stage.t <= times[0] || stage.t > times[times.length - 1]) continue;
    const at = times.findIndex(time => time >= stage.t) / (times.length - 1);
    marks.set(at, [...(marks.get(at) ?? []), stage.label]);
  }
  return [...marks].map(([at, labels]) => ({ at, label: labels.join(', ') }));
}
