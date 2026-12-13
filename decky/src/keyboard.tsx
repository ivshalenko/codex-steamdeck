import {useEffect,useRef,useState} from 'react';
import {DialogButton,Focusable} from '@decky/ui';
import {t,getUILanguage} from './i18n';
import {layouts,keyGrid,nextLayout,firstLayout,insert,erase,move,type Layout,type Cell} from './keys';

const layoutKey='deck-ai-keyboard-layout';
type Props={
 text:string;cursor:number|null;onCursor:(next:number|null)=>void;
 // Edits are functions of the stored text: two quick taps must not lose a letter.
 edit:(change:(text:string)=>string)=>void;
 onSend:()=>void;onClose:()=>void;canSend:boolean;
};
type PadEvent={stopPropagation?:()=>void};
export function DeckKeyboard({text,cursor,onCursor,edit,onSend,onClose,canSend}:Props){
 const [layout,setLayout]=useState<Layout>(()=>firstLayout(getUILanguage(),localStorage.getItem(layoutKey)||""));
 const [shift,setShift]=useState(false),[symbols,setSymbols]=useState(false),[picking,setPicking]=useState(false);
 const root=useRef<HTMLDivElement>(null),hold=useRef<ReturnType<typeof setTimeout>|undefined>(undefined),held=useRef(false);
 // Updated at once, not on the next render, for taps that come faster than that.
 const at=useRef(cursor);at.current=cursor;
 const place=(next:number)=>{at.current=next;onCursor(next);};
 const change=(work:(old:string,at:number|null)=>{text:string;cursor:number})=>edit(old=>{const next=work(old,at.current);place(next.cursor);return next.text;});
 const type=(value:string)=>change((old,position)=>insert(old,position,value));
 const backspace=()=>change(erase);
 const select=(code:Layout)=>{setLayout(code);localStorage.setItem(layoutKey,code);setPicking(false);setSymbols(false);};
 const paste=()=>{void navigator.clipboard?.readText().then(value=>{if(value)type(value);}).catch(()=>{});};
 // A physical keyboard keeps working while this one is open.
 const live=useRef<(e:KeyboardEvent)=>void>(()=>{});
 live.current=e=>{
  if(e.ctrlKey||e.metaKey||e.altKey)return;
  if(e.key.length===1)type(e.key);
  else if(e.key==="Backspace")backspace();
  else if(e.key==="ArrowLeft"||e.key==="ArrowRight")place(move(text,at.current,e.key==="ArrowLeft"?-1:1));
  else if(e.key==="Enter"){if(e.shiftKey)type("\n");else if(canSend)onSend();}
  else if(e.key==="Escape")onClose();
  else return;
  e.preventDefault();e.stopPropagation();
 };
 useEffect(()=>{
  const doc=root.current?.ownerDocument;
  const press=(e:KeyboardEvent)=>live.current(e);
  doc?.addEventListener("keydown",press,true);
  return()=>{doc?.removeEventListener("keydown",press,true);clearTimeout(hold.current);};
 },[]);
 const pad=(action:()=>void)=>(event?:PadEvent)=>{event?.stopPropagation?.();action();};
 const press=(cell:Cell)=>{
  switch(cell.kind){
   case 'char':return type(cell.value);
   case 'erase':return backspace();
   case 'newline':return type("\n");
   case 'shift':return setShift(!shift);
   case 'symbols':return setSymbols(!symbols);
   case 'space':return type(" ");
   case 'left':case 'right':return place(move(text,at.current,cell.kind==='left'?-1:1));
   case 'paste':return paste();
   case 'hide':return onClose();
   // A short press switches RU and EN; holding opens the other languages.
   case 'language':if(held.current){held.current=false;return;}return select(nextLayout(layout));
  }
 };
 const holding=(cell:Cell)=>cell.kind!=='language'?{}:{
  onPointerDown:()=>{held.current=false;hold.current=setTimeout(()=>{held.current=true;setPicking(true);},500);},
  onPointerUp:()=>clearTimeout(hold.current),onPointerLeave:()=>clearTimeout(hold.current),
 };
 const names:Partial<Record<Cell['kind'],string>>={erase:t("Стереть"),shift:t("Заглавные"),symbols:t("Символы"),language:t("Раскладка"),hide:t("Скрыть клавиатуру")};
 const {columns,rows}=keyGrid(layout,symbols,shift);
 return <Focusable ref={root} className="dai-keyboard" onCancelButton={pad(onClose)} onSecondaryButton={pad(backspace)} onOptionsButton={pad(()=>type(" "))}
   onSecondaryActionDescription={t("Стереть")} onOptionsActionDescription={t("Пробел")}>
  {picking&&<Focusable className="dai-key-languages" flow-children="row">{(Object.keys(layouts) as Layout[]).map(code=>
   <DialogButton key={code} className={"dai-key tool"+(code===layout?" on":"")} onClick={()=>select(code)}>{code}</DialogButton>)}</Focusable>}
  {rows.map((row,n)=><Focusable key={n} className="dai-key-row" flow-children="row" style={{gridTemplateColumns:"repeat("+columns+",minmax(0,1fr))"}}>
   {row.map(cell=><DialogButton key={cell.kind+cell.value+cell.x} style={{gridColumn:(cell.x+1)+" / span "+cell.width}}
     className={"dai-key"+(cell.kind==='char'?"":" tool")+(cell.kind==='shift'&&shift?" on":"")} data-key={cell.kind==='char'?cell.value:cell.kind}
     aria-label={names[cell.kind]} onClick={()=>press(cell)} {...holding(cell)}>
     {cell.kind==='paste'?t("Вставить"):cell.kind==='space'?layout+" · "+t("Пробел"):cell.value}
   </DialogButton>)}
  </Focusable>)}
 </Focusable>;
}
