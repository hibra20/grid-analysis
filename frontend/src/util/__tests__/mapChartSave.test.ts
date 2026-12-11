import test from 'node:test';
import assert from 'node:assert/strict';
import { hasSavedMapChart, mapChartKey, saveMapChart } from '../map/mapChartSave.ts';
import { loadLocalView, saveLocalView } from '../savedView.ts';

test('saving a map plot preserves the view and restores its exact scope without duplicates', t => {
  const previous=Object.getOwnPropertyDescriptor(globalThis,'localStorage');
  t.after(()=>previous?Object.defineProperty(globalThis,'localStorage',previous):Reflect.deleteProperty(globalThis,'localStorage'));
  const values=new Map<string,string>();
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:(key:string)=>values.get(key)??null,setItem:(key:string,value:string)=>values.set(key,value)}});
  saveLocalView({v:1,fac:'run',cmp:'component',mt:'P',series:[],panels:['timeseries'],charts:[{id:'original',templateId:'scenario-timeseries',config:{sourceKeys:[]}}]});
  const selection={analysis:'analysis-a',element:'generator-a',scenario:'case-b',metric:'active_power' as const,range:{from:100,to:500}};
  assert.equal(saveMapChart(selection),'saved');
  const restored=loadLocalView()!;
  assert.equal(restored.fac,'run'); assert.deepEqual(restored.panels,['timeseries']);
  assert.equal(restored.charts.length,2);
  assert.equal(restored.charts[1].config.analysisId,'analysis-a');
  assert.deepEqual(restored.charts[1].config.timeRange,{from:100,to:500});
  assert.deepEqual(restored.charts[1].config.scenarioIds,['case-b']);
  assert.equal(hasSavedMapChart(mapChartKey(selection)),true);
  assert.equal(saveMapChart(selection),'existing');
  assert.equal(loadLocalView()!.charts.length,2);
  restored.charts[1].config.scenarioIds=['case-c']; saveLocalView(restored);
  assert.equal(saveMapChart(selection),'saved');
  assert.equal(loadLocalView()!.charts.length,3);
  assert.equal(saveMapChart({...selection,range:{from:200,to:500}}),'saved');
  assert.equal(loadLocalView()!.charts.length,4);
});

test('a storage failure is reported instead of claiming the plot was saved', t => {
  const previous=Object.getOwnPropertyDescriptor(globalThis,'localStorage');
  t.after(()=>previous?Object.defineProperty(globalThis,'localStorage',previous):Reflect.deleteProperty(globalThis,'localStorage'));
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:()=>null,setItem:()=>{throw new Error('quota');}}});
  assert.equal(saveMapChart({analysis:'a',element:'e',scenario:'s',metric:'voltage',range:{from:null,to:null}}),'error');
});
