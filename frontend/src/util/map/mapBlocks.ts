import { decodeColumns, type ColumnarData } from '../columnar.ts';

export interface MapColumns { m: Int32Array; lo: Float64Array; up: Float64Array; units?: (string|null)[] }
export interface MapFrame extends MapColumns {
  scenario_id: string; t: number; in_window: boolean;
  v: Float64Array; valid: Uint8Array | null; quality: Uint8Array; planned: Uint8Array;
}
export interface BlockTiming { requestMs: number; decodeMs: number; mappingMs: number; cacheHit: boolean; bytes: number }
interface Block { payload: ColumnarData; layout: MapColumns; times: number[]; scenario: string; next: number | null; weight: number; timing: BlockTiming }
type FetchBlock = (scenario: string, t: number, layout: string | undefined, signal: AbortSignal) => Promise<ArrayBuffer>;
const aborted = () => new DOMException('Request aborted', 'AbortError');

/** A map instance owns one byte-bounded LRU. Filters and display settings do not change its numeric context. */
export class MapBlockCache {
  private blocks = new Map<string, Block>();
  private pending = new Map<string, { controller: AbortController; users: number; promise: Promise<Block> }>();
  private layout: { token: string; columns: MapColumns } | null = null;
  private bytes = 0;
  private generation = 0;
  private fetcher: FetchBlock;
  readonly maxBytes: number;
  constructor(fetcher: FetchBlock, maxBytes = 32 * 1024 * 1024) { this.fetcher = fetcher; this.maxBytes = maxBytes; }

  clear() {
    this.generation++;
    for (const pending of this.pending.values()) pending.controller.abort();
    this.pending.clear(); this.blocks.clear(); this.layout = null; this.bytes = 0;
  }
  info() { return { bytes: this.bytes, entries: this.blocks.size, pending: this.pending.size }; }

  async load(scenario: string, t: number, signal: AbortSignal): Promise<{ frame: MapFrame; next: number | null; timing: BlockTiming }> {
    if (signal.aborted) throw aborted();
    for (const [key, block] of this.blocks) {
      if (block.scenario === scenario && block.times.includes(t)) {
        this.blocks.delete(key); this.blocks.set(key, block);
        return this.frame(block, t, true);
      }
    }
    const key = JSON.stringify([scenario, t]);
    let pending = this.pending.get(key);
    if (!pending || pending.controller.signal.aborted) {
      const controller = new AbortController(), generation = this.generation;
      const previous = this.layout;
      const started = performance.now();
      const promise = this.fetcher(scenario, t, previous?.token, controller.signal).then(buffer => {
        if (controller.signal.aborted || generation !== this.generation) throw aborted();
        const received = performance.now(), payload = decodeColumns(buffer), decoded = performance.now();
        const { meta, columns: c } = payload;
        const count = meta.elements, steps = meta.steps;
        if (meta.kind !== 'map_block' || meta.scenario_id !== scenario || meta.order !== 'time,element' ||
            !Number.isSafeInteger(count) || Number(count) < 0 || !Number.isSafeInteger(steps) || Number(steps) < 1 || Number(steps) > 24 ||
            !(c.t?.values instanceof BigInt64Array) || !(c.v?.values instanceof Float64Array) ||
            !(c.q?.values instanceof Uint8Array) || !(c.planned?.values instanceof Uint8Array) ||
            c.t.values.length !== steps || c.v.values.length !== Number(count)*Number(steps) ||
            c.q.values.length !== c.v.values.length || c.planned.values.length !== c.v.values.length) throw new Error('Invalid map block');
        let layout = previous && previous.token === meta.layout ? previous.columns : null;
        if (c.m && c.lo && c.up) {
          if (!(c.m.values instanceof Int32Array) || !(c.lo.values instanceof Float64Array) || !(c.up.values instanceof Float64Array) ||
              [c.m, c.lo, c.up].some(column => column.values.length !== count)) throw new Error('Invalid map layout');
          // Static columns get a compact allocation once; they do not retain the first large response buffer.
          const m = c.m.values.slice(), lo = c.lo.values.slice(), up = c.up.values.slice();
          for (let i=0; i<m.length; i++) {
            if (c.m.valid && !c.m.valid[i]) m[i] = -1;
            if (c.lo.valid && !c.lo.valid[i]) lo[i] = NaN;
            if (c.up.valid && !c.up.valid[i]) up[i] = NaN;
          }
          const units=Array.isArray(meta.metrics)?meta.metrics.map(metric=>metric&&typeof metric==='object'&&'unit' in metric&&typeof metric.unit==='string'?metric.unit:null):[];
          layout = { m, lo, up, units };
        }
        if (!layout || layout.m.length !== count || typeof meta.layout !== 'string') throw new Error('Missing map layout');
        const times = Array.from(c.t.values, Number);
        if (!times.every(Number.isSafeInteger) || new Set(times).size !== times.length || !times.includes(t)) throw new Error('Invalid map clock');
        const next = meta.next_t;
        if (next !== null && (!Number.isSafeInteger(next) || Number(next) <= times[times.length-1])) throw new Error('Invalid next block');
        this.layout = { token: meta.layout, columns: layout };
        const block: Block = { payload, layout, times, scenario, next: next as number | null,
          weight: payload.bytes + layout.m.byteLength + layout.lo.byteLength + layout.up.byteLength,
          timing: { requestMs: received-started, decodeMs: decoded-received, mappingMs: performance.now()-decoded, cacheHit: false, bytes: buffer.byteLength } };
        if (block.weight <= this.maxBytes) {
          this.blocks.set(key, block); this.bytes += block.weight;
          while (this.bytes > this.maxBytes) {
            const oldest = this.blocks.keys().next().value!;
            this.bytes -= this.blocks.get(oldest)!.weight; this.blocks.delete(oldest);
          }
        }
        return block;
      }).finally(() => { if (this.pending.get(key)?.promise === promise) this.pending.delete(key); });
      pending = { controller, users: 0, promise }; this.pending.set(key, pending);
    }
    const request = pending;
    request.users++;
    const block = await new Promise<Block>((resolve, reject) => {
      const cancel = () => reject(aborted());
      signal.addEventListener('abort', cancel, { once: true });
      request.promise.then(resolve, reject).finally(() => signal.removeEventListener('abort', cancel));
    }).finally(() => { if (--request.users === 0 && this.pending.get(key) === request) request.controller.abort(); });
    if (signal.aborted) throw aborted();
    return this.frame(block, t, false);
  }

  private frame(block: Block, t: number, cacheHit: boolean) {
    const n = block.layout.m.length, start = block.times.indexOf(t)*n;
    const c = block.payload.columns;
    const planned = (c.planned.values as Uint8Array).subarray(start,start+n);
    return { frame: { ...block.layout, t, scenario_id: block.scenario, in_window: planned.some(Boolean),
      v: (c.v.values as Float64Array).subarray(start,start+n), valid: c.v.valid?.subarray(start,start+n) ?? null,
      quality: (c.q.values as Uint8Array).subarray(start,start+n), planned }, next: block.next,
      timing: cacheHit ? { requestMs: 0, decodeMs: 0, mappingMs: 0, cacheHit, bytes: 0 } : block.timing };
  }
}
