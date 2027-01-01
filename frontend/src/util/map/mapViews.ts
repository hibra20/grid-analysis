/** The two drawings of one CGMES data set are two maps of the folder, named by cgmes_map.py (VIEWS). */
export type MapView = 'geo' | 'plan';
const ENDINGS: Record<MapView, string> = { geo: ' - Geokarte', plan: ' - Single Line' };

/** One network to choose: both drawings of a data set, or a map of its own. */
export interface MapNetwork { label: string; views: Partial<Record<MapView, string>>; names: string[] }

export function viewOf(name: string): MapView | null {
  return name.endsWith(ENDINGS.geo) ? 'geo' : name.endsWith(ENDINGS.plan) ? 'plan' : null;
}

/** The maps of the folder by network, in the order of the folder. */
export function mapNetworks(names: readonly string[]): MapNetwork[] {
  const found = new Map<string, MapNetwork>();
  for (const name of names) {
    const view = viewOf(name);
    const label = view ? name.slice(0, -ENDINGS[view].length) : name;
    const key = `${view ? 'cgmes' : 'own'}|${label}`;
    const network = found.get(key) ?? { label, views: {}, names: [] };
    if (view) network.views[view] = name;
    network.names.push(name);
    found.set(key, network);
  }
  return [...found.values()];
}

/** The map of another network, in the same view where it has one. */
export function mapIn(network: MapNetwork, view: MapView | null): string {
  return (view ? network.views[view] : undefined) ?? network.names[0];
}
