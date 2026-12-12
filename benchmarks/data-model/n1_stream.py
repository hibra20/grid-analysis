"""Bounded n-1 storage trial: compact keys, native cells, presence tables and file-bundle recovery.

This is a storage experiment, not an importable Multi-Source Intelligence Dashboard archive or a database migration.
The source is read-only. Each scale runs in a fresh process; all raw facts are compared after decoding.
"""

import argparse
import hashlib
import json
import resource
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

BATCH = 50_000
FACTS = ('result_values','result_pairs','result_time_columns','result_times','n1_hourly')
META = ('result_columns','contingencies','n1_columns','n1_pairs')
CONTINGENCIES = ('contingency_id','low_contingency','high_contingency')


def digest(file):
    with file.open('rb') as handle:
        return hashlib.file_digest(handle,'sha256').hexdigest()


def batches(db, table, result):
    fields = db.execute(f'PRAGMA table_info("{table}")').fetchall()
    schema = pa.schema([(r[1],pa.int64() if r[2]=='INTEGER' else pa.float64() if r[2]=='REAL' else pa.string()) for r in fields])
    # Native key order bounds SQLite's work too; no full sweep is sorted or loaded into Python.
    keys = [r[1] for r in sorted(fields,key=lambda r:r[5]) if r[5] and r[1]!='result_id']
    order = ' ORDER BY '+','.join(keys) if keys else ''
    cursor = db.execute(f'SELECT * FROM {table} WHERE result_id=?'+order,(result,))
    while rows := cursor.fetchmany(BATCH):
        yield pa.Table.from_arrays([pa.array(c,f.type) for c,f in zip(zip(*rows),schema)],schema=schema)


def compact(table, contingencies, states):
    for name in CONTINGENCIES + ('state',):
        if name not in table.column_names:
            continue
        dictionary = states if name=='state' else contingencies
        encoded = pc.index_in(table[name],value_set=pa.array(dictionary,pa.string()))
        if pc.any(pc.and_(pc.is_valid(table[name]),pc.is_null(encoded))).as_py():
            raise ValueError('Unknown native key: '+name)
        table = table.set_column(table.schema.get_field_index(name),name,pc.cast(encoded,pa.int32()))
    return table.drop(['result_id'])


def expanded(table, result, contingencies, states):
    for name in CONTINGENCIES + ('state',):
        if name in table.column_names:
            dictionary = states if name=='state' else contingencies
            table = table.set_column(table.schema.get_field_index(name),name,pc.take(pa.array(dictionary,pa.string()),table[name]))
    return table.add_column(0,'result_id',pa.repeat(pa.scalar(result),table.num_rows))


def trial(database, work, scale):
    began, cpu = time.perf_counter(), time.process_time()
    work.mkdir(parents=True,exist_ok=False)
    folder = work/'written'; folder.mkdir()
    files, row_counts = [], {}
    with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA cache_size=-8192')
        db.execute('PRAGMA temp_store=FILE')
        results = [r[0] for r in db.execute("SELECT id FROM assessment_results WHERE kind IN ('n-1',\"(n-1)'\") ORDER BY id")]
        states = [r[0] for r in db.execute('SELECT DISTINCT state FROM result_values ORDER BY state')]
        low,high = db.execute('SELECT MIN(t),MAX(t) FROM result_times').fetchone()
        span = (high-low+3600) if low is not None else 3600
        manifest = {'format':'gridlens.n1-storage-trial','scale':scale,'native_states':states,'results':{},'files':files}
        for index,result in enumerate(results):
            contingencies = list(dict.fromkeys(['']+[r[0] for r in db.execute('SELECT id FROM contingencies WHERE result_id=? ORDER BY id',(result,))]))
            manifest['results'][result] = contingencies
            for table in FACTS+META:
                file = folder/f'{index}.{table}.parquet'
                writer, count = None,0
                try:
                    for part in range(scale if table in FACTS else 1):
                        for original in batches(db,table,result):
                            if part and 't' in original.column_names:
                                original = original.set_column(original.schema.get_field_index('t'),'t',pc.add(original['t'],part*span))
                            packed = compact(original,contingencies,states) if table in FACTS else original.drop(['result_id'])
                            if writer is None:
                                writer = pq.ParquetWriter(file,packed.schema,compression='zstd',write_statistics=True)
                            writer.write_table(packed,row_group_size=BATCH)
                            count += packed.num_rows
                finally:
                    if writer is not None:
                        writer.close()
                if writer is not None:
                    files.append({'file':file.name,'table':table,'result':result,'rows':count,'sha256':digest(file),'bytes':file.stat().st_size})
                    row_counts[table] = row_counts.get(table,0)+count
        (folder/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        write_s = time.perf_counter()-began
        write_cpu = time.process_time()-cpu
        write_peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        verify_started = time.perf_counter()
        for entry in files:
            result,table = entry['result'],entry['table']
            reader = pq.ParquetFile(folder/entry['file']).iter_batches(batch_size=BATCH)
            checked=0
            for part in range(scale if table in FACTS else 1):
                for original in batches(db,table,result):
                    if part and 't' in original.column_names:
                        original = original.set_column(original.schema.get_field_index('t'),'t',pc.add(original['t'],part*span))
                    # Parquet may coalesce a short final batch across scale boundaries; compare bounded slices.
                    remaining=original.num_rows
                    pieces=[]
                    while remaining:
                        if checked==0:
                            current=pa.Table.from_batches([next(reader)])
                        take=min(remaining,current.num_rows-checked)
                        pieces.append(current.slice(checked,take)); remaining-=take; checked+=take
                        if checked==current.num_rows: checked=0
                    packed=pa.concat_tables(pieces)
                    decoded=expanded(packed,result,manifest['results'][result],states) if table in FACTS else packed.add_column(0,'result_id',pa.repeat(pa.scalar(result),packed.num_rows))
                    if not original.equals(decoded.select(original.column_names)):
                        raise AssertionError(f'Native facts differ: {result}/{table}')
            if checked or next(reader,None) is not None:
                raise AssertionError('Unexpected extra restored rows')
        verify_s=time.perf_counter()-verify_started
    copy_started=time.perf_counter()
    shutil.copytree(folder,work/'archive')
    archive_s=time.perf_counter()-copy_started
    restore_started=time.perf_counter()
    shutil.copytree(work/'archive',work/'restored')
    for entry in files:
        if digest(work/'restored'/entry['file']) != entry['sha256']:
            raise AssertionError('File-bundle recovery differs')
    return {'scale': scale,'rows': row_counts,'bytes': sum(e['bytes'] for e in files),'write_s': write_s,'write_cpu_s': write_cpu,
                'write_peak_rss_bytes': write_peak if sys.platform=='darwin' else write_peak*1024,
                'full_native_equivalence': True,'verify_s': verify_s,'archive_copy_s': archive_s,'restore_copy_verify_s': time.perf_counter()-restore_started,
                'scope': 'streamed n-1 facts/metadata and byte-identical file-bundle recovery; no application database restore','batch_rows': BATCH}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database',type=Path)
    parser.add_argument('--work',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--scales',type=int,nargs='+',default=[1,4])
    args=parser.parse_args()
    args.work.mkdir(parents=True,exist_ok=False)
    report={'mode':'storage experiment, fresh process per scale; scale repeats native values at shifted study times','runs':[]}
    for scale in args.scales:
        if scale<1: parser.error('scales must be positive')
        done=subprocess.run([sys.executable,__file__,'--child',str(args.database.resolve()),str(args.work/f'scale{scale}'),str(scale)],
                            capture_output=True,text=True,check=True)
        result=json.loads(done.stdout.splitlines()[-1]); report['runs'].append(result)
        args.out.parent.mkdir(parents=True,exist_ok=True); args.out.write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(result),flush=True)


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--child':
        print(json.dumps(trial(Path(sys.argv[2]),Path(sys.argv[3]),int(sys.argv[4]))))
    else:
        main()
