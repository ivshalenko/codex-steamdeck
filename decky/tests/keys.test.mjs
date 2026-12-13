import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {layouts,symbolRows,keyGrid,firstLayout,nextLayout,insert,erase,move} from '../src/keys.ts';

const app=fs.readFileSync(new URL('../../ui_extras.py',import.meta.url),'utf8');

test('the panel keyboard has the same layouts and symbols as the app',()=>{
 const block=app.slice(app.indexOf('LAYOUTS={'),app.indexOf('class AppKeyboard'));
 const found=Object.fromEntries([...block.matchAll(/'([A-Z]{2})':\[([^\]]+)\]/g)].map(m=>[m[1],[...m[2].matchAll(/'([^']+)'/g)].map(x=>x[1])]));
 assert.deepEqual(found,layouts);
 for(const row of symbolRows)assert.ok(app.includes("'"+row+"'"),row);
});

test('rows fill the grid without overlapping',()=>{
 for(const layout of Object.keys(layouts))for(const symbols of [false,true]){
  const {columns,rows}=keyGrid(layout,symbols,false);
  assert.equal(rows.length,4);
  for(const row of rows){
   let edge=0;
   for(const cell of row){assert.ok(cell.x>=edge&&cell.width>0,layout);edge=cell.x+cell.width;}
   assert.ok(edge<=columns,layout);
  }
 }
 assert.equal(keyGrid('RU',false,true).rows[0][0].value,'Ё');
});

test('text is edited at the cursor, by whole characters',()=>{
 assert.deepEqual(insert('ок🎮',null,'!'),{text:'ок🎮!',cursor:4});
 assert.deepEqual(insert('кт',1,'о'),{text:'кот',cursor:2});
 assert.deepEqual(erase('ок🎮',null),{text:'ок',cursor:2});
 assert.deepEqual(erase('кот',0),{text:'кот',cursor:0});
 assert.equal(move('кот',null,-1),2);assert.equal(move('кот',0,-1),0);assert.equal(move('кот',3,1),3);
 assert.equal(firstLayout('ru',''),'RU');assert.equal(firstLayout('zh',''),'EN');assert.equal(firstLayout('ru','DE'),'DE');
 assert.equal(nextLayout('RU'),'EN');assert.equal(nextLayout('DE'),'RU');
});
