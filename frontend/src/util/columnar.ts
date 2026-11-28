/** Numeric protocol v1: aligned little-endian buffers and independent byte validity. */
export type NumericArray = Float64Array | BigInt64Array | Int32Array | Uint8Array;
export interface NumericColumn { values: NumericArray; valid: Uint8Array | null }
export interface ColumnarData { meta: Record<string, unknown>; columns: Record<string, NumericColumn>; bytes: number }
const align = (n: number) => Math.ceil(n / 8) * 8;

export function decodeColumns(buffer: ArrayBuffer): ColumnarData {
  const view = new DataView(buffer);
  if (buffer.byteLength < 8 || view.getUint32(0, true) !== 0x31434c47) throw new Error('Unknown numeric protocol');
  if (new Uint8Array(new Uint16Array([1]).buffer)[0] !== 1) throw new Error('Little-endian Typed Arrays required');
  const length = view.getUint32(4, true);
  if (length > buffer.byteLength - 8) throw new Error('Truncated numeric header');
  const header = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(new Uint8Array(buffer, 8, length)));
  if (header.version !== 1 || !header.meta || typeof header.meta !== 'object' || Array.isArray(header.meta) || !Array.isArray(header.columns)) throw new Error('Invalid numeric header');
  const columns: Record<string, NumericColumn> = Object.create(null);
  let at = align(8 + length);
  for (const column of header.columns) {
    const { name, type, length: n, bytes, validity_bytes: validBytes } = column;
    const width = type === 'f64' || type === 'i64' ? 8 : type === 'i32' ? 4 : type === 'u8' ? 1 : 0;
    if (typeof name !== 'string' || Object.hasOwn(columns, name) || !width || !Number.isSafeInteger(n) || n < 0 ||
        bytes !== n * width || (validBytes !== 0 && validBytes !== n) || at + align(bytes) + align(validBytes) > buffer.byteLength) {
      throw new Error('Invalid numeric column');
    }
    const values = type === 'f64' ? new Float64Array(buffer, at, n) : type === 'i64' ? new BigInt64Array(buffer, at, n)
      : type === 'i32' ? new Int32Array(buffer, at, n) : new Uint8Array(buffer, at, n);
    at += align(bytes);
    const valid = validBytes ? new Uint8Array(buffer, at, n) : null;
    if (valid?.some(v => v !== 0 && v !== 1)) throw new Error('Invalid validity byte');
    at += align(validBytes);
    columns[name] = { values, valid };
  }
  if (at !== buffer.byteLength) throw new Error('Unexpected numeric bytes');
  return { meta: header.meta, columns, bytes: buffer.byteLength };
}
