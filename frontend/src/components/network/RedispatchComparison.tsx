import { useEffect, useMemo, useState } from 'react';
import api from '../../api/client';
import type { Delivery } from '../../api/network';
import { useAnalysis } from '../../hooks/useAnalysis';
import { useGridFilter, type GridFilter } from '../../hooks/useGridFilter';
import { scopeParams } from '../../util/grids';

type Amount = `${number}` | null;
interface CostRow {
  id: string; name: string; scenario_eur: Amount; ref_eur: Amount; delta_eur: Amount;
  matched_scenario_eur: Amount; matched_ref_eur: Amount;
  scenario_rows: number; ref_rows: number; matched_rows: number;
}
interface Comparison { delivery: Delivery | null; scenarios: CostRow[]; scoped?: boolean }
const euro = (locale: string, signed = false) => new Intl.NumberFormat(locale, {
  style: 'currency', currency: 'EUR', signDisplay: signed ? 'exceptZero' : 'auto',
});
const formats = { en: [euro('en-GB'), euro('en-GB', true)], de: [euro('de-DE'), euro('de-DE', true)] };
const kinds: Record<string, string> = { planned: 'geplant', delivered: 'geliefert', requested: 'angefordert' };

export default function RedispatchComparison({ revision, scenarioId, visibleIds, filter }: {
  revision: number; scenarioId?: string; visibleIds?: ReadonlySet<string>;
  /** The grid/voltage-level scope; defaults to the dashboard filter of the surrounding page. */
  filter?: Pick<GridFilter, 'grid' | 'kv' | 'scope'>;
}) {
  const { analysis } = useAnalysis();
  const context = useGridFilter();
  const { grid, kv, scope } = filter ?? context;
  const params = useMemo(() => ({ analysis, grid, kv, ...scopeParams(scope) }), [analysis, grid, kv, scope]);
  const key = JSON.stringify([revision, params]);
  const [result, setResult] = useState<{ key: string; data?: Comparison } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    api.get<Comparison>('/redispatch/comparison', { params, signal: controller.signal })
      .then(({ data }) => { if (!controller.signal.aborted) setResult({ key, data }); })
      .catch(() => { if (!controller.signal.aborted) setResult({ key }); });
    return () => controller.abort();
  }, [key, params]);

  const map = scenarioId !== undefined;
  if (result?.key !== key) return null;
  if (!result.data) return <p role="alert">{map ? 'Redispatch-Vergleich konnte nicht geladen werden.' : 'Could not load the Redispatch comparison.'}</p>;
  const { delivery, scenarios } = result.data;
  if (!delivery) return null;
  const rows = scenarios.filter(row => map ? row.id === scenarioId : !visibleIds || visibleIds.has(row.id));
  if (!rows.length) return null;
  const [amount, delta] = formats[map ? 'de' : 'en'];
  return <section className="across-card rd-comparison">
    <h3>{map ? 'Redispatch-Kosten gegenüber REF' : 'Redispatch costs compared with REF'}</h3>
    <p>{delivery.source} · {map ? kinds[delivery.quantity_kind] : delivery.quantity_kind} · {result.data.scoped
      ? (map ? 'nur Kraftwerke im Grid-/Spannungsfilter, gesamter Lieferzeitraum' : 'Only generators inside the grid/voltage filter, entire delivery period')
      : (map ? 'Gesamtnetz, gesamter Lieferzeitraum' : 'Whole network, entire delivery period')}</p>
    <div className="ab-scroll"><table className="ab-table"><thead><tr>
      <th>{map ? 'Szenario' : 'Scenario'}</th><th>{map ? 'Bekannte Kosten' : 'Known cost'}</th><th>{map ? 'Szenario¹' : 'Scenario¹'}</th><th>REF¹</th>
      <th>{map ? 'Δ zu REF¹' : 'Δ vs REF¹'}</th><th>{map ? 'Kraftwerksstunden¹' : 'Generator-hours¹'}</th>
    </tr></thead><tbody>{rows.map(row => <tr key={row.id}>
      <th scope="row">{row.name}</th>
      <td>{row.scenario_eur === null ? '—' : amount.format(row.scenario_eur)}</td>
      <td>{row.matched_scenario_eur === null ? '—' : amount.format(row.matched_scenario_eur)}</td>
      <td>{row.ref_eur === null ? (map ? 'REF fehlt' : 'REF unavailable') : row.matched_ref_eur === null ? '—' : amount.format(row.matched_ref_eur)}</td>
      <td>{row.delta_eur === null ? '—' : delta.format(row.delta_eur)}</td>
      <td>{row.matched_rows} / {row.scenario_rows} / {row.ref_rows}</td>
    </tr>)}</tbody></table></div>
    <p>{map ? '¹ Gemeinsam / Szenario / REF. Die Differenz berücksichtigt nur dasselbe Kraftwerk in derselben UTC-Stunde. Positive Werte sind Mehrkosten.'
      : '¹ Matched / scenario / REF. The difference covers the same generator in the same UTC hour. Positive values indicate additional cost.'}</p>
  </section>;
}
