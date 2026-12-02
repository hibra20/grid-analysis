import test from 'node:test';
import assert from 'node:assert/strict';
import { validationPresentation } from '../validationPresentation.ts';
import type { ValidationReport } from '../loadError.ts';

const report: ValidationReport = { version:1,checked_at:'2026-12-02T10:00:00Z',source:'/data/study.sqlite3',file:'study.sqlite3',analysis:'a',status:'valid',errors:0,warnings:0,issues:[] };
test('only a completed successful backend report produces the green validation state',()=>{
  assert.equal(validationPresentation(report,true,'').tone,'pending');
  assert.equal(validationPresentation(null,false,'').tone,'unknown');
  assert.equal(validationPresentation(report,false,'').tone,'valid');
  assert.equal(validationPresentation(report,false,'Backend unreachable').tone,'invalid');
});
test('partial and rejected data cannot inherit a success indicator',()=>{
  assert.deepEqual(validationPresentation({...report,status:'partial',warnings:3},false,''),{tone:'partial',label:'Geladen · 3 Hinweise'});
  assert.equal(validationPresentation({...report,status:'invalid',errors:1},false,'').tone,'invalid');
});
