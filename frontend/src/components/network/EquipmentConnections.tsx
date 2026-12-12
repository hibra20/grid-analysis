import { useEffect, useState } from 'react';
import api from '../../api/client';
import type { EquipmentConnections as Connections } from '../../api/network';
import { loadError } from '../../util/loadError';

const side: Record<string, string> = { bushv: 'Hochspannung', busmv: 'Mittelspannung', buslv: 'Unterspannung', bus1: 'Anschluss 1', bus2: 'Anschluss 2' };
const kv = (value: number | null) => value === null ? 'Spannung unbekannt' : `${value.toLocaleString('de')} kV`;

/** Native bus references only: being in the same grid or nearby on the SVG does not imply a connection. */
export default function EquipmentConnections({ analysis, elementId, revision, onPick, compact = false }: {
  analysis: string | null; elementId: string; revision: string | number; onPick: (id: string) => void; compact?: boolean;
}) {
  const key = JSON.stringify([analysis, elementId, revision]);
  const [page, setPage] = useState({key, offset: 0});
  const offset = page.key === key ? page.offset : 0;
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState<{key: string; data: Connections} | null>(null);
  const [error, setError] = useState<{key: string; message: string} | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    api.get<Connections>('/network/equipment-connections', {params: {analysis, element: elementId, offset, limit: 50}, signal: controller.signal})
      .then(({data}) => { if (!controller.signal.aborted) { setResult(old => ({key, data: offset && old?.key === key ? {...data, related: [...new Map([...old.data.related, ...data.related].map(item => [item.id, item])).values()]} : data})); setError(old => old?.key === key ? null : old); } })
      .catch(failure => { if (!controller.signal.aborted) setError({key, message: loadError(failure).message}); });
    return () => controller.abort();
  }, [key, analysis, elementId, offset, retry]);
  const data = result?.key === key ? result.data : null;
  return <section className={`nw-connections${compact ? ' nw-connections--compact' : ''}`} aria-label="Elektrisch angeschlossene Betriebsmittel">
    <h3>Elektrisch angeschlossen</h3>
    {error?.key === key && <p role="alert">{error.message} <button type="button" className="nw-button" onClick={() => setRetry(value => value + 1)}>Erneut laden</button></p>}
    {!data ? error?.key === key ? null : <p role="status">Anschlüsse werden gelesen …</p> : !data.available ?
      <p className="nw-muted">{data.reason}</p> : <>
        {data.terminals.length > 0 && <ul className="nw-terminals">{data.terminals.map(terminal => <li key={terminal.terminal}>
          <b>{side[terminal.terminal] ?? terminal.terminal}</b><span>{terminal.bus_name} · {kv(terminal.nominal_kv)}</span>
        </li>)}</ul>}
        <p className="nw-muted">{data.total} Betriebsmittel im importierten Anschlussmodell · kein Schaltzustandsnachweis</p>
        <ul className="nw-neighbors">{data.related.map(item => <li key={item.id}>
          <button type="button" className="nw-neighbor" disabled={!item.monitored} onClick={() => onPick(item.id)} title={item.monitored ? 'Dieses Betriebsmittel auf der Karte auswählen' : 'Außerhalb der importierten Messauswahl'}>
            <strong>{item.name}</strong><span>{kv(item.nominal_kv)} · {item.relation === 'terminal' ? 'Anschluss-Sammelschiene' : `über ${[...new Set(item.via.map(bus => bus.bus_name))].join(', ')}`}</span>
          </button>
        </li>)}</ul>
        {data.next !== null && <button type="button" className="nw-button" onClick={() => setPage({key, offset: data.next!})}>Weitere Verbindungen</button>}
      </>}
  </section>;
}
