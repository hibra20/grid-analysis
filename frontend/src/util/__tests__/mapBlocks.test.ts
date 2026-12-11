import assert from 'node:assert/strict';
import { test } from 'node:test';
import { decodeColumns } from '../columnar.ts';
import { MapBlockCache } from '../map/mapBlocks.ts';

function fixture(scenario = 's', times = [0,3600], includeLayout = true): ArrayBuffer {
  const arrays = { t: new BigInt64Array(times.map(BigInt)), v: new Float64Array(times.flatMap(() => [0,1.2345678901234567])),
    q: new Uint8Array(times.length*2), planned: new Uint8Array(times.length*2),
    ...(includeLayout ? { m: new Int32Array([0,1]), lo: new Float64Array([0,.9]), up: new Float64Array([100,1.1]) } : {}) };
  const columns = Object.entries(arrays).map(([name,array]) => ({ name, type: array instanceof Float64Array ? 'f64'
    : array instanceof BigInt64Array ? 'i64' : array instanceof Int32Array ? 'i32' : 'u8',
    length: array.length, bytes: array.byteLength, validity_bytes: 0 }));
  const header = new TextEncoder().encode(JSON.stringify({ version: 1, meta: { kind:'map_block',scenario_id:scenario,
    layout:scenario,steps:times.length,elements:2,next_t:7200,order:'time,element',...(includeLayout?{metrics:[{unit:'%'},{unit:'kV'}]}:{}) }, columns }));
  const align = (n:number) => Math.ceil(n/8)*8;
  const size = align(8+header.length) + Object.values(arrays).reduce((n,array)=>n+align(array.byteLength),0);
  const buffer = new ArrayBuffer(size), view = new DataView(buffer);
  view.setUint32(0,0x31434c47,true); view.setUint32(4,header.length,true);
  new Uint8Array(buffer,8,header.length).set(header);
  let at = align(8+header.length);
  for (const array of Object.values(arrays)) { new Uint8Array(buffer,at,array.byteLength).set(new Uint8Array(array.buffer)); at+=align(array.byteLength); }
  return buffer;
}

test('decoder uses views of the original bytes and rejects malformed payloads',()=>{
  const buffer = fixture(), decoded = decodeColumns(buffer);
  assert.equal(decoded.columns.v.values.buffer,buffer);
  assert.equal(decoded.columns.v.values[1],1.2345678901234567);
  assert.throws(()=>decodeColumns(buffer.slice(0,-1)));
  const wrong = buffer.slice(0); new DataView(wrong).setUint32(0,0);
  assert.throws(()=>decodeColumns(wrong));
  const extra = new Uint8Array(buffer.byteLength+8); extra.set(new Uint8Array(buffer));
  assert.throws(()=>decodeColumns(extra.buffer));
});

test('adjacent times reuse the same buffers; scenarios and cleared contexts cannot reuse them',async()=>{
  let calls=0;
  const cache = new MapBlockCache(async scenario=>{ calls++; return fixture(scenario); });
  const signal = new AbortController().signal;
  const first=await cache.load('s',0,signal), next=await cache.load('s',3600,signal);
  assert.equal(calls,1); assert.equal(next.frame.v.buffer,first.frame.v.buffer);
  assert.equal(next.timing.cacheHit,true); assert.equal(first.frame.v[0],0);
  assert.deepEqual(first.frame.units,['%','kV']);assert.deepEqual(next.frame.units,first.frame.units);
  await cache.load('other',0,signal); assert.equal(calls,2);
  cache.clear(); await cache.load('s',0,signal); assert.equal(calls,3);
});

test('byte budget evicts and never retains an oversized block',async()=>{
  const cache = new MapBlockCache(async s=>fixture(s),fixture().byteLength+40);
  const signal=new AbortController().signal;
  await cache.load('s',0,signal); await cache.load('x',0,signal);
  assert.equal(cache.info().entries,1); assert.ok(cache.info().bytes<=cache.maxBytes);
  const tiny=new MapBlockCache(async s=>fixture(s),1);
  await tiny.load('s',0,signal); assert.equal(tiny.info().bytes,0);
});

test('coalesced callers cancel independently and a cleared request cannot fill a new cache generation',async()=>{
  let finish: (buffer:ArrayBuffer)=>void=()=>{};
  const cache = new MapBlockCache(()=>new Promise(resolve=>{finish=resolve;}));
  const a=new AbortController(),b=new AbortController();
  const first=cache.load('s',0,a.signal),second=cache.load('s',0,b.signal);
  a.abort(); await assert.rejects(first,{name:'AbortError'});
  finish(fixture()); await second;
  assert.equal(cache.info().entries,1);
  cache.clear();
  const late=cache.load('s',0,new AbortController().signal);
  cache.clear(); finish(fixture());
  await assert.rejects(late,{name:'AbortError'}); assert.equal(cache.info().entries,0);
});

test('missing or inconsistent layout and clock data fail instead of assigning values to other elements',async()=>{
  const signal=new AbortController().signal;
  const missing = new MapBlockCache(async()=>fixture('s',[0],false));
  await assert.rejects(missing.load('s',0,signal),/layout/);
  const mismatch = new MapBlockCache(async()=>fixture('other'));
  await assert.rejects(mismatch.load('s',0,signal),/Invalid map block/);
  const noTime = new MapBlockCache(async()=>fixture('s',[3600]));
  await assert.rejects(noTime.load('s',0,signal),/clock/);
});
