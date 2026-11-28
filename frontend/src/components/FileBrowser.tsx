import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { ArrowLeft, ArrowRight, ArrowUp, ChevronRight, Database, File, Folder, HardDrive, Pencil, RefreshCw } from 'lucide-react';
import api from '../api/client';
import { loadError } from '../util/loadError';
import { emptyHistory, fileSize, sortEntries, step, visit, type FileEntry, type FileListing, type History, type SortKey } from '../util/fileBrowser';
import CoffeeLoader from './ui/CoffeeLoader';

const MODIFIED = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const COLUMNS: [SortKey, string][] = [['name', 'Name'], ['modified', 'Date modified'], ['size', 'Size']];
const isDatabase = (name: string) => /\.(sqlite3?|db3?)$/i.test(name);

/**
 * A file manager for the folders of the PC the dashboard server runs on, as in Windows Explorer or a Linux file
 * manager: places and drives, back / forward / up, a path bar, and a sortable list. A click selects a file
 * (`onSelect`), a double click or Enter opens it (`onOpen`).
 */
export default function FileBrowser({ value, onSelect, onOpen, disabled = false }: {
  value: string; onSelect: (path: string) => void; onOpen: () => void; disabled?: boolean;
}) {
  const [listing, setListing] = useState<FileListing | null>(null);
  const [history, setHistory] = useState<History>(emptyHistory);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [allFiles, setAllFiles] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [filter, setFilter] = useState('');
  const [active, setActive] = useState<string | null>(null);
  const [address, setAddress] = useState<string | null>(null);
  const [sort, setSort] = useState<{ key: SortKey; descending: boolean }>({ key: 'name', descending: false });
  const request = useRef<AbortController | null>(null);
  const list = useRef<HTMLDivElement>(null);
  const select = useRef(onSelect);
  useEffect(() => { select.current = onSelect; });

  // The history changes only once a folder could be opened: a failed attempt leaves you where you are.
  const load = useCallback(async (path: string | null, options: { allFiles: boolean; hidden: boolean }, next?: History) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError('');
    try {
      const { data } = await api.get<FileListing>('/database/files', {
        params: { ...(path ? { path } : {}), all_files: options.allFiles, hidden: options.hidden }, signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      setListing(data);
      setHistory((current) => next ?? visit(current, data.path));
      setAddress(null);
      setFilter('');
      setActive(data.selected);
      if (data.selected) select.current(data.selected);
    } catch (failure) {
      if (!controller.signal.aborted) setError(loadError(failure).message);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load(null, { allFiles: false, hidden: false });
    return () => request.current?.abort();
  }, [load]);

  const options = { allFiles, hidden };
  const go = (path: string) => void load(path, options);
  const move = (delta: -1 | 1) => { const target = step(history, delta); if (target) void load(target.path, options, target.history); };
  const up = () => { if (listing?.parent) go(listing.parent); };
  const reload = (changed = options) => void load(listing?.path ?? null, changed, history.index < 0 ? undefined : history);

  const shown = useMemo(() => {
    const text = filter.trim().toLocaleLowerCase();
    const entries = (listing?.entries ?? []).filter((entry) => !text || entry.name.toLocaleLowerCase().includes(text));
    return sortEntries(entries, sort.key, sort.descending);
  }, [listing, filter, sort]);
  const highlighted = active ?? value;

  const choose = (entry: FileEntry) => {
    setActive(entry.path);
    if (entry.kind === 'file') onSelect(entry.path);
  };
  const open = (entry: FileEntry) => {
    if (entry.kind === 'folder') go(entry.path);
    else { choose(entry); onOpen(); }
  };

  function keys(event: KeyboardEvent<HTMLDivElement>) {
    const index = shown.findIndex((entry) => entry.path === highlighted);
    if (event.altKey && event.key === 'ArrowLeft') move(-1);
    else if (event.altKey && event.key === 'ArrowRight') move(1);
    else if (event.key === 'Backspace' || (event.altKey && event.key === 'ArrowUp')) up();
    else if (event.key === 'Enter') { if (index >= 0) open(shown[index]); }
    else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key) && shown.length) {
      const target = event.key === 'Home' ? 0 : event.key === 'End' ? shown.length - 1
        : Math.max(0, Math.min(shown.length - 1, index + (event.key === 'ArrowDown' ? 1 : -1)));
      choose(shown[target]);
      list.current?.querySelector(`[data-row="${target}"]`)?.scrollIntoView({ block: 'nearest' });
    } else return;
    event.preventDefault();
  }

  return <div className="file-browser" aria-label="File browser" role="group">
    <div className="file-browser__bar">
      <button type="button" className="ab-chip" aria-label="Back" title="Back (Alt + ←)" disabled={disabled || !step(history, -1)} onClick={() => move(-1)}><ArrowLeft size={16} /></button>
      <button type="button" className="ab-chip" aria-label="Forward" title="Forward (Alt + →)" disabled={disabled || !step(history, 1)} onClick={() => move(1)}><ArrowRight size={16} /></button>
      <button type="button" className="ab-chip" aria-label="Up one folder" title="Up one folder (Backspace)" disabled={disabled || !listing?.parent} onClick={up}><ArrowUp size={16} /></button>
      {address === null ? <nav className="file-browser__path" aria-label="Current folder">
        {listing?.crumbs.map((crumb, index) => <span key={crumb.path}>
          {index > 0 && <ChevronRight size={12} aria-hidden />}
          <button type="button" disabled={disabled} aria-current={crumb.path === listing.path ? 'location' : undefined} onClick={() => go(crumb.path)}>{crumb.name}</button>
        </span>)}
        <button type="button" className="file-browser__edit" aria-label="Type a path" title="Type a path" disabled={disabled} onClick={() => setAddress(listing?.path ?? '')}><Pencil size={13} /></button>
      </nav> : <input autoFocus className="grid-form-input file-browser__address" aria-label="Folder or file path" value={address} disabled={disabled}
        onChange={(event) => setAddress(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') { event.preventDefault(); go(address); }
          if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); setAddress(null); }
        }} />}
      <button type="button" className="ab-chip" aria-label="Refresh folder" title="Refresh" disabled={disabled || loading} onClick={() => reload()}><RefreshCw size={16} /></button>
      <input type="search" className="grid-form-input file-browser__filter" aria-label="Search this folder" placeholder="Search this folder" value={filter} disabled={disabled}
        onChange={(event) => setFilter(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault(); }} />
    </div>
    <div className="file-browser__body">
      <nav className="file-browser__places" aria-label="Places and drives">
        {listing?.places.map((place) => <button key={`${place.kind}|${place.label}|${place.path}`} type="button" disabled={disabled} title={place.path}
          aria-current={place.path === listing.path ? 'location' : undefined} onClick={() => go(place.path)}>
          {place.kind === 'drive' ? <HardDrive size={14} aria-hidden /> : <Folder size={14} aria-hidden />}<span>{place.label}</span>
        </button>)}
      </nav>
      <div className="file-browser__list" ref={list} tabIndex={disabled ? -1 : 0} onKeyDown={keys} aria-busy={loading}>
        <table>
          <thead><tr>{COLUMNS.map(([key, title]) => <th key={key} scope="col" aria-sort={sort.key === key ? (sort.descending ? 'descending' : 'ascending') : 'none'}>
            <button type="button" onClick={() => setSort({ key, descending: sort.key === key && !sort.descending })}>{title}{sort.key === key ? (sort.descending ? ' ▼' : ' ▲') : ''}</button>
          </th>)}</tr></thead>
          <tbody>{shown.map((entry, index) => <tr key={entry.path} data-row={index} data-kind={entry.kind} aria-selected={entry.path === highlighted}
            onClick={() => { if (!disabled) { choose(entry); list.current?.focus(); } }} onDoubleClick={() => { if (!disabled) open(entry); }}>
            <td><span>{entry.kind === 'folder' ? <Folder size={15} aria-hidden /> : isDatabase(entry.name) ? <Database size={15} aria-hidden /> : <File size={15} aria-hidden />}{entry.name}</span></td>
            <td>{MODIFIED.format(entry.modified * 1000)}</td>
            <td>{fileSize(entry.size)}</td>
          </tr>)}</tbody>
        </table>
        {listing && !shown.length && <p className="file-browser__empty">{filter ? 'Nothing matches the search.' : allFiles ? 'This folder is empty.' : 'No folders or database files here.'}</p>}
        {loading && !listing && <CoffeeLoader size="md" label="Loading folder …" />}
      </div>
    </div>
    <div className="file-browser__options">
      <label><input type="checkbox" checked={allFiles} disabled={disabled} onChange={(event) => { setAllFiles(event.target.checked); reload({ allFiles: event.target.checked, hidden }); }} /> Show all files</label>
      <label><input type="checkbox" checked={hidden} disabled={disabled} onChange={(event) => { setHidden(event.target.checked); reload({ allFiles, hidden: event.target.checked }); }} /> Show hidden items</label>
      <span>{shown.length} item{shown.length === 1 ? '' : 's'}</span>
    </div>
    {error && <p role="alert" className="text-sm text-[var(--grid-danger)]">{error}</p>}
  </div>;
}
