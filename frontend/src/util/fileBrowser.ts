// The file browser of "Open SQLite": visited folders (back / forward), sorting and sizes.

export interface FileEntry { name: string; path: string; kind: 'folder' | 'file'; size: number | null; modified: number }
export interface Place { label: string; path: string; kind: 'place' | 'drive' }
export interface FileListing {
  path: string;
  parent: string | null;
  selected: string | null;
  crumbs: { name: string; path: string }[];
  places: Place[];
  entries: FileEntry[];
}

export interface History { paths: string[]; index: number }
export const emptyHistory: History = { paths: [], index: -1 };

export function visit(history: History, path: string): History {
  if (history.paths[history.index] === path) return history;
  const paths = [...history.paths.slice(0, history.index + 1), path];
  return { paths, index: paths.length - 1 };
}

/** One folder back (-1) or forward (1); null at either end. */
export function step(history: History, delta: -1 | 1): { path: string; history: History } | null {
  const index = history.index + delta;
  const path = history.paths[index];
  return path === undefined ? null : { path, history: { paths: history.paths, index } };
}

export function fileSize(bytes: number | null): string {
  if (bytes === null) return '';
  let value = bytes;
  let unit = 0;
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++; }
  return `${unit ? value.toFixed(1) : value} ${units[unit]}`;
}

export type SortKey = 'name' | 'modified' | 'size';
const names = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });

export function sortEntries(entries: FileEntry[], key: SortKey, descending: boolean): FileEntry[] {
  const direction = descending ? -1 : 1;
  return [...entries].sort((a, b) => {
    if (a.kind !== b.kind) return a.kind === 'folder' ? -1 : 1;
    const difference = key === 'name' ? 0 : (a[key] ?? 0) - (b[key] ?? 0);
    return difference ? difference * direction : names.compare(a.name, b.name) * (key === 'name' ? direction : 1);
  });
}
