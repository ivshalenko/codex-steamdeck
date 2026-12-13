// Layouts and text edits of the Deck AI keyboard. No React, so node can test it.
export type Layout='ru'|'uk'|'en'|'symbols';
export const rows:Record<Layout,string[][]>={
 ru:[[...'йцукенгшщзх'],[...'фывапролджэ'],[...'ячсмитьбю'],],
 uk:[[...'йцукенгшщзхї'],[...'фівапролджєґ'],[...'ячсмитьбю'],],
 en:[[...'qwertyuiop'],[...'asdfghjkl'],[...'zxcvbnm']],
 symbols:[[...'1234567890'],[...'-/:;()₽&@"'],[...'.,?!\'#%+=_']],
};
// Letters that did not fit into the three rows.
export const capital=(key:string)=>key.toLocaleUpperCase();
export const extraKeys:Partial<Record<Layout,string[]>>={ru:['ё','ъ'],uk:['’']};
export function languages(ui:string):Layout[]{return ui==='uk'?['uk','en']:['ru','en'];}
export function firstLayout(ui:string,saved:string):Layout{
 const list=languages(ui);
 if((list as string[]).includes(saved))return saved as Layout;
 return ui==='ru'||ui==='uk'?list[0]:'en';
}
// A new sentence starts with a capital, as on the Steam keyboard.
export const sentenceStart=(text:string)=>!text.trim()||/[.!?…]\s+$/.test(text)||text.endsWith('\n');
export const erase=(text:string)=>Array.from(text).slice(0,-1).join('');
