import test from 'node:test';
import assert from 'node:assert/strict';
import { migrateChart } from '../chartMigration.ts';
import { interpretChart } from '../chartInterpretation.ts';
import type { ChartPanel } from '../../api/chartAnalysis.ts';

const panel=(kind:string,extra:Partial<ChartPanel>={}):ChartPanel=>({kind,title:'Example',unit:'%',x_label:'X',y_label:'Y',rows:[],...extra});
test('consolidation preserves identity, sources, filters and recoverable original settings',()=>{
  const original={id:'fixed-id',templateId:'correlation-scatter-3d-view',config:{sourceKeys:['a','b','c'],grid:'North',kv:110,width:720,height:600,correlationMethod:'kendall' as const}};
  const migrated=migrateChart(original);
  assert.equal(migrated.id,original.id);
  assert.equal(migrated.templateId,'correlation-scatter');
  assert.equal(migrated.config.analysisMode,'colour');
  assert.deepEqual(migrated.config.sourceKeys,['a','b','c']);
  assert.deepEqual(migrated.config.legacy?.config,original.config);
  assert.equal(migrated.config.grid,'North');
  assert.equal(migrated.config.width,720);
  assert.deepEqual(migrateChart(migrated),migrated);
});
test('legacy boxplot grouping and unknown future charts survive restoration',()=>{
  const box=migrateChart({id:'b',templateId:'boxplot-distribution',config:{sourceKeys:['s'],boxplotGroupBy:'weekday_weekend'}});
  assert.equal(box.config.groupBy,'daytype');
  const future={id:'f',templateId:'future-extension',config:{sourceKeys:['s']}};
  assert.deepEqual(migrateChart(future),future);
});
test('interpretation distinguishes unknown results, constant correlation and cost concentration',()=>{
  assert.match(interpretChart(panel('frontier')),/keine technische Unbedenklichkeit/);
  assert.match(interpretChart(panel('scatter',{rows:[{x:1,y:2}],correlation:null})),/nicht definiert/);
  assert.match(interpretChart(panel('line',{rows:[{x:1,y:100}],cost_duration:true,positive_cost_top_decile_share:.9})),/außergewöhnlich teure/);
  assert.match(interpretChart(panel('line',{rows:[{x:1,y:100}],cost_duration:true,positive_cost_top_decile_share:.1})),/Wiederkehrende/);
});
test('Pareto interpretation uses the complete total rather than the displayed subset',()=>{
  const p=panel('pareto',{rows:[{label:'A',y:3},{label:'B',y:2},{label:'C',y:1}],total:100});
  assert.match(interpretChart(p),/mehrere Gruppen/);
  assert.match(interpretChart({...p,total:7}),/ersten drei/);
});
