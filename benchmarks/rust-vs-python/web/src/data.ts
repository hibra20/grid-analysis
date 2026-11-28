// Requests and decoding, identical for both backends; every step is timed.

export type Column = ArrayLike<number | null> | string[];
export interface Payload { meta: Record<string, any>; columns: Record<string, any> }
export interface Timed extends Payload {
  requestMs: number; // request sent until the last byte arrived
  decodeMs: number;
  bytes: number; // body size
  server: Record<string, number>;
}

export const settings = { api: '', format: 'binary', impl: 'columnar' };

export function parseServerTiming(header: string | null): Record<string, number> {
  const result: Record<string, number> = {};
  for (const part of (header ?? '').split(',')) {
    const [name, duration] = part.trim().split(';dur=');
    if (name && duration) result[name] = Number(duration);
  }
  return result;
}

const text = new TextDecoder();

export function decodeBinary(buffer: ArrayBuffer): Payload {
  const length = new DataView(buffer).getUint32(4, true);
  const header = JSON.parse(text.decode(new Uint8Array(buffer, 8, length)));
  let at = Math.ceil((8 + length) / 8) * 8;
  const columns: Record<string, any> = {};
  for (const column of header.columns) {
    // Typed views on the response buffer: no copy. NaN stands for NULL.
    columns[column.name] = column.type === 'f64' ? new Float64Array(buffer, at, column.length)
      : column.type === 'i32' ? new Int32Array(buffer, at, column.length)
        : column.type === 'i64' ? Array.from(new BigInt64Array(buffer, at, column.length), Number)
          : JSON.parse(text.decode(new Uint8Array(buffer, at, column.bytes)));
    at += Math.ceil(column.bytes / 8) * 8;
  }
  return { meta: header.meta, columns };
}

export async function load(path: string, signal?: AbortSignal): Promise<Timed> {
  const url = `${settings.api}${path}${path.includes('?') ? '&' : '?'}format=${settings.format}&impl=${settings.impl}`;
  const started = performance.now();
  const response = await fetch(url, { signal, cache: 'no-store' });
  if (!response.ok) throw new Error(`${response.status} ${url}`);
  const buffer = await response.arrayBuffer();
  const received = performance.now();
  const payload: Payload = settings.format === 'binary' ? decodeBinary(buffer) : JSON.parse(text.decode(buffer));
  return {
    ...payload, requestMs: received - started, decodeMs: performance.now() - received, bytes: buffer.byteLength,
    server: parseServerTiming(response.headers.get('server-timing')),
  };
}

export const frame = () => new Promise<number>((done) => requestAnimationFrame(done));
/** Resolves once the changes made now have been painted (the frame after the next one has started). */
export const painted = async () => { await frame(); await frame(); };
