import test from 'node:test';
import assert from 'node:assert/strict';
import {createSnapshotReader,withTimeout,stalledAfter} from '../src/drafts.ts';

test('a request lost in a plugin reload is not shared forever',async()=>{
 let time=0,calls=0;
 const read=createSnapshotReader(()=>{calls++;return calls===1?new Promise(()=>{}):Promise.resolve('fresh');},()=>time);
 read(1,1000);await Promise.resolve();
 time=stalledAfter-1;read(1,1000);await Promise.resolve();assert.equal(calls,1);
 time=stalledAfter+1;assert.equal(await read(1,1000),'fresh');assert.equal(calls,2);
});

test('an action that never answers releases the panel',async()=>{
 await assert.rejects(withTimeout(new Promise(()=>{}),5,'no answer'),/no answer/);
 assert.equal(await withTimeout(Promise.resolve(2),1000,'no answer'),2);
});
