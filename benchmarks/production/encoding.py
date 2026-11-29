"""Compare identical native numeric columns as JSON, Arrow IPC and browser buffers.

Uses the existing 50,000-asset/200,000-series benchmark. Only a 24-hour window is read;
raw files and SQLite metadata are never changed. Static layout metadata is excluded equally.
"""

import argparse
import gzip
import hashlib
import json
import resource
import subprocess
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))


def trial(data, mode, repeats, work):
    import duckdb
    import pyarrow as pa
    import pyarrow.compute as pc
    from app.simulation.columnar import encode
    manifest=json.loads((data/'manifest.json').read_text())
    file=data/Path(manifest['database']).with_suffix('.values')/manifest['parquet']
    start=manifest['start']
    began=time.perf_counter()
    with duckdb.connect(config={'threads':4,'memory_limit':'512MB','temp_directory':str(work/'spill')}) as con:
        table=con.sql('SELECT series_id,t,value FROM read_parquet(?) WHERE t>=? AND t<? ORDER BY t,series_id',
                      params=[str(file),start,start+24*3600]).to_arrow_table()
    read_s=time.perf_counter()-began
    count=manifest['series']*24
    if table.num_rows!=count:
        raise ValueError('The benchmark must contain all series at 24 study times')
    value=table['value']
    quality=pc.cast(pc.fill_null(pc.if_else(pc.is_finite(value),0,1),1),pa.uint8())
    meta={'order': 'time,series','elements': manifest['elements'],'series': manifest['series'],'steps': 24,
              'times': [start+i*3600 for i in range(24)],'layout': 'static source series in ID order',
              'source_values': manifest['values'],'quality': ['value','invalid_or_missing']}
    payload=pa.table({'v':value,'q':quality}).replace_schema_metadata({b'gridlens':json.dumps(meta).encode()})
    samples=[]
    for _ in range(repeats):
        began,cpu=time.perf_counter(),time.process_time()
        if mode=='columns':
            body=encode(meta,{'v':value,'q':quality})
        elif mode=='arrow':
            sink=pa.BufferOutputStream()
            with pa.ipc.new_stream(sink,payload.schema) as writer:
                writer.write_table(payload)
            body=sink.getvalue().to_pybytes()
        else:
            body=json.dumps({'meta':meta,'columns':{'v':value.to_pylist(),'q':quality.to_pylist()}},
                            allow_nan=False,separators=(',',':')).encode()
        seconds=time.perf_counter()-began
        cpu_s=time.process_time()-cpu
        compressed_at=time.perf_counter(); zipped=gzip.compress(body,compresslevel=3,mtime=0)
        samples.append({'serialize_s': seconds,'cpu_s': cpu_s,'raw_bytes': len(body),'gzip_bytes': len(zipped),'gzip_s': time.perf_counter()-compressed_at})
    peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    work.mkdir(parents=True,exist_ok=True)
    (work/(mode+'.bin')).write_bytes(body)
    # A source fingerprint independent of its wire representation; Float64 bits and validity stay separate.
    dense=value.combine_chunks()
    signature=hashlib.sha256(memoryview(dense.buffers()[1])).hexdigest()
    return {'format': mode,'read_query_arrow_s': read_s,'values': count,'source_values': manifest['values'],
                'source_float64_sha256': signature,'nulls': value.null_count,'samples': samples,
                'peak_rss_bytes': peak if sys.platform=='darwin' else peak*1024}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,default=ROOT/'benchmarks/rust-vs-python/.data/full')
    parser.add_argument('--work',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--repeats',type=int,default=3)
    args=parser.parse_args()
    args.work.mkdir(parents=True,exist_ok=False)
    report={'mode':'identical dense native values; same static layout reference; fresh process per encoding; gzip level 3','formats':[]}
    for mode in ('columns','arrow','json'):
        done=subprocess.run([sys.executable,__file__,'--child',str(args.data.resolve()),mode,str(args.repeats),str(args.work/mode)],
                            text=True,capture_output=True,check=True)
        entry=json.loads(done.stdout.splitlines()[-1]); report['formats'].append(entry)
        args.out.parent.mkdir(parents=True,exist_ok=True); args.out.write_text(json.dumps(report,indent=2)+'\n')
        print(mode,entry['samples'],flush=True)
    assert len({r['source_float64_sha256'] for r in report['formats']})==1


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--child':
        print(json.dumps(trial(Path(sys.argv[2]),sys.argv[3],int(sys.argv[4]),Path(sys.argv[5]))))
    else:
        main()
