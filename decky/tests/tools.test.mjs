import test from 'node:test';
import assert from 'node:assert/strict';
import {runTool,Cancelled,formatSize} from '../src/jobs.ts';
import {planVoiceCommand,lastUserText} from '../src/voice-command.ts';
import {createPhoneStore,appendDrafts} from '../src/phone.ts';

const wait=async()=>{};
test('tool jobs are polled until they finish, fail or the view closes',async()=>{
 const running={state:'running',job:'j1'};
 assert.equal(await runTool(async()=>({state:'done',result:5}),()=>assert.fail('no poll'),'usage'),5);
 const replies=[running,new Error('bridge restarting'),{state:'done',result:'ok'}];
 let polls=0;
 const poll=async job=>{assert.equal(job,'j1');polls++;const next=replies.shift();if(next instanceof Error)throw next;return next;};
 assert.equal(await runTool(async()=>running,poll,'games',{}, {wait}),'ok');assert.equal(polls,3);
 await assert.rejects(runTool(async()=>running,async()=>({state:'failed',error:'нет'}),'x',{},{wait}),/нет/);
 await assert.rejects(runTool(async()=>running,async()=>{throw new Error('down');},'x',{},{wait}),/down/);
 await assert.rejects(runTool(async()=>running,()=>assert.fail('cancelled'),'x',{},{wait,cancelled:()=>true}),Cancelled);
 assert.equal(formatSize(3*1024**3),'3.0 GB');assert.equal(formatSize(10),'1 MB');assert.equal(formatSize(0),'0 MB');
});

test('a voice command is acted on exactly once per recording',()=>{
 const session={id:'v1',thread:'a',base:'',text:'отправь'};
 const input={voiceCommand:'send',voiceState:'done',voiceId:'v1',voiceText:'',handled:'',discarded:'',session:{...session,base:'Привет'},owner:'a',draft:'Привет отправь '};
 assert.deepEqual(planVoiceCommand(input),{id:'v1',action:'send',draft:'Привет'});
 assert.equal(planVoiceCommand({...input,handled:'v1'}),null);
 assert.equal(planVoiceCommand({...input,discarded:'v1'}),null);
 assert.equal(planVoiceCommand({...input,voiceState:'processing'}),null);
 assert.equal(planVoiceCommand({...input,session:null}),null);
 // Nothing to send, another chat, or a hand-edited draft: consume without acting.
 assert.equal(planVoiceCommand({...input,session,draft:'отправь '}).action,'none');
 assert.equal(planVoiceCommand({...input,owner:'b'}).action,'none');
 assert.equal(planVoiceCommand({...input,draft:'другое'}).action,'none');
 assert.deepEqual(planVoiceCommand({...input,voiceCommand:'clear'}),{id:'v1',action:'clear',draft:''});
 assert.equal(planVoiceCommand({...input,voiceCommand:'repeat'}).action,'repeat');
 assert.equal(lastUserText([{role:'user',text:'раз'},{role:'user',text:'два'},{role:'assistant',text:'три'}]),'два');
});

test('phone text is appended to the draft only while a chat can receive it',async()=>{
 assert.equal(appendDrafts('a ',['b',' ']),'a b ');assert.equal(appendDrafts('',[]),'');
 let tick,ready=false,taken=0,running=true;const got=[];
 const store=createPhoneStore({info:async()=>({running}),take:async()=>{taken++;return{drafts:['hi']};}},{set:fn=>{tick=fn;return 1;},clear:()=>{tick=undefined;}});
 store.connect({ready:()=>ready,append:texts=>got.push(...texts)});
 const step=async()=>{const fn=tick;tick=undefined;fn();await new Promise(done=>setImmediate(done));};
 store.set({running:true});store.set({running:true});
 await step();assert.equal(taken,0);
 ready=true;await step();assert.deepEqual(got,['hi']);
 running=false;await step();assert.equal(tick,undefined);assert.equal(store.snapshot().running,false);
});
