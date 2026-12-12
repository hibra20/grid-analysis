"""Build a new, synthetic integration fixture using the actual existing backend contract."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from app.analysis.repository import AnalysisRepository
from app.analysis.validation import inspect_database, validate_bundle
from app.core.validation import require_valid, report_json
from app.simulation import across, gridlens_store, redispatch, timepoint
from app.simulation.store import ScenarioStore, now

BASE = Path(__file__).resolve().parent


def insert(db, table, row):
    columns = ','.join('"' + key + '"' for key in row)
    db.execute(f'INSERT INTO "{table}" ({columns}) VALUES ({",".join("?" for _ in row)})', tuple(row.values()))


def build(path):
    path = Path(path).expanduser().resolve()
    if path.exists() or path.with_name(path.stem + '.values').exists():
        raise ValueError('Choose a new output path; existing data are never overwritten.')
    path.parent.mkdir(parents=True, exist_ok=True)
    store = ScenarioStore(str(path))
    ref = validate_bundle(json.loads((BASE / 'n0-run.json').read_text()), 'n0-run.json')
    out = validate_bundle(json.loads((BASE / 'outage-run.json').read_text()), 'outage-run.json')
    native = json.loads((BASE / 'n1-rows.json').read_text())
    analysis, case, scenario = native['analysis_id'], native['case_id'], native['scenario_id']
    stamps = [int(sample.timestamp.timestamp()) for sample in ref.samples]
    start, end = min(stamps), max(stamps)
    stamp = now()
    repo = AnalysisRepository(str(path))
    try:
        repo.import_bundle(ref)
        repo.import_bundle(out)
        db = store.db
        with db:
            insert(db, 'assessments', dict(id=analysis, native_run_id='external-run-1', project=ref.run.project,
                study_case=ref.run.study_case, engine_version='Synthetic external solver 1.0', created_at=stamp,
                settings='{}', configuration=json.dumps({'analysis_name':'External integration example'}), mode='external-import',
                status='complete', source_system='ExternalTool', calculation_types=json.dumps(['QDS','n-1',"(n-1)'"]),
                project_path='ExternalDemo.IntPrj', study_case_path='ExternalStudy.IntCase', period_start=start, period_end=end,
                result_schema_version=gridlens_store.RESULT_SCHEMA_VERSION))
            for e in ref.elements:
                insert(db,'elements',dict(assessment_id=analysis,element_id=e.id,name=e.name,class_name=e.className,
                    path=e.path,grid='Grid A',nominal_kv=110))
            definition={'id':'outage-line-b','name':'Maintenance Line B','equipment_name':'Line B','path':ref.elements[1].path,'start':start,'end':end}
            provenance=dict(project=ref.run.project,study_case=ref.run.study_case,project_path='ExternalDemo.IntPrj',
                            period=[start,end],run_period=[start,end],outages=[definition],assessment_id=analysis)
            insert(db,'study_catalog',dict(id=1,payload=json.dumps(provenance),updated_at=stamp))
            insert(db,'calculation_jobs',dict(id=scenario,kind='external-import',payload=json.dumps({'name':out.run.name,'outage_ids':[definition['id']]}),status='completed',created_at=stamp,finished_at=stamp,message='Synthetic external import'))
            insert(db,'scenarios',dict(id=scenario,name=out.run.name,project=out.run.project,study_case=out.run.study_case,
                                        outages=json.dumps([definition['id']]),created_at=stamp,analysis_id=analysis))
            insert(db,'scenario_provenance',dict(scenario_id=scenario,payload=json.dumps(provenance)))
            insert(db,'cases',dict(assessment_id=analysis,case_id=case,name=out.run.name,status='READY',reason='',
                                   definition=json.dumps({'windows':[[start,end]],'outage_ids':[definition['id']]})))
            for bundle,kind,case_id in ((ref,'REF','REF'),(out,'OUTAGE',case)):
                run=bundle.run.id
                insert(db,'scenario_runs',dict(scenario_id=scenario,run_id=run,kind=kind))
                for metric in bundle.metrics:
                    if metric.lower is not None or metric.upper is not None:
                        for element in bundle.elements:
                            if any(sample.element_id==element.id and sample.metric_id==metric.id for sample in bundle.samples):
                                insert(db,'element_limits',dict(run_id=run,element_id=element.id,metric_id=metric.id,lower=metric.lower,upper=metric.upper))
                insert(db,'assessment_results',dict(id='qds-'+run,assessment_id=analysis,case_id=case_id,kind='QDS',native_name=bundle.run.name,
                    native_path='external/'+run,status='completed',reason='',metadata=json.dumps({'source':'ExternalTool example'}),analysis_run_id=run))
                for t, figures in timepoint.run_times(store,run)['rows'].items():
                    insert(db,'run_times',dict(zip(('run_id','t',*timepoint.TIME_FIELDS),(run,t,*figures))))
            for native_result in native['results']:
                result_id=native_result['id']; fault=native_result['contingency']; samples=native_result['values']
                insert(db,'assessment_results',dict(id=result_id,assessment_id=analysis,case_id=case,kind=native_result['kind'],
                    native_name=result_id,native_path='external/'+result_id,status='completed',reason='',metadata='{}'))
                insert(db,'result_columns',dict(result_id=result_id,column_id=0,element_id='line-a',name='Line A',path=ref.elements[0].path,
                                          class_name='ElmLne',variable='external:loading',metric='loading',unit='%'))
                insert(db,'contingencies',dict(result_id=result_id,**{k:json.dumps(v) if k=='equipment' else v for k,v in fault.items()}))
                for sample in samples:
                    t,value=sample['t'],sample['loading']
                    insert(db,'result_times',dict(result_id=result_id,t=t))
                    insert(db,'result_time_columns',dict(result_id=result_id,t=t,column_id=0))
                    insert(db,'result_pairs',dict(result_id=result_id,t=t,contingency_id=fault['id']))
                    insert(db,'result_values',dict(result_id=result_id,t=t,contingency_id=fault['id'],column_id=0,value=value,code=0,state='value'))
                    insert(db,'n1_hourly',dict(result_id=result_id,column_id=0,t=t,low=value,low_contingency=fault['id'],high=value,
                                                 high_contingency=fault['id'],violations=int(value>100)))
                low=min(samples,key=lambda s:s['loading']);high=max(samples,key=lambda s:s['loading'])
                insert(db,'n1_columns',dict(result_id=result_id,column_id=0,metric='loading',lower=None,upper=100,
                    low=low['loading'],low_t=low['t'],low_contingency=fault['id'],high=high['loading'],high_t=high['t'],
                    high_contingency=fault['id'],violation_times=sum(s['loading']>100 for s in samples),severity=high['loading']-100,violations=sum(s['loading']>100 for s in samples)))
                gridlens_store.build_n1_pairs(db,result_id)
                db.execute('UPDATE assessment_results SET metadata=? WHERE id=?',(json.dumps({'n1_pairs':1,'source':'ExternalTool example'}),result_id))
        redispatch.import_csv(store,analysis,'synthetic-external-example','planned',(BASE/'redispatch.csv').read_text())
        with db:
            across.prepare_cells(store,scenario)
        checked=inspect_database(path,analysis)
        require_valid(checked)
        return checked
    finally:
        repo.close()
        store.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    checked=build(args.out)
    print(report_json(checked))
