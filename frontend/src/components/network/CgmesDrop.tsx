import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { Upload } from 'lucide-react';
import { importCgmes } from '../../api/cgmes';
import { isCgmesFile } from '../../util/map/cgmesFiles';
import { loadError } from '../../util/loadError';
import './cgmesDrop.css';

interface Props {
  /** Names of the new maps, the one to show first. */
  onImported: (maps: string[]) => void;
  /** Without any map the drop area is the page; otherwise a button, and the area appears while files are dragged. */
  large?: boolean;
}

const carriesFiles = (event: DragEvent) => event.dataTransfer?.types.includes('Files') ?? false;

/** Drop a CGMES data set anywhere on the page, or choose it: the network is generated and linked to the results. */
export default function CgmesDrop({ onImported, large = false }: Props) {
  const [step, setStep] = useState('');
  const [failure, setFailure] = useState('');
  const [done, setDone] = useState('');
  const [dragging, setDragging] = useState(false);
  const running = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => () => running.current?.abort(), []);

  const start = async (given: File[]) => {
    if (running.current || !given.length) return;
    const files = given.filter((file) => isCgmesFile(file.name));
    setDone('');
    if (!files.length) { setFailure('Bitte CGMES-Dateien ablegen (XML oder ZIP).'); return; }
    const controller = running.current = new AbortController();
    setFailure('');
    try {
      const result = await importCgmes(files, setStep, controller.signal);
      setDone([`Karte erzeugt: ${result.maps.join(', ')}.`,
        result.withoutTransformer ? `Fehlende Trafos zwischen zwei Spannungsebenen einer Station: ${result.withoutTransformer} (nicht in den Dateien).` : '', ...result.notes].filter(Boolean).join('\n'));
      onImported(result.maps);
    } catch (error) {
      if (!controller.signal.aborted) setFailure(loadError(error).message);
    } finally {
      running.current = null;
      if (!controller.signal.aborted) setStep('');
    }
  };
  const onDrag = useEffectEvent((event: DragEvent) => {
    if (!carriesFiles(event)) return;
    event.preventDefault(); // otherwise the browser opens the file instead of this page
    setDragging(event.type === 'dragover');
    if (event.type === 'drop') void start([...event.dataTransfer?.files ?? []]);
  });
  useEffect(() => {
    const over = (event: DragEvent) => onDrag(event);
    const leave = (event: DragEvent) => { if (!event.relatedTarget) setDragging(false); };
    window.addEventListener('dragover', over);
    window.addEventListener('drop', over);
    window.addEventListener('dragleave', leave);
    return () => { window.removeEventListener('dragover', over); window.removeEventListener('drop', over); window.removeEventListener('dragleave', leave); };
  }, []);

  const busy = step !== '';
  return <div className={`cgmes-drop${large ? ' cgmes-drop--large' : ''}`}>
    <button type="button" className={large ? 'cgmes-drop__area' : 'ab-chip'} disabled={busy} onClick={() => input.current?.click()}
      title="CGMES-Datensatz (XML oder ZIP) wählen oder irgendwo auf die Seite ziehen">
      <Upload size={large ? 28 : 14} aria-hidden />
      {large ? <><strong>CGMES-Datensatz hierher ziehen</strong><span>oder klicken: XML-Profile oder ZIP. Geokarte und Single Line werden daraus erzeugt.</span></> : 'CGMES laden'}
    </button>
    <input ref={input} type="file" multiple hidden accept=".xml,.zip" aria-label="CGMES-Dateien wählen" onChange={(event) => {
      const files = [...event.currentTarget.files ?? []];
      event.currentTarget.value = '';
      void start(files);
    }} />
    {busy && <span className="cgmes-drop__step" role="status">{step}</span>}
    {failure && <span className="cgmes-drop__failure" role="alert">{failure} <button type="button" className="ab-chip" onClick={() => setFailure('')}>OK</button></span>}
    {done && !busy && <span className="cgmes-drop__step" role="status">{done} <button type="button" className="ab-chip" onClick={() => setDone('')}>OK</button></span>}
    {dragging && !busy && <div className="cgmes-drop__overlay" aria-hidden><Upload size={40} />CGMES-Datensatz ablegen</div>}
  </div>;
}
