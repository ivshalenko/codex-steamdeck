import test from 'node:test';
import assert from 'node:assert/strict';
import {rows,extraKeys,languages,firstLayout,sentenceStart,erase} from '../src/keys.ts';

test('every Russian and English letter can be typed',()=>{
 const ru=new Set([...rows.ru.flat(),...extraKeys.ru]);
 for(const letter of 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя')assert.ok(ru.has(letter),letter);
 const en=new Set(rows.en.flat());
 for(const letter of 'abcdefghijklmnopqrstuvwxyz')assert.ok(en.has(letter),letter);
 const uk=new Set([...rows.uk.flat(),...extraKeys.uk]);
 for(const letter of 'абвгґдеєжзиіїйклмнопрстуфхцчшщьюя’')assert.ok(uk.has(letter),letter);
});

test('the layout follows the interface language and the last choice',()=>{
 assert.equal(firstLayout('ru',''),'ru');assert.equal(firstLayout('de',''),'en');
 assert.equal(firstLayout('ru','en'),'en');assert.equal(firstLayout('uk','ru'),'uk');
 assert.deepEqual(languages('uk'),['uk','en']);
});

test('capitals start sentences and erasing keeps whole characters',()=>{
 assert.ok(sentenceStart(''));assert.ok(sentenceStart('Готово. '));assert.ok(!sentenceStart('Готово.'));
 assert.ok(!sentenceStart('привет '));
 assert.equal(erase('ок🎮'),'ок');assert.equal(erase(''),'');
});
