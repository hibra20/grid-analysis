import { useRef, useState } from 'react';
import api from '../../api/client';
import { useAnalysis } from '../../hooks/useAnalysis';
import { downloadText, toCsv } from '../../util/csv';
import type { NetworkHour } from '../../api/network';

export default function RedispatchImportDialog({ data, onImported }: { data: NetworkHour | null; onImported: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { analysis } = useAnalysis();
  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const header = ['scenario_id','element_id','start_utc','end_utc','energy_mwh','price_eur_per_mwh'];
  const mappings = () => {
    if (!data) return;
    const rows = data.plants.map(p => [p.scenario_id, p.scenario_name, p.element_id, p.name]);
    const refByScenario = new Map(data.scenarios.map(s => [s.id, s.ref_run_id]));
    const seen = new Set<string>();
    for (const plant of data.plants) {
      const run = refByScenario.get(plant.scenario_id);
      const pair = JSON.stringify([run, plant.element_id]);
      if (run && !seen.has(pair)) {
        rows.push(['REF:' + run, 'REF · ' + run, plant.element_id, plant.name]);
        seen.add(pair);
      }
    }
    downloadText('redispatch-mapping.csv', toCsv(['scenario_id','scenario','element_id','generator'], rows));
  };
  return <>
    <button className="nw-button" type="button" onClick={()=>dialog.current?.showModal()}>Redispatch importieren</button>
    <dialog ref={dialog} className="ab-dialog nw-import" aria-label="Redispatch importieren">
      <form onSubmit={async e => {
        e.preventDefault(); if (!file || !kind) return;
        if (file.size > 4 * 1024 ** 3) { setError('Die CSV darf höchstens 4 GiB groß sein.'); return; }
        setBusy(true); setError('');
        try {
          await api.post('/redispatch/import-csv', file, {
            params: { analysis: data?.analysis ?? analysis, source: file.name, quantity_kind: kind },
            headers: { 'Content-Type': 'text/csv' }, timeout: 0,
          });
          onImported(); dialog.current?.close(); setFile(null);
        } catch (err) { setError((err as { response?: { data?: { detail?: string } } }).response?.data?.detail ?? 'Import fehlgeschlagen. Bitte CSV und Serververbindung prüfen.'); }
        finally { setBusy(false); }
      }}>
        <div className="ab-dialog__head"><h2>Redispatch-Kosten anbinden</h2><button type="button" className="ab-chip" disabled={busy} onClick={()=>dialog.current?.close()}>Schließen</button></div>
        <p>Gelieferte Stundenenergie × Preis. Vorzeichen werden übernommen. Jede Zeile beschreibt ein Kraftwerk in einem Szenario für eine volle UTC-Stunde [Beginn, Ende).</p>
        <p>Eine Datei ist eine vollständige Lieferung für diese Analyse. Ein neuer Import wird als neue Revision angezeigt; frühere Lieferungen bleiben gespeichert. Fehlende Zeilen bleiben unbekannt.</p>
        <p>Für den Kostenvergleich die REF-Zeilen in derselben Datei mitliefern. Die Zuordnung enthält die REF-Lauf-ID. Bei einem gemeinsamen Referenzlauf genügt <code>REF</code> als Szenario-ID.</p>
        <div className="nw-actions"><button type="button" className="nw-button" onClick={()=>downloadText('redispatch-template.csv', header.join(',')+'\n')}>CSV-Vorlage</button>
          <button type="button" className="nw-button" disabled={!data} onClick={mappings}>Szenario- und Kraftwerk-IDs</button></div>
        <code className="nw-csv-columns">{header.join(',')}</code>
        <label>Mengenart<select required value={kind} onChange={e=>setKind(e.target.value)} disabled={busy}><option value="">Bitte wählen</option><option value="requested">Angefordert</option><option value="planned">Geplant</option><option value="delivered">Geliefert</option></select></label>
        <label>CSV-Datei<input type="file" accept=".csv,text/csv" required disabled={busy} onChange={e=>setFile(e.target.files?.[0] ?? null)} /></label>
        <p>Kommagetrennt, Dezimalpunkt, Zeitangaben mit Z oder +00:00. CSV-Dateien bis 4 GiB. Je Kraftwerk, Szenario und Stunde genau eine aggregierte Zeile. Beispiel: 2.5 MWh × 80 €/MWh = 200 €.</p>
        {error && <p role="alert" className="nw-error">{error}</p>}
        <button className="nw-button nw-button--primary" disabled={busy || !file || !kind}>{busy ? 'Prüfen und importieren …' : 'Lieferung prüfen und speichern'}</button>
      </form>
    </dialog>
  </>;
}
