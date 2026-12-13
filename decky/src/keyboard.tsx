import {useEffect,useRef,useState} from 'react';
import {DialogButton,Focusable} from '@decky/ui';
import {t,getUILanguage} from './i18n';
import {rows,extraKeys,languages,firstLayout,sentenceStart,erase,capital,type Layout} from './keys';

const layoutKey='deck-ai-keyboard-layout';
type Props={
 text:string;
 // Edits are functions of the stored text: two quick taps must not lose a letter.
 edit:(change:(text:string)=>string)=>void;
 onSend:()=>void;onClose:()=>void;canSend:boolean;
};
type PadEvent={stopPropagation?:()=>void};
export function DeckKeyboard({text,edit,onSend,onClose,canSend}:Props){
 const ui=getUILanguage();
 const [layout,setLayout]=useState<Layout>(()=>firstLayout(ui,localStorage.getItem(layoutKey)||""));
 const [letters,setLetters]=useState<Layout>(()=>firstLayout(ui,localStorage.getItem(layoutKey)||""));
 // null: follow the sentence; true or false: the player pressed Shift.
 const [shift,setShift]=useState<boolean|null>(null);
 const root=useRef<HTMLDivElement>(null);
 const upper=layout!=="symbols"&&(shift??sentenceStart(text));
 const type=(key:string)=>{edit(old=>old+(upper?capital(key):key));setShift(null);};
 const backspace=()=>{edit(erase);setShift(null);};
 const space=()=>{edit(old=>old+" ");setShift(null);};
 const switchLanguage=()=>{
  const list=languages(ui),next=list[(list.indexOf(letters)+1)%list.length];
  setLetters(next);setLayout(next);localStorage.setItem(layoutKey,next);
 };
 // A physical keyboard keeps working while this one is open.
 const live=useRef({onSend,onClose,canSend,edit});live.current={onSend,onClose,canSend,edit};
 useEffect(()=>{
  const doc=root.current?.ownerDocument;if(!doc)return;
  const press=(e:KeyboardEvent)=>{
   if(e.ctrlKey||e.metaKey||e.altKey)return;
   const {edit:change,onSend:send,onClose:close,canSend:ready}=live.current;
   if(e.key.length===1)change(old=>old+e.key);
   else if(e.key==="Backspace")change(erase);
   else if(e.key==="Enter"&&!e.shiftKey){if(ready)send();}
   else if(e.key==="Escape")close();
   else return;
   e.preventDefault();e.stopPropagation();
  };
  doc.addEventListener("keydown",press,true);
  return()=>doc.removeEventListener("keydown",press,true);
 },[]);
 const pad=(action:()=>void)=>(event?:PadEvent)=>{event?.stopPropagation?.();action();};
 const key=(value:string,label:string,press:()=>void,kind="",name?:string,disabled=false)=>
  <DialogButton key={value} className={"dai-key"+(kind?" "+kind:"")} aria-label={name} disabled={disabled} onClick={press}>{label}</DialogButton>;
 const set=rows[layout];
 return <Focusable ref={root} className="dai-keyboard" onCancelButton={pad(onClose)} onSecondaryButton={pad(backspace)} onOptionsButton={pad(space)}
   onSecondaryActionDescription={t("Стереть")} onOptionsActionDescription={t("Пробел")}>
  {set.map((row,n)=><Focusable key={layout+n} className="dai-key-row" flow-children="horizontal">
   {n===2&&layout!=="symbols"&&key("shift","⇧",()=>setShift(!upper),"wide"+(upper?" on":""),t("Заглавные"))}
   {row.map(value=>key(value,upper?capital(value):value,()=>type(value)))}
   {n===2&&(extraKeys[layout]||[]).map(value=>key(value,upper?capital(value):value,()=>type(value)))}
   {n===2&&key("erase","⌫",backspace,"wide",t("Стереть"))}
  </Focusable>)}
  <Focusable className="dai-key-row" flow-children="horizontal">
   {key("hide","▾",onClose,"wide",t("Скрыть клавиатуру"))}
   {key("symbols",layout==="symbols"?"АБВ":"123",()=>setLayout(layout==="symbols"?letters:"symbols"),"wide",t("Символы"))}
   {key("language",letters.toUpperCase(),switchLanguage,"wide",t("Раскладка"))}
   {key("space",t("Пробел"),space,"space")}
   {key("comma",",",()=>type(","))}
   {key("dot",".",()=>type("."))}
   {key("send","↵",onSend,"wide send",t("Отправить"),!canSend)}
  </Focusable>
 </Focusable>;
}
