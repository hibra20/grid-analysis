import { textMatcher } from '../textFilter.ts';

/** A matched map element as /maps/{name}/match lists it: [id, name, grid, nominal kV, PowerFactory class]. */
export type MapElement = [string, string, string | null, number | null, string | null];

export type MapEquipmentKind = 'line' | 'transformer' | 'busbar' | 'plant' | 'other';

export const MAP_KIND_LABELS: Record<MapEquipmentKind, string> = {
  line: 'Leitungen', transformer: 'Transformatoren', busbar: 'Sammelschienen', plant: 'Kraftwerke', other: 'Sonstige',
};
export const MAP_KINDS = Object.keys(MAP_KIND_LABELS) as MapEquipmentKind[];

/** The network map's own filter, independent of the dashboard's grid/voltage-level filter. Empty lists = all. */
export interface MapFilter {
  kv: number[];
  kinds: MapEquipmentKind[];
  grids: string[];
  /** Figma groups above the equipment layer (e.g. `LK1`, `Leitungen 380`); an element in any of them is kept. */
  groups: string[];
  /** Patterns on the name and the Figma group path, see util/textFilter (e.g. `LK*`, `LK1, LK2`, `-LK9`). */
  query: string;
  /** Filtered-out equipment disappears ('hide') or stays faint ('dim'). */
  mode: 'hide' | 'dim';
}

export const NO_MAP_FILTER: MapFilter = { kv: [], kinds: [], grids: [], groups: [], query: '', mode: 'hide' };

/**
 * The group name behind an exported Figma id. The SVG export makes repeated layer names unique with a suffix
 * (`LK1`, `LK1_2`, `LK1_3` … under every category); the suffix is dropped when the plain id exists too, so
 * "LK1" selects LK1 of every category. `Werke_380` stays as it is: there is no group `Werke`. Spaces are
 * exported as `_` (`Leitungen_380`) and shown as spaces.
 */
export function figmaGroupName(id: string, ids?: ReadonlySet<string>): string {
  const repeated = /^(.+)_(\d+)$/.exec(id);
  const base = repeated && ids?.has(repeated[1]) ? repeated[1] : id;
  return base.replace(/_/g, ' ').replace(/\s+/g, ' ').trim();
}

export function kindOf(className: string | null | undefined): MapEquipmentKind {
  switch (className) {
    case 'ElmLne': return 'line';
    case 'ElmTr2': case 'ElmTr3': case 'ElmTr4': return 'transformer';
    case 'ElmTerm': return 'busbar';
    case 'ElmSym': case 'ElmGenstat': case 'ElmPvsys': case 'ElmAsm': return 'plant';
    default: return 'other';
  }
}

export function isFiltering(filter: MapFilter): boolean {
  return filter.kv.length > 0 || filter.kinds.length > 0 || filter.grids.length > 0 || filter.groups.length > 0 || filter.query.trim() !== '';
}

/**
 * 1 for every element the filter keeps, in the order of `elements`; null when nothing is filtered.
 * `groups[i]` are the Figma groups around element i's layers, outermost first (empty for legacy maps).
 */
export function mapFilterMask(elements: readonly MapElement[], filter: MapFilter, groups: readonly (readonly string[])[] = []): Uint8Array | null {
  if (!isFiltering(filter)) return null;
  const kv = new Set(filter.kv);
  const kinds = new Set(filter.kinds);
  const grids = new Set(filter.grids);
  const chosenGroups = new Set(filter.groups);
  const matches = textMatcher(filter.query);
  const mask = new Uint8Array(elements.length);
  elements.forEach(([, name, grid, nominal, className], i) => {
    if (kv.size && (nominal === null || !kv.has(nominal))) return;
    if (kinds.size && !kinds.has(kindOf(className))) return;
    if (grids.size && !grids.has(grid ?? '')) return;
    const path = groups[i] ?? [];
    if (chosenGroups.size && !path.some((g) => chosenGroups.has(g))) return;
    if (!matches(name, ...path)) return;
    mask[i] = 1;
  });
  return mask;
}

/**
 * Voltage levels, kinds, grids and Figma groups present in a map, with their element counts (levels highest
 * first). Groups that contain every element (the frame, `Elements`) are left out: they filter nothing.
 */
export function mapFacets(elements: readonly MapElement[], groups: readonly (readonly string[])[] = []) {
  const kv = new Map<number, number>();
  const kinds = new Map<MapEquipmentKind, number>();
  const grids = new Map<string, number>();
  for (const [, , grid, nominal, className] of elements) {
    if (nominal !== null) kv.set(nominal, (kv.get(nominal) ?? 0) + 1);
    const kind = kindOf(className);
    kinds.set(kind, (kinds.get(kind) ?? 0) + 1);
    grids.set(grid ?? '', (grids.get(grid ?? '') ?? 0) + 1);
  }
  const figma = new Map<string, number>();
  for (const path of groups) for (const group of new Set(path)) figma.set(group, (figma.get(group) ?? 0) + 1);
  return {
    kv: [...kv].sort((a, b) => b[0] - a[0]),
    kinds: MAP_KINDS.filter((k) => kinds.has(k)).map((k) => [k, kinds.get(k)!] as const),
    grids: [...grids].sort((a, b) => a[0].localeCompare(b[0])),
    groups: [...figma].filter(([, n]) => n < elements.length)
      .sort((a, b) => a[0].localeCompare(b[0], 'de', { numeric: true })),
  };
}

/** URL form: mkv=380,220 · mkind=line,busbar · mgrid=North · mgroup=LK1|LK2 · mq=LK* · mfilter=dim. */
export function readMapFilter(read: (key: string) => string | null): MapFilter {
  const list = (key: string) => (read(key) ?? '').split(',').map((x) => x.trim()).filter(Boolean);
  return {
    kv: list('mkv').map(Number).filter(Number.isFinite),
    kinds: list('mkind').filter((k): k is MapEquipmentKind => (MAP_KINDS as string[]).includes(k)),
    grids: list('mgrid'),
    groups: (read('mgroup') ?? '').split('|').map((x) => x.trim()).filter(Boolean),
    query: read('mq') ?? '',
    mode: read('mfilter') === 'dim' ? 'dim' : 'hide',
  };
}

export function writeMapFilter(filter: MapFilter, write: (key: string, value: string | null) => void) {
  write('mkv', filter.kv.length ? filter.kv.join(',') : null);
  write('mkind', filter.kinds.length ? filter.kinds.join(',') : null);
  write('mgrid', filter.grids.length ? filter.grids.join(',') : null);
  write('mgroup', filter.groups.length ? filter.groups.join('|') : null);
  write('mq', filter.query.trim() ? filter.query : null);
  write('mfilter', filter.mode === 'dim' ? 'dim' : null);
}
