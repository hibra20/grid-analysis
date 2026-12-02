export const LIBRARY_KEY = 'gridlens-database-library-v1';

export function databaseName(path: string): string {
  return (path.split(/[\\/]/).at(-1) ?? path).replace(/\.(sqlite3?|db)$/i, '');
}

export function libraryPaths(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(LIBRARY_KEY) ?? '[]');
    return Array.isArray(saved) ? [...new Set(saved.filter((path): path is string => typeof path === 'string' && path.length > 0 && path.length <= 4096))] : [];
  } catch { return []; }
}

export function rememberLibraryPaths(paths: string[]) {
  try { localStorage.setItem(LIBRARY_KEY, JSON.stringify([...new Set(paths)])); } catch { /* Loaded entries remain available in the current page. */ }
}
