// The keyboard of the Deck AI app (AppKeyboard in ui_extras.py), for the panel.
// No React, so node can check that both stay the same.
export const layouts={
 RU:['ёйцукенгшщзхъ','фывапролджэ','ячсмитьбю'],
 EN:['qwertyuiop','asdfghjkl','zxcvbnm'],
 DE:['qwertzuiopü','asdfghjklöä','yxcvbnmß'],
 FR:['azertyuiop','qsdfghjklm','wxcvbnçéèà'],
 ES:['qwertyuiop','asdfghjklñ','zxcvbnmáéíóú'],
 UK:['йцукенгшщзхї','фівапролджє','ячсмитьбюґ'],
 IT:['qwertyuiopè','asdfghjklòà','zxcvbnmùì'],
} as const;
export type Layout=keyof typeof layouts;
export const symbolRows=['1234567890','@#$%&*()[]','.,?!:;/_+-='];
export type Kind='char'|'erase'|'newline'|'shift'|'symbols'|'language'|'paste'|'space'|'left'|'right'|'hide';
export type Cell={kind:Kind;value:string;x:number;width:number};
// The same grid as the app: letters are two columns wide, rows are offset.
export function keyGrid(layout:Layout,symbols:boolean,shift:boolean){
 const source:readonly string[]=symbols?symbolRows:layouts[layout];
 const chars=source.map(row=>Array.from(row));
 const columns=Math.max(28,chars[0].length*2+4,chars[1].length*2+4,chars[2].length*2+8);
 const cell=(kind:Kind,value:string,x:number,width=2):Cell=>({kind,value,x,width});
 const rows=chars.map((row,n)=>{
  const offset=n===0?0:n===1?1:4;
  const cells=row.map((value,index)=>cell('char',shift?value.toLocaleUpperCase():value,offset+index*2));
  const end=offset+row.length*2;
  if(n===0)cells.push(cell('erase','⌫',end,columns-end));
  else if(n===1)cells.push(cell('newline','↵',end,columns-end));
  else{cells.unshift(cell('shift','⇧',0,4));cells.push(cell('char',',',end),cell('char','.',end+2,columns-end-2));}
  return cells;
 });
 rows.push([
  cell('symbols',symbols?'ABC':'?123',0,4),
  cell('language',layout==='RU'||layout==='EN'?'RU / EN':layout,4,4),
  cell('paste','',8,4),
  cell('space','',12,columns-20),
  cell('left','←',columns-8),cell('right','→',columns-6),
  cell('hide','⌄',columns-4,4),
 ]);
 return {columns,rows};
}
export const nextLayout=(layout:Layout):Layout=>layout==='RU'?'EN':'RU';
export function firstLayout(ui:string,saved:string):Layout{
 if(saved in layouts)return saved as Layout;
 const own=ui.toUpperCase();
 return own in layouts?own as Layout:'EN';
}
// The cursor counts whole characters; null means the end of the text.
export type Edit={text:string;cursor:number};
const place=(chars:string[],cursor:number|null)=>cursor===null?chars.length:Math.min(chars.length,Math.max(0,cursor));
export function insert(text:string,cursor:number|null,value:string):Edit{
 const chars=Array.from(text),at=place(chars,cursor),added=Array.from(value);
 chars.splice(at,0,...added);
 return {text:chars.join(''),cursor:at+added.length};
}
export function erase(text:string,cursor:number|null):Edit{
 const chars=Array.from(text),at=place(chars,cursor);
 if(at>0)chars.splice(at-1,1);
 return {text:chars.join(''),cursor:Math.max(0,at-1)};
}
export const move=(text:string,cursor:number|null,delta:number)=>{const chars=Array.from(text);return place(chars,place(chars,cursor)+delta);};
