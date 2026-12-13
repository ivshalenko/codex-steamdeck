import test from 'node:test';
import assert from 'node:assert/strict';
import {scenarios,withScenario,parseAnswer,shellCommand,runPrompt,addFavourite,readOnboarding} from '../src/assist.ts';
import {parseQuickActions} from '../src/quick.ts';
import {english} from '../src/i18n.ts';
import {tvModes,contrasts} from '../src/appearance.ts';
test('scenarios are translated, keep the draft and do not repeat',()=>{
 for(const item of scenarios){assert.ok(english[item.label],item.id);assert.ok(english[item.prompt],item.id);}
 for(const item of [...tvModes,...contrasts])assert.ok(english[item.name],item.name);
 const once=withScenario('мой текст','Запрос Игра:','Portal');
 assert.equal(once,'мой текст Запрос Игра: Portal');
 assert.equal(withScenario(once,'Запрос Игра:'),once);
});
test('answers split into text, checklists and code',()=>{
 const blocks=parseAnswer('Вот шаги:\n\n1. Открой\n   меню\n2. Выбери Proton\n\n```bash\nls -a\n```\nГотово.');
 assert.deepEqual(blocks.map(b=>b.type),['text','steps','code','text']);
 assert.deepEqual(blocks[1].items.map(i=>[i.mark,i.text]),[['1','Открой\nменю'],['2','Выбери Proton']]);
 assert.deepEqual(blocks[2],{type:'code',lang:'bash',code:'ls -a',closed:true});
 assert.equal(parseAnswer('- [x] сделано')[0].items[0].done,true);
 assert.deepEqual(parseAnswer('1. Один пункт'),[{type:'text',text:'1. Один пункт'}]);
 assert.equal(parseAnswer('3. Продолжение после кода')[0].type,'steps');
 assert.equal(parseAnswer('```sh\nrm -r /tm')[0].closed,false);
 assert.equal(parseAnswer('````md\n```\n1. a\n2. b\n````').length,1);
});
test('only shell blocks are runnable and the command is sent verbatim',()=>{
 assert.equal(shellCommand('python','print(1)'),'');
 assert.equal(shellCommand('','ls'),'');
 assert.equal(shellCommand('bash','$ ls\n$ df -h'),'ls\ndf -h');
 assert.equal(shellCommand('console','$ ls\nfile.txt'),'ls');
 assert.equal(shellCommand('console','file.txt'),'');
 const sent=runPrompt('Выполни','echo ```');
 assert.equal(parseAnswer(sent)[1].code,'echo ```');
});
test('favourites survive the quick phrase format and respect limits',()=>{
 const result=addFavourite([['Да','Да']],'ps aux | grep steam\nи покажи');
 assert.deepEqual(parseQuickActions(result.source),[['Да','Да'],['ps aux   grep steam и по','ps aux | grep steam и покажи']]);
 assert.equal(addFavourite([['Да','Да']],'Да').error,'exists');
 assert.equal(addFavourite([],'  ').error,'empty');
 assert.equal(addFavourite([],'я'.repeat(2001)).error,'long');
 assert.equal(addFavourite(Array.from({length:8},(_,i)=>['п'+i,'п'+i]),'ещё').error,'full');
 const second=addFavourite([['x'.repeat(24),'один']],'x'.repeat(30));
 assert.equal(new Set(parseQuickActions(second.source).map(([label])=>label)).size,2);
});
test('first run is shown until skipped or finished, resuming the step',()=>{
 assert.equal(readOnboarding(null),0);assert.equal(readOnboarding('2'),2);
 assert.equal(readOnboarding('9'),0);assert.equal(readOnboarding('done'),null);
});
