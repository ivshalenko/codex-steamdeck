import test from 'node:test';
import assert from 'node:assert/strict';
import {createTracker,faulty,readStats} from '../src/keyboard-watch.ts';

const tracker=()=>{let last={presses:0,lost:0};return [createTracker(last,value=>{last=value;}),()=>last];};

test('taps that are lifted, and two thumbs rolling, lose nothing',()=>{
 const [keys,stats]=tracker();
 for(let id=0;id<20;id++){keys.start(id,[id]);keys.end(id);}
 keys.start(100,[100]);keys.start(101,[100,101]);keys.end(100);keys.end(101);
 assert.deepEqual(stats(),{presses:22,lost:0});assert.ok(!faulty(stats()));
});

test('a lift that never arrives is counted at the next tap, and on close',()=>{
 const [keys,stats]=tracker();
 keys.start(1,[1]);keys.start(2,[2]);keys.start(3,[3]);keys.start(4,[4]);
 assert.equal(stats().lost,3);assert.ok(faulty(stats()));
 keys.closed();assert.equal(stats().lost,4);
 keys.start(5,[5]);keys.cancel(5);assert.equal(stats().lost,5);
});

test('damaged stored counts start again',()=>{
 assert.deepEqual(readStats(null),{presses:0,lost:0});
 assert.deepEqual(readStats('{"presses":"x"}'),{presses:0,lost:0});
 assert.deepEqual(readStats('{"presses":5,"lost":1}'),{presses:5,lost:1});
});
