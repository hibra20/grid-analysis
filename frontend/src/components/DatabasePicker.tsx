import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Database, X } from 'lucide-react';
import api, { clearCache } from '../api/client';
import { clearLocalView, loadLocalView, saveLocalView, type SavedView } from '../util/savedView';
import { readOverrides, saveOverrides, sanitize } from '../config/overrides';
import { useAnalysis } from '../hooks/useAnalysis';
import AnimatedButton from './ui/AnimatedButton';
import CoffeeLoader from './ui/CoffeeLoader';
import ValidationDetails from './ValidationDetails';
import { loadError, type ValidationReport } from '../util/loadError';
import { useDataValidation } from '../hooks/useDataValidation';
import DatabaseContents, { type DatabaseInventory } from './DatabaseContents';
import FileBrowser from './FileBrowser';
import DataValidationStatus from './DataValidationStatus';
import { rememberDatabaseLoad } from '../util/validationPresentation';
import { databaseName, libraryPaths, rememberLibraryPaths } from '../util/databaseLibrary';
import DatabaseLoadProgress, { type LoadPhase } from './DatabaseLoadProgress';

type LoadedDatabase = { contents: DatabaseInventory; report: ValidationReport | null };

export default function DatabasePicker({ refreshKey = 0 }: { refreshKey?: number }) {
  const { rememberFailure, report } = useDataValidation();
  const [validation, setValidation] = useState<ValidationReport | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const form = useRef<HTMLFormElement>(null);
  // The file browser is mounted only while the dialog is open, so it lists folders only when asked for.
  const [isOpen, setOpen] = useState(false);
  const { analysis, setAnalysis } = useAnalysis();
  const [contents, setContents] = useState<DatabaseInventory | null>(null);
  const [databases, setDatabases] = useState<LoadedDatabase[]>([]);
  const [activePath, setActivePath] = useState('');
  const [phase, setPhase] = useState<LoadPhase | null>(null);
  const [failedStep, setFailedStep] = useState<'loading' | 'validating'>('loading');
  const [loadedReport, setLoadedReport] = useState<ValidationReport | null>(null);
  const [contentsLoading, setContentsLoading] = useState(false);
  const contentsRequest = useRef<AbortController | null>(null);
  const [mode, setMode] = useState<'contents' | 'database' | 'export' | 'import'>('contents');
  const [archive, setArchive] = useState('');
  const [destination, setDestination] = useState('');
  const [message, setMessage] = useState('');
  const [parquet, setParquet] = useState(false);
  const [path, setPath] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  // In network operation the database is fixed by the server; switching is only offered where it is allowed.
  const [allowed, setAllowed] = useState(false);
  useEffect(() => {
    let active = true;
    api.get<{ database_switch?: boolean; parquet_archive?: boolean }>('/capabilities')
      .then((response) => { if (active) { setAllowed(response.data.database_switch !== false); setParquet(response.data.parquet_archive === true); } })
      .catch(() => undefined);
    return () => { active = false; };
  }, []);

  const loadContents = useCallback(async () => {
    contentsRequest.current?.abort();
    const controller = new AbortController();
    contentsRequest.current = controller;
    setContentsLoading(true);
    setError('');
    setValidation(null);
    try {
      const response = await api.get<DatabaseInventory>('/database/contents', { signal: controller.signal });
      if (controller.signal.aborted) return;
      const current = response.data;
      setContents(current); setPath(current.path); setActivePath(current.path);
      setDatabases(previous => [{ contents: current, report: null }, ...previous.filter(item => item.contents.path !== current.path)]);
      const paths = libraryPaths().filter(saved => saved !== current.path);
      const restored: PromiseSettledResult<LoadedDatabase>[] = [];
      for (let offset = 0; offset < paths.length && !controller.signal.aborted; offset += 4) {
        restored.push(...await Promise.allSettled(paths.slice(offset, offset + 4).map(async saved => {
          const result = await api.post<DatabaseInventory>('/database/preview', { path: saved }, { signal: controller.signal });
          return { contents: result.data, report: null };
        })));
      }
      if (!controller.signal.aborted) {
        const entries = restored.flatMap(item => item.status === 'fulfilled' ? [item.value] : []);
        if (entries.length < paths.length) setMessage('Einige gespeicherte Dateien sind nicht verfügbar. Speicherort und Zugriffsrechte prüfen.');
        setDatabases(previous => {
          const refreshed = new Map(entries.map(item => [item.contents.path, item]));
          const known = new Set(previous.map(item => item.contents.path));
          return [...previous.filter(item => !paths.includes(item.contents.path) || refreshed.has(item.contents.path))
            .map(item => refreshed.get(item.contents.path) ?? item), ...entries.filter(item => !known.has(item.contents.path))];
        });
      }
    } catch (failure) {
      if (!controller.signal.aborted) setError(loadError(failure).message);
    } finally {
      if (!controller.signal.aborted) setContentsLoading(false);
    }
  }, []);
  useEffect(() => {
    if (dialog.current?.open) void loadContents();
    return () => contentsRequest.current?.abort();
  }, [refreshKey, loadContents]);
  useEffect(() => () => contentsRequest.current?.abort(), []);

  function open() {
    setOpen(true);
    setMode('contents');
    setContents(null);
    setError('');
    setValidation(null);
    setMessage('');
    setPhase(null);
    dialog.current?.showModal();
    void loadContents();
  }

  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    if (query.get('openDatabase') !== '1') return;
    setOpen(true);
    setMode('database');
    setPath('');
    dialog.current?.showModal();
    query.delete('openDatabase');
    window.history.replaceState(null, '', window.location.pathname + (query.size ? `?${query}` : ''));
  }, []);

  async function select(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mode === 'contents') return;
    setBusy(true);
    setError('');
    setValidation(null);
    if (mode === 'database') {
      setPhase('loading'); setLoadedReport(null); setFailedStep('loading');
      try {
        const preview = await api.post<DatabaseInventory>('/database/preview', { path }, { timeout: 0 });
        setPhase('validating'); setFailedStep('validating');
        const checked = await api.post<ValidationReport>('/database/validate', { path: preview.data.path }, { timeout: 0 });
        setLoadedReport(checked.data);
        setDatabases(previous => [...previous.filter(item => item.contents.path !== preview.data.path), { contents: preview.data, report: checked.data }]);
        rememberLibraryPaths([...databases.map(item => item.contents.path), preview.data.path]);
        setContents(preview.data); setPath(preview.data.path);
        setPhase('ready'); setMode('contents');
      } catch (failure) {
        const explained = loadError(failure);
        setError(explained.message); setPhase('error');
        if (explained.report) { setValidation(explained.report); rememberFailure(explained.report); }
      } finally { setBusy(false); }
      return;
    }
    try {
      if (mode === 'export') {
        const result = await api.post<{ path: string }>('/archives/export', {
          directory: destination, analysis,
          context: { view: loadLocalView(), query: window.location.search, limits: readOverrides() },
        }, { timeout: 0 });
        setMessage(`Saved and verified: ${result.data.path}. Keep this entire folder, including manifest.json.`);
        setBusy(false);
        return;
      }
      let query = '';
      let view: SavedView | null = null;
      if (mode === 'import') {
        const result = await api.post<{ analysis_id: string; context?: { view?: SavedView; query?: string; limits?: unknown } }>(
          '/archives/import', { archive, database: path }, { timeout: 0 });
        const context = result.data.context;
        if (context?.view?.v === 1 && Array.isArray(context.view.series) && Array.isArray(context.view.charts)) view = context.view;
        const params = new URLSearchParams(typeof context?.query === 'string' ? context.query : '');
        params.set('analysis', result.data.analysis_id);
        query = `?${params.toString()}`;
        if (context?.limits) {
          try { saveOverrides(sanitize(context.limits)); } catch { /* view restoration is best-effort in privacy mode */ }
        }
      }
      clearCache();
      clearLocalView();
      if (view) saveLocalView(view);
      // A full reload also discards component state and any old shared-view URL.
      window.location.assign(window.location.pathname + query);
    } catch (failure) {
      const explained = loadError(failure);
      setError(explained.message);
      if (explained.report) { setValidation(explained.report); rememberFailure(explained.report); }
      setBusy(false);
    }
  }

  async function viewDatabase(data: DatabaseInventory, id: string | null = data.default_analysis) {
    if (data.path === activePath) {
      setAnalysis(id); dialog.current?.close(); return;
    }
    setBusy(true); setPhase(null); setError(''); setValidation(null);
    try {
      const result = await api.post<{ path: string }>('/database', { path: data.path }, { timeout: 0 });
      rememberDatabaseLoad(result.data.path);
      clearCache(); clearLocalView();
      const query = id === null ? '' : `?${new URLSearchParams({ analysis: id })}`;
      window.location.assign(window.location.pathname + query);
    } catch (failure) {
      const explained = loadError(failure);
      setError(explained.message);
      if (explained.report) { setValidation(explained.report); rememberFailure(explained.report); }
      setBusy(false);
    }
  }

  return <>
    <span className="database-picker-trigger"><button type="button" className="ab-chip inline-flex items-center gap-2" onClick={open} aria-label="Show database contents" aria-haspopup="dialog" title="Calculations, cases and results in this database">
      <Database size={18} strokeWidth={1.9} aria-hidden />
      {report?.file ? databaseName(report.file) : 'Datenbank'}
    </button>
    <DataValidationStatus/></span>
    <dialog ref={dialog} aria-labelledby="database-dialog-title"
      onCancel={event => { if (busy) event.preventDefault(); }}
      onClose={() => { contentsRequest.current?.abort(); setOpen(false); }}
      className={`grid-theme-scope fixed inset-0 m-auto max-h-[calc(100vh-2rem)] overflow-y-auto ${mode === 'contents' ? 'w-[min(72rem,calc(100vw-2rem))]' : mode === 'database' ? 'w-[min(62rem,calc(100vw-2rem))]' : 'w-[min(36rem,calc(100vw-2rem))]'} rounded-xl border border-[var(--grid-border)] bg-[var(--grid-surface)] p-6 text-[var(--grid-text)] shadow-xl backdrop:bg-black/40`}>
      <form ref={form} onSubmit={select} className="space-y-4">
        <div className="flex items-center justify-between gap-3">
          <h2 id="database-dialog-title" className="text-lg font-semibold">{mode === 'contents' ? 'Database contents' : 'Open or save datasets'}</h2>
          {mode === 'contents' && <button type="button" className="ab-chip" disabled={contentsLoading} onClick={() => void loadContents()}>Refresh contents</button>}
        </div>
        <div className="flex flex-wrap gap-2">
          {(['contents', ...(allowed ? ['database', 'export', 'import'] as const : [])] as const).map(value => <button key={value} type="button"
            className="grid-form-input" aria-pressed={mode === value} disabled={busy || (value !== 'database' && value !== 'contents' && !parquet)}
            onClick={() => { setMode(value); setPhase(null); setError(''); setValidation(null); setMessage(''); }}>
            {value === 'contents' ? 'Contents' : value === 'database' ? 'Open SQLite' : value === 'export' ? 'Save Parquet' : 'Reopen Parquet'}
          </button>)}
        </div>
        {mode !== 'contents' && !parquet && <p className="text-sm text-[var(--grid-muted)]">Parquet support requires installing the backend archive extra: pip install "./backend[archive]".</p>}
        {mode !== 'contents' && <p className="text-sm text-[var(--grid-muted)]">{mode === 'export'
          ? 'Save the selected complete analysis, results, settings and current view to a Parquet archive folder on the dashboard server.'
          : mode === 'import' ? 'Reopen a saved archive folder into a new SQLite database on the dashboard server. Existing files are never overwritten.'
          : 'Datei auswählen und zur Liste hinzufügen. Die aktuelle Ansicht bleibt bis zum Klick auf „View“ geöffnet.'}</p>}
        {mode === 'database' && isOpen && <FileBrowser value={path} onSelect={setPath} disabled={busy}
          onOpen={() => window.setTimeout(() => form.current?.requestSubmit(), 0)} />}
        {mode === 'export' && <label className="block">
          <span className="grid-form-label">Archive parent folder</span>
          <input required value={destination} onChange={event => setDestination(event.target.value)} disabled={busy}
            className="grid-form-input w-full" placeholder="/…/saved-analyses" />
        </label>}
        {mode === 'import' && <label className="block">
          <span className="grid-form-label">Saved archive folder (contains manifest.json)</span>
          <input required value={archive} onChange={event => setArchive(event.target.value)} disabled={busy}
            className="grid-form-input w-full" placeholder="/…/saved-analyses/analysis-id" />
        </label>}
        {mode !== 'export' && mode !== 'contents' &&
        <label className="block">
          <span className="grid-form-label">{mode === 'import' ? 'New restored database path' : 'Database path'}</span>
          <input required value={path} onChange={event => setPath(event.target.value)}
            disabled={busy} className="grid-form-input w-full" placeholder="/…/outage-assessment.sqlite3" />
        </label>}
        {phase && <DatabaseLoadProgress phase={phase} path={path} report={loadedReport} failedStep={failedStep}/>}
        {phase === 'ready' && loadedReport && <details><summary className="text-sm cursor-pointer">Prüfbericht anzeigen</summary><ValidationDetails report={loadedReport}/></details>}
        {mode === 'contents' && contentsLoading && <p role="status" className="text-sm text-[var(--grid-muted)]">Datenbankliste wird geladen …</p>}
        {mode === 'contents' && databases.length > 0 && <section aria-label="Geladene Datenbanken" className="database-library">
          <div className="flex items-center justify-between gap-3"><h3 className="font-semibold">Geladene Datenbanken ({databases.length})</h3>
            {allowed && <button type="button" className="ab-chip" disabled={busy} onClick={() => { setMode('database'); setPhase(null); setPath(''); setError(''); }}>Weitere laden</button>}</div>
          <div className="ab-scroll"><table className="ab-table"><thead><tr><th>Datenbank</th><th>Berechnungen</th><th>Status</th><th>Ansicht</th><th/></tr></thead><tbody>
            {databases.map(item => <tr key={item.contents.path} aria-selected={contents?.path === item.contents.path}>
              <td><button type="button" className="database-library__name" disabled={busy} title={item.contents.path} onClick={() => { setContents(item.contents); setPhase(null); }}>{databaseName(item.contents.filename)}</button></td>
              <td>{item.contents.totals.calculations}</td>
              <td>{item.report ? <button type="button" className="validation-status" data-tone={item.report.status} disabled={busy} title="Prüfbericht anzeigen" onClick={() => { setValidation(item.report); setPhase(null); }}>{item.report.status === 'partial' ? `${item.report.warnings} Hinweise` : 'Datenarchitektur validiert'}</button> : 'Geladen'}</td>
              <td><button type="button" className="ab-chip" disabled={busy} onClick={() => void viewDatabase(item.contents)} aria-label={`View database ${databaseName(item.contents.filename)}`}>{activePath === item.contents.path ? 'Viewing' : 'View'}</button></td>
              <td>{activePath !== item.contents.path && <button type="button" className="ab-chip" disabled={busy} aria-label={`${databaseName(item.contents.filename)} aus Liste entfernen`} onClick={() => {
                const next = databases.filter(entry => entry.contents.path !== item.contents.path);
                setDatabases(next); rememberLibraryPaths(next.map(entry => entry.contents.path));
                if (contents?.path === item.contents.path) { setContents(next[0]?.contents ?? null); setPhase(null); }
              }}><X size={14}/></button>}</td>
            </tr>)}
          </tbody></table></div>
        </section>}
        {mode === 'contents' && contents && <DatabaseContents key={contents.path} data={contents} selected={contents.path === activePath ? analysis : null} active={contents.path === activePath} disabled={busy} onSelect={id => void viewDatabase(contents, id)} />}
        {message && <p role="status" className="text-sm">{message}</p>}
        {busy && !phase && <CoffeeLoader label={mode === 'contents' ? 'Ansicht wird geladen …' : 'Daten werden übertragen. Große Analysen können mehrere Minuten benötigen.'} />}
        {validation && <ValidationDetails report={validation} />}
        {error && <p role="alert" className="text-sm text-[var(--grid-danger)]">{error}</p>}
        <div className="flex justify-end gap-2">
          <AnimatedButton variant="secondary" disabled={busy} onClick={() => dialog.current?.close()}>{mode === 'contents' ? 'Close' : 'Cancel'}</AnimatedButton>
          {mode !== 'contents' && <AnimatedButton type="submit" loading={busy} disabled={mode === 'export' ? !destination.trim() : !path.trim() || (mode === 'import' && !archive.trim())}>{mode === 'export' ? 'Save archive' : mode === 'import' ? 'Restore and open' : 'Load database'}</AnimatedButton>}
        </div>
      </form>
    </dialog>
  </>;
}
