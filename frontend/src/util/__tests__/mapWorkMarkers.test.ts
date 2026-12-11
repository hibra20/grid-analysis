import test from 'node:test';
import assert from 'node:assert/strict';
import { workMarkerClusters } from '../map/mapWorkMarkers.ts';

test('work markers show only planned, visible, unfiltered equipment', () => {
  const boxes=[{x:10,y:10,width:10,height:10},{x:60,y:10,width:10,height:10},{x:90,y:90,width:5,height:5}];
  const clusters=workMarkerClusters(boxes,new Set([0,1,2]),new Set([0,1]),{x:0,y:0,width:100,height:100},1000,1000,new Uint8Array([1,0,1]));
  assert.deepEqual(clusters.map(c=>[c.index,c.count]),[[0,1]]);
  assert.deepEqual(workMarkerClusters(boxes,new Set(),new Set([0]),{x:0,y:0,width:100,height:100},1000,1000,null),[]);
});

test('dense maintenance areas are clustered and separate again when zooming in', () => {
  const boxes=Array.from({length:30000},(_,i)=>({x:i%100,y:Math.floor(i/100),width:0.1,height:0.1}));
  const planned=new Set(boxes.map((_,i)=>i));
  const overview=workMarkerClusters(boxes,planned,planned,{x:0,y:0,width:100,height:300},1000,600,null);
  assert.ok(overview.length<=Math.ceil(1000/36)*Math.ceil(600/36));
  assert.equal(overview.reduce((sum,c)=>sum+c.count,0),30000);
  const detail=workMarkerClusters(boxes,new Set([0,1]),new Set([0,1]),{x:0,y:0,width:2,height:1},1000,600,null);
  assert.equal(detail.length,2);
  assert.deepEqual(workMarkerClusters(boxes,planned,planned,{x:0,y:0,width:100,height:300},0,600,null),[]);
});

test('a work marker points at the centre of the equipment box', () => {
  const [cluster]=workMarkerClusters([{x:10,y:20,width:40,height:10}],new Set([0]),new Set([0]),{x:0,y:0,width:100,height:100},1000,1000,null);
  assert.deepEqual([cluster.x,cluster.y],[30,25]);
});
