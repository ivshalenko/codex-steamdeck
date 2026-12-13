import test from 'node:test';
import assert from 'node:assert/strict';
import {nextStep,providerFor,serviceFor,usesKey,services} from '../src/signin.ts';
import {bumperTab,createHoldToTalk,isSend,isTalk,readHand} from '../src/input.ts';
import {english} from '../src/i18n.ts';

const entry=(extra)=>({id:'x',name:'x',installed:true,signedIn:false,state:'idle',message:{ru:'',en:''},action:null,...extra});
test('every sign-in status maps to one main step',()=>{
 assert.equal(nextStep(entry({state:'waiting',signedIn:false})),'pending');
 assert.equal(nextStep(entry({state:'installing'})),'pending');
 assert.equal(nextStep(entry({signedIn:true})),'signed');
 assert.equal(nextStep(entry({action:{id:'install'}})),'signin');
 assert.equal(nextStep(entry({action:{id:'sign_in'}})),'signin');
 assert.equal(nextStep(entry({action:{id:'add_key'}})),'key');
 assert.equal(nextStep(entry({action:{id:'add_connection'}})),'key');
 assert.equal(nextStep(entry({signedIn:null,action:{id:'unlock_storage'}})),'recheck');
 assert.equal(providerFor('openrouter'),'deepseek');assert.equal(serviceFor('deepseek'),'openrouter');
 assert.equal(providerFor('custom:groq'),'custom:groq');
 assert.ok(usesKey('tokenharbor')&&usesKey('custom:a')&&!usesKey('codex'));
 for(const item of services){assert.ok(english[item.note],item.id);}
});

const rig=()=>{
 let time=1000,recording=false,release;const log=[];
 const hold=createHoldToTalk({now:()=>time,recording:()=>recording,
  start:()=>{log.push('start');return new Promise(done=>{release=()=>{recording=true;done();};});},
  stop:async()=>{log.push('stop');recording=false;}});
 return {hold,log,wait:ms=>{time+=ms;},ready:async()=>{release();await new Promise(done=>setImmediate(done));},silence:()=>{recording=false;},settle:()=>new Promise(done=>setImmediate(done))};
};
test('holding records until release, even if the release arrives before recording began',async()=>{
 const a=rig();a.hold.press();a.wait(900);a.hold.release();assert.deepEqual(a.log,['start']);
 await a.ready();assert.deepEqual(a.log,['start','stop']);
});
test('a short press starts and a second press stops',async()=>{
 const a=rig();a.hold.press();a.wait(100);a.hold.release();await a.ready();assert.deepEqual(a.log,['start']);
 a.wait(2000);a.hold.press();a.hold.release();await a.settle();assert.deepEqual(a.log,['start','stop']);
});
test('a doubled event is one press; a lost release is ended by the next press or by silence',async()=>{
 const a=rig();a.hold.press();a.hold.press();assert.deepEqual(a.log,['start']);
 await a.ready();a.wait(5000);a.hold.press();await a.settle();assert.deepEqual(a.log,['start','stop']);
 const b=rig();b.hold.press();await b.ready();b.silence();b.wait(9000);b.hold.press();assert.deepEqual(b.log,['start','start']);
});
test('leaving the view while holding stops the recording',async()=>{
 const a=rig();a.hold.press();a.hold.cancel();await a.ready();assert.deepEqual(a.log,['start','stop']);
 const b=rig();b.hold.press();b.wait(50);b.hold.release();b.hold.cancel();await b.ready();assert.deepEqual(b.log,['start']);
});
test('one-hand buttons and bumper tab switching',()=>{
 assert.equal(readHand('left'),'left');assert.equal(readHand('junk'),'off');
 assert.ok(isTalk(3,'off')&&isTalk(23,'left')&&isTalk(25,'right'));assert.ok(!isTalk(23,'off')&&!isTalk(25,'left'));
 assert.ok(isSend(24,'left')&&isSend(26,'right')&&!isSend(24,'off'));
 assert.equal(bumperTab(6,['chat','history'],'chat'),'history');
 assert.equal(bumperTab(5,['chat','history'],'chat'),'history');
 assert.equal(bumperTab(6,['chat','history'],'settings'),'chat');
 assert.equal(bumperTab(3,['chat'],'chat'),null);
});
