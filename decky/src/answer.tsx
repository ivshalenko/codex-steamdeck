import {useState} from 'react';
import {DialogButton,Focusable} from '@decky/ui';
import {parseAnswer,shellCommand} from './assist';
import {t} from './i18n';

// Bold, inline code and headings; everything else stays as written.
function inline(text:string){
 return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`|^#{1,4} .+$)/m).map((part,n)=>{
  if(/^\*\*[^*\n]+\*\*$/.test(part))return <b key={n}>{part.slice(2,-2)}</b>;
  if(/^`[^`\n]+`$/.test(part))return <code key={n}>{part.slice(1,-1)}</code>;
  if(/^#{1,4} /.test(part))return <b key={n}>{part.replace(/^#+ /,"")}</b>;
  return part;
 });
}
// Ticks live for the plugin session, so they survive closing the panel.
const ticks=new Map<string,boolean>();
export function AnswerBody({id,text,onRun,runDisabled}:{id:string;text:string;onRun?:(command:string)=>void;runDisabled:boolean}){
 const [,redraw]=useState(0);
 return <Focusable className="dai-answer">{parseAnswer(text).map((block,index)=>{
  if(block.type==="text")return <div key={index}>{inline(block.text)}</div>;
  if(block.type==="steps")return <Focusable className="dai-card dai-steps" key={index}>{block.items.map((step,n)=>{
   const key=id+":"+index+":"+n+":"+step.text,done=ticks.get(key)??step.done;
   return <div className="dai-step" role="checkbox" aria-checked={done} key={n}><DialogButton className="dai-button" onClick={()=>{ticks.set(key,!done);redraw(value=>value+1);}}><span className="dai-check-box" aria-hidden="true">{done?"✓":""}</span><span className="dai-step-text">{step.mark?step.mark+". ":""}{inline(step.text)}</span></DialogButton></div>;
  })}</Focusable>;
  const command=block.closed?shellCommand(block.lang,block.code):"";
  return <Focusable className="dai-card dai-code" key={index}><pre>{block.code}</pre>{command&&onRun&&<DialogButton className="dai-button" disabled={runDisabled} onClick={()=>onRun(command)}>{t("▶ Выполнить")}</DialogButton>}</Focusable>;
 })}</Focusable>;
}
