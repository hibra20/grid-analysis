import { useMemo } from 'react';
import { X } from 'lucide-react';
import { MAP_KIND_LABELS, NO_MAP_FILTER, isFiltering, mapFacets, type MapElement, type MapFilter } from '../../util/map/mapFilter';
import { TEXT_FILTER_HELP } from '../../util/textFilter';

const count = new Intl.NumberFormat('de-DE');

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((x) => x !== value) : [...list, value];
}

/** Above this many Figma groups the chips give way to the name search (which also searches the group path). */
const GROUP_CHIPS = 40;

/**
 * The network map's own filter: voltage levels, equipment kinds, grids, Figma groups (e.g. `LK1`) and name
 * patterns (e.g. only 380 kV, only `LK*`). It changes which equipment the map shows and what the scenario
 * comparison below evaluates; the dashboard's grid/voltage-level filter stays as it is.
 */

export default function MapFilterBar({ elements, groups, filter, onChange, shown }: {
  elements: readonly MapElement[];
  /** Figma groups around each element's layers (same order as `elements`). */
  groups: readonly (readonly string[])[];
  filter: MapFilter;
  onChange: (next: MapFilter) => void;
  /** Elements the filter keeps. */
  shown: number;
}) {
  const facets = useMemo(() => mapFacets(elements, groups), [elements, groups]);
  const active = isFiltering(filter);
  const set = (patch: Partial<MapFilter>) => onChange({ ...filter, ...patch });
  if (!elements.length) return null;
  return (
    <div className="nw-map-filter" role="group" aria-label="Kartenfilter">
      <span className="nw-eyebrow">Kartenfilter</span>
      {facets.kv.length > 1 && <div className="nw-segment" role="group" aria-label="Spannungsebenen">
        {facets.kv.map(([kv, n]) => (
          <button key={kv} type="button" aria-pressed={filter.kv.includes(kv)} onClick={() => set({ kv: toggle(filter.kv, kv) })}
            title={`${count.format(n)} Betriebsmittel`}>{count.format(kv)} kV</button>
        ))}
      </div>}
      {facets.kinds.length > 1 && <div className="nw-segment" role="group" aria-label="Betriebsmittelart">
        {facets.kinds.map(([kind, n]) => (
          <button key={kind} type="button" aria-pressed={filter.kinds.includes(kind)} onClick={() => set({ kinds: toggle(filter.kinds, kind) })}
            title={`${count.format(n)} Betriebsmittel`}>{MAP_KIND_LABELS[kind]}</button>
        ))}
      </div>}
      {facets.grids.length > 1 && <div className="nw-segment" role="group" aria-label="Netze">
        {facets.grids.map(([grid, n]) => (
          <button key={grid} type="button" aria-pressed={filter.grids.includes(grid)} onClick={() => set({ grids: toggle(filter.grids, grid) })}
            title={`${count.format(n)} Betriebsmittel`}>{grid || 'ohne Netz'}</button>
        ))}
      </div>}
      {facets.groups.length > 0 && facets.groups.length <= GROUP_CHIPS && <div className="nw-segment" role="group" aria-label="Figma-Gruppen">
        {facets.groups.map(([group, n]) => (
          <button key={group} type="button" aria-pressed={filter.groups.includes(group)} onClick={() => set({ groups: toggle(filter.groups, group) })}
            title={`Figma-Gruppe · ${count.format(n)} Betriebsmittel`}>{group}</button>
        ))}
      </div>}
      {facets.groups.length > GROUP_CHIPS && filter.groups.length > 0 && <div className="nw-segment" role="group" aria-label="Gewählte Figma-Gruppen">
        {filter.groups.map((group) => <button key={group} type="button" aria-pressed onClick={() => set({ groups: toggle(filter.groups, group) })}>{group} ×</button>)}
      </div>}
      <input type="search" className="nw-map-filter__query" aria-label="Betriebsmittel nach Namen filtern" value={filter.query}
        placeholder={facets.groups.length > GROUP_CHIPS ? `Name oder Gruppe (${count.format(facets.groups.length)} Gruppen), z. B. LK*` : 'Name oder Gruppe, z. B. LK* oder LK1, LK2'} title={TEXT_FILTER_HELP} onChange={(e) => set({ query: e.target.value })} />
      <div className="nw-segment" role="group" aria-label="Nicht passende Betriebsmittel">
        <button type="button" aria-pressed={filter.mode === 'hide'} onClick={() => set({ mode: 'hide' })}>Ausblenden</button>
        <button type="button" aria-pressed={filter.mode === 'dim'} onClick={() => set({ mode: 'dim' })}>Abblenden</button>
      </div>
      <span className="nw-map-filter__count" aria-live="polite">
        {active ? `${count.format(shown)} von ${count.format(elements.length)} Betriebsmitteln` : `alle ${count.format(elements.length)} Betriebsmittel`}
      </span>
      {active && <button type="button" className="nw-button" onClick={() => onChange({ ...NO_MAP_FILTER, mode: filter.mode })}>
        <X size={13} /> Filter zurücksetzen</button>}
    </div>
  );
}
