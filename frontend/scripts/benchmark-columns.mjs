// Node/V8 decoding only. Browser fetch, rendering and Arrow IPC decoding are measured separately.
import { readFileSync, writeFileSync } from 'node:fs';
import { performance } from 'node:perf_hooks';
import { decodeColumns } from '../src/util/columnar.ts';

const [folder,out,repeatsArg='7'] = process.argv.slice(2);
const repeats=Number(repeatsArg), results=[];
for (const mode of ['columns','json']) {
  const file=readFileSync(`${folder}/${mode}/${mode}.bin`);
  const buffer=file.buffer.slice(file.byteOffset,file.byteOffset+file.byteLength);
  const text=mode==='json'?new TextDecoder().decode(buffer):null;
  const samples=[];
  let decoded;
  for(let i=0;i<repeats;i++) {
    const start=performance.now();
    decoded=mode==='columns'?decodeColumns(buffer):JSON.parse(text);
    samples.push(performance.now()-start);
  }
  const length=mode==='columns'?decoded.columns.v.values.length:decoded.columns.v.length;
  const values=mode==='columns'?decoded.columns.v.values:decoded.columns.v;
  results.push({format:mode,values:length,samples_ms:samples,first_values:Array.from(values.slice(0,5)),
    input_bytes:buffer.byteLength,typed_view:mode==='columns'&&decoded.columns.v.values.buffer===buffer});
}
if(results[0].values!==results[1].values) throw new Error('Decoded shapes differ');
writeFileSync(out,JSON.stringify({mode:'Node/V8 decode, preloaded bytes/text; excludes UTF-8 conversion, HTTP and GPU rendering',results},null,2)+'\n');
console.log(JSON.stringify(results.map(({format,samples_ms})=>({format,samples_ms}))));
