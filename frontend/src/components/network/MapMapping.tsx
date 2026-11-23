import { useState } from 'react';
import api from '../../api/client';

interface Props {
  name: string;
  analysis: string | null;
  canImport: boolean;
  onImported: () => void;
}

export default function MapMapping({name, analysis, canImport, onImported}: Props) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const route = '/maps/' + encodeURIComponent(name);
  const params = new URLSearchParams();
  if (analysis) params.set('analysis', analysis);
  const download = '/api/simulation' + route + '/mapping.csv?';
  const upload = async (file: File) => {
    setBusy(true);
    try {
      const {data} = await api.post<{assigned:number}>(route + '/mapping', {content: await file.text()}, {params});
      setMessage(`${data.assigned} Zuordnungen in ${name}.mapping.csv übernommen.`);
      onImported();
    } catch (error) {
      const detail = (error as {response?:{data?:{detail?:unknown}}}).response?.data?.detail;
      setMessage(typeof detail === 'string' ? detail : 'Die Zuordnung konnte nicht importiert werden.');
    } finally {
      setBusy(false);
    }
  };
  return <fieldset>
    <legend>Figma-Zuordnung</legend>
    <p>Nur die Datei <code>{name}.mapping.csv</code> neben <code>{name}.svg</code> im Kartenordner ordnet zu (gelesen bei „Karten neu laden“). Die Vorlage enthält die geltenden Zuordnungen und, zum Prüfen, Vorschläge aus früheren Importen und passenden Ebenennamen; wirksam werden sie erst, wenn die Datei gespeichert ist.</p>
    <p><a href={download + params} download={name + '.mapping.csv'}>Zuordnung als CSV laden (Vorlage)</a>
      {' · '}<a href={download + new URLSearchParams([...params, ['catalogue','true']])} download={name + '-betriebsmittel.csv'}>Betriebsmittelkatalog laden</a></p>
    {canImport && <label>CSV prüfen und in {name}.mapping.csv übernehmen
      <input type="file" accept=".csv,text/csv" disabled={busy} onChange={event=>{
        const file=event.currentTarget.files?.[0];
        event.currentTarget.value='';
        if (file) void upload(file);
      }}/></label>}
    <p role="status">{busy ? 'Zuordnungen werden geprüft …' : message}</p>
  </fieldset>;
}
