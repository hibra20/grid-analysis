import { memo, useDeferredValue, useMemo, useState } from 'react';
import { ASSESSMENT } from '../../config/assessment';
import { SUMMARY_IDS, type AcrossBus, type ScenarioStats } from '../../util/across/acrossScenarios';
import { CAUSE_LABEL, busBand, voltageResult } from '../../util/outageAssessment';
import { formatVoltage as volt, isPerUnit, unitLabel } from '../../util/voltage';
import { ScenarioTag, SectionCard, SpacerRow } from './shared';
import { useVirtualRows } from '../../hooks/useVirtualRows';
import TableFilter from '../TableFilter';
import FilterTh, { FilterHead, FilterStatus } from '../table/FilterTh';
import { useColumnFilters } from '../../hooks/useColumnFilters';
import type { ColumnDef } from '../../util/columnFilter';
import { filterRows } from '../../util/textFilter';

const HOURS = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 1 });

/** The value a cell shows: the voltage of the window closest to the band (null: no value). */
function shownVoltage(bus: AcrossBus, scenarioId: string): number | null {
  const cell = bus.cells[scenarioId];
  if (!cell || !cell.out || voltageResult(bus, cell).state === 'unknown') return null;
  const [lower, upper] = busBand(bus) ?? [null, null];
  const lowSide = lower !== null && (upper === null || cell.out[0] - lower <= upper - cell.out[1]);
  return lowSide ? cell.out[0] : cell.out[1];
}

/** Busbar × scenario: the voltage value closest to a limit, coloured by distance to the band. */
export default memo(function VoltageMatrix({ buses, scenarios, selectedId, onSelect }: {
  buses: AcrossBus[];
  scenarios: ScenarioStats[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  const [query, setQuery] = useState('');
  const deferredQuery = useDeferredValue(query);
  const limited = useMemo(() => buses.filter((b) => busBand(b)), [buses]);
  const searched = useMemo(
    () => filterRows(limited, deferredQuery, (b) => [b.name, b.grid, b.nominal_kv == null ? null : `${b.nominal_kv} kV`]),
    [limited, deferredQuery],
  );
  const columnDefs = useMemo<ColumnDef<AcrossBus>[]>(() => [
    { key: 'name', label: 'Busbar', type: 'text', value: (b) => b.name },
    { key: 'band', label: 'Band', type: 'text', value: (b) => { const band = busBand(b); return band ? `${volt(band[0], b.unit)}–${volt(band[1], b.unit)}` : null; } },
    ...scenarios.map((sc): ColumnDef<AcrossBus> => ({ key: sc.scenario.id, label: sc.code, type: 'number', value: (b) => shownVoltage(b, sc.scenario.id) })),
  ], [scenarios]);
  const table = useColumnFilters(searched, columnDefs);
  const withLimits = table.rows;
  const unit = buses.find((b) => b.unit)?.unit ?? 'p.u.';
  // With many busbars only the rows around the visible part are rendered.
  const rowKeys = useMemo(() => withLimits.map((bus) => bus.id), [withLimits]);
  const { bodyRef, start, end, padTop, padBottom } = useVirtualRows(rowKeys, 39);
  const columns = scenarios.length + 2;
  // The cells (several thousand, each with a tooltip) do not depend on the selected scenario: built once per
  // data change, so choosing a scenario only re-renders the header.
  const body = useMemo(() => (
    <tbody ref={bodyRef}>
      <SpacerRow height={padTop} columns={columns} />
      {withLimits.slice(start, end).map((bus, k) => (
        <tr key={bus.id} data-row={bus.id} aria-rowindex={start + k + 2}>
          <td className="ab-heat__line" title={bus.name}>{bus.name}</td>
          <td className="ab-heat__cell ab-heat__cell--none" title={`Voltage band in ${unitLabel(bus.unit ?? unit)}`}>{volt(busBand(bus)?.[0], bus.unit)}–{volt(busBand(bus)?.[1], bus.unit)}</td>
          {scenarios.map((s) => {
            const cell = bus.cells[s.scenario.id];
            const result = voltageResult(bus, cell);
            const dark = cell?.deenergised_hours ? `Without voltage: ${HOURS.format(cell.deenergised_hours)} h (REF has a voltage there); no undervoltage` : '';
            if (cell && !cell.out && result.state === 'deenergised') return <td key={s.scenario.id} className="ab-heat__cell ab-heat__cell--off" title={`${bus.name} · ${s.code} ${s.scenario.name}\n${dark}`}>OFF</td>;
            if (!cell || !cell.out || result.state === 'unknown') return <td key={s.scenario.id} className="ab-heat__cell ab-heat__cell--none">–</td>;
            const [lower, upper] = busBand(bus) ?? [null, null];
            const lowSide = lower !== null && (upper === null || cell.out[0] - lower <= upper - cell.out[1]);
            const shown = lowSide ? cell.out[0] : cell.out[1];
            const cls = result.state === 'ok' ? 'ab-fill--ok ab-ink--ok'
              : result.state === 'near' ? 'ab-fill--high ab-ink--high'
              : result.state === 'deenergised' ? 'ab-heat__cell--off'
              : result.cause === 'preexisting' ? 'ab-fill--clear ab-ink--clear ab-cell--pre'
              // A violation of unknown cause (no REF range) keeps its severity but not the "caused" mark.
              : result.cause === 'unknown' ? 'ab-fill--severe ab-ink--severe'
              : 'ab-fill--severe ab-ink--severe ab-cell--caused';
            const tip = [
              `${bus.name} · ${s.code} ${s.scenario.name}`,
              `Voltage in the window: ${volt(cell.out[0], bus.unit)} – ${volt(cell.out[1], bus.unit)} ${unitLabel(bus.unit ?? unit)}`,
              `REF in the same window: ${volt(cell.ref?.[0], bus.unit)} – ${volt(cell.ref?.[1], bus.unit)} ${unitLabel(bus.unit ?? unit)}`,
              `Distance to the limit: ${volt(result.margin, bus.unit)} ${unitLabel(bus.unit ?? unit)}`,
              result.cause ? CAUSE_LABEL[result.cause] : '',
              dark,
              cell.hours_outside ? `Outside the band: ${HOURS.format(cell.hours_outside)} h` : '',
            ].filter(Boolean).join('\n');
            return (
              <td key={s.scenario.id} className={`ab-heat__cell ${cls}`} title={tip}>
                {result.state === 'deenergised' ? 'OFF ' : ''}{lowSide ? '▼' : '▲'} {volt(shown, bus.unit)}
              </td>
            );
          })}
        </tr>
      ))}
      <SpacerRow height={padBottom} columns={columns} />
    </tbody>
  ), [withLimits, scenarios, unit, bodyRef, start, end, padTop, padBottom, columns]);
  return (
    <SectionCard
      id={SUMMARY_IDS.voltage}
      title="Busbar voltage"
      actions={limited.length > 0 ? <TableFilter value={query} onChange={setQuery} label="Filter busbars" placeholder="Filter busbars"
        shown={withLimits.length} total={limited.length} /> : undefined}
      hint={`Voltage in ${unit} in the outage window; the value closest to the band is shown (▼ lower, ▲ upper limit). Whether the outage causes a violation is decided at every time step: new where REF keeps the band at that time, aggravated where the violation grows. OFF: without voltage (below 0.1 p.u.) at times at which REF has one; such time steps are no undervoltage. ${isPerUnit(unit) ? `Band ${ASSESSMENT.voltageBandPu.lower.toLocaleString('en-GB', { minimumFractionDigits: 2 })}–${ASSESSMENT.voltageBandPu.upper.toLocaleString('en-GB', { minimumFractionDigits: 2 })} p.u. (configured centrally). Near the limit: distance < ${ASSESSMENT.voltageMarginPu.toLocaleString('en-GB')} p.u.` : 'Band: the limits saved with the results.'}`}
    >
      <FilterStatus table={table} noun="busbars" />
      <ul className="ab-legend" aria-label="Voltage status" style={{ marginBottom: 8 }}>
        <li><span className="ab-swatch ab-fill--ok" /><span className="ab-legend__label">in band</span></li>
        <li><span className="ab-swatch ab-fill--high" /><span className="ab-legend__label">near the limit</span></li>
        <li><span className="ab-swatch ab-fill--severe ab-cell--caused" /><span className="ab-legend__label">Band left because of the outage</span></li>
        <li><span className="ab-swatch ab-heat__cell--off" /><span className="ab-legend__label">without voltage because of the outage</span></li>
        <li><span className="ab-swatch ab-fill--clear ab-cell--pre" /><span className="ab-legend__label">Pre-existing (already in REF)</span></li>
      </ul>
      {limited.length === 0 ? (
        <div className="ab-empty">No voltage limits are stored for the busbars; no violation is derived.</div>
      ) : (
        <div className="ab-scroll" style={{ padding: 4 }}>
          <table className="ab-heat" aria-rowcount={withLimits.length + 1} style={{ minWidth: `calc(20rem + ${scenarios.length * 5.5}rem)` }}>
            <colgroup>
              <col style={{ width: '15rem' }} />
              <col style={{ width: '5.5rem' }} />
              {scenarios.map((s) => <col key={s.scenario.id} />)}
            </colgroup>
            <thead>
              <tr>
                <FilterTh table={table} column="name" className="ab-heat__line" />
                <FilterTh table={table} column="band" />
                {scenarios.map((s) => (
                  <th key={s.scenario.id} scope="col">
                    <span className="inline-flex items-center gap-1">
                      <button type="button" className="ab-heat__colbtn" aria-pressed={selectedId === s.scenario.id} onClick={() => onSelect(s.scenario.id)} title={s.scenario.name}>
                        <ScenarioTag code={s.code} scenario={s.scenario} />
                      </button>
                      <FilterHead table={table} column={s.scenario.id}>{''}</FilterHead>
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            {body}
          </table>
          {withLimits.length === 0 && <div className="ab-empty">No busbar matches the filter.</div>}
        </div>
      )}
    </SectionCard>
  );
});
