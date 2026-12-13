// The panel header. While the Steam keyboard is open the back arrow, which
// would leave the plugin, gives way to "keyboard down" and a few buttons.
import {useEffect,useRef,useState,type ReactNode} from 'react';
import {DialogButton} from '@decky/ui';
import {t} from './i18n';
import {BrandLogo} from './brand';
import {Icon} from './icons';

export type TypingActions={close:()=>void;voice:()=>void;clear:()=>void;send:()=>void};
export type TypingState={actions:TypingActions|null;canSend:boolean;hasText:boolean};
const idle:TypingState={actions:null,canSend:false,hasText:false};
let current=idle;
const listeners=new Set<(state:TypingState)=>void>();
export const typingBar={
 set(next:TypingState|null){current=next||idle;for(const listener of listeners)listener(current);},
 get:()=>current,
 subscribe(listener:(state:TypingState)=>void){listeners.add(listener);return()=>{listeners.delete(listener);};},
};
// Acts on the press itself: a moment later the field has lost the focus, the
// keyboard is closing and the button is gone. The pad still sends a click.
function Press({label,onPress,disabled=false,kind="",children}:{label:string;onPress:()=>void;disabled?:boolean;kind?:string;children:ReactNode}){
 const last=useRef(0);
 const act=()=>{const now=Date.now();if(disabled||now-last.current<700)return;last.current=now;onPress();};
 return <DialogButton className={"dai-head-button "+kind} aria-label={label} disabled={disabled} onPointerDown={(e:{preventDefault:()=>void})=>{e.preventDefault();act();}} onClick={act}>{children}</DialogButton>;
}
export function TitleBar(){
 const [state,setState]=useState(typingBar.get);
 const [sure,setSure]=useState(false);
 useEffect(()=>typingBar.subscribe(setState),[]);
 useEffect(()=>{if(!sure)return;const timer=setTimeout(()=>setSure(false),2500);return()=>clearTimeout(timer);},[sure]);
 const actions=state.actions;
 if(!actions)return <span className="dai-title"><BrandLogo size={22}/><span>Deck AI</span></span>;
 return <span className="dai-title dai-title-typing">
  <Press label={t("Скрыть клавиатуру")} onPress={actions.close}>↓</Press>
  <BrandLogo size={22}/>
  <span className="dai-head-gap"/>
  <Press label={t("Голос")} onPress={actions.voice}><Icon name="microphone"/></Press>
  {/* Erasing everything takes two presses: a dictated message is long to redo. */}
  <Press label={t("Очистить")} disabled={!state.hasText} kind={sure?"sure":""} onPress={()=>{if(sure){actions.clear();setSure(false);}else setSure(true);}}>{sure?"✓?":"✕"}</Press>
  <Press label={t("Отправить")} disabled={!state.canSend} kind="send" onPress={actions.send}>➤</Press>
 </span>;
}
