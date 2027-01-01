import api from './client';
import { clearCache } from './cache';
import type { DrawAnswer, View } from '../cgmes/messages';
import { cgmesName } from '../util/map/cgmesFiles';

interface Generated { network: unknown; ids: Record<string, string[]>; notes: string[]; stations_without_transformer: number }
export interface CgmesResult { maps: string[]; notes: string[]; withoutTransformer: number }

function draw(network: unknown, progress: (share: number) => void, signal: AbortSignal): Promise<Partial<Record<View, string>>> {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL('../cgmes/drawWorker.ts', import.meta.url), { type: 'module' });
    const end = () => { worker.terminate(); signal.removeEventListener('abort', abort); };
    const abort = () => { end(); reject(new DOMException('Abgebrochen', 'AbortError')); };
    signal.addEventListener('abort', abort);
    worker.onmessage = ({ data }: MessageEvent<DrawAnswer>) => {
      if ('progress' in data) { progress(data.progress); return; }
      end();
      if ('error' in data) reject(new Error(data.error)); else resolve(data.views);
    };
    worker.onerror = () => { end(); reject(new Error('Das Netz konnte nicht gezeichnet werden.')); };
    worker.postMessage(network);
  });
}

/** CGMES files → network (server) → drawings (this browser) → maps in the map folder, linked by mRID. */
export async function importCgmes(files: readonly File[], tell: (step: string) => void, signal: AbortSignal): Promise<CgmesResult> {
  const body = new FormData();
  for (const file of files) body.append('files', file, file.name);
  tell('CGMES wird gelesen …');
  // No time limit: a national data set takes longer than any sensible default.
  const { data } = await api.post<Generated>('/cgmes/network', body, { signal, timeout: 0 });
  tell('Netz wird gezeichnet …');
  const views = await draw(data.network, (share) => tell(`Single Line wird angeordnet … ${Math.round(share * 100)} %`), signal);
  tell('Karten werden gespeichert …');
  const saved = await api.post<{ maps: string[] }>('/cgmes/maps', { name: cgmesName(files.map((file) => file.name)), views, ids: data.ids }, { signal, timeout: 0 });
  clearCache();
  return { maps: saved.data.maps, notes: data.notes, withoutTransformer: data.stations_without_transformer };
}
