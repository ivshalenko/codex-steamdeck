// Buttons at the bottom of the panel, where the thumb rests: "Назад" in the
// screens inside Deck AI, and voice, clear and send while the Steam keyboard
// is open. The header keeps only the logo and the name.
import {useEffect,useRef,useState,type ReactNode} from 'react';
import {DialogButton,Focusable} from '@decky/ui';
import {t} from './i18n';
import {BrandLogo} from './brand';
import {Icon} from './icons';

export function TitleBar(){
 return <span className="dai-title"><BrandLogo size={22}/><span className="dai-title-name">Deck AI</span></span>;
}
// Acts on the press itself: a moment later the field has lost the focus, the
// keyboard is closing and the button is gone. The pad still sends a click.
function Press({label,onPress,disabled=false,kind="",children}:{label:string;onPress:()=>void;disabled?:boolean;kind?:string;children:ReactNode}){
 const last=useRef(0);
 const act=()=>{const now=Date.now();if(disabled||now-last.current<700)return;last.current=now;onPress();};
 return <DialogButton className={"dai-bar-button "+kind} aria-label={label} disabled={disabled} onPointerDown={(e:{preventDefault:()=>void})=>{e.preventDefault();act();}} onClick={act}>{children}</DialogButton>;
}
type TypingProps={onBack:()=>void;onVoice:()=>void;onClear:()=>void;onSend:()=>void;canSend:boolean;hasText:boolean};
export function TypingBar({onBack,onVoice,onClear,onSend,canSend,hasText}:TypingProps){
 const [sure,setSure]=useState(false);
 useEffect(()=>{if(!sure)return;const timer=setTimeout(()=>setSure(false),2500);return()=>clearTimeout(timer);},[sure]);
 // "Назад" under the left thumb, "Отправить" under the right one.
 return <Focusable className="dai-bar dai-typing-bar" flow-children="row">
  <Press label={t("Назад")} kind="wide" onPress={onBack}>{t("Назад")}</Press>
  <Press label={t("Голос")} onPress={onVoice}><Icon name="microphone"/></Press>
  {/* Erasing everything takes two presses: a dictated message is long to redo. */}
  <Press label={t("Очистить")} disabled={!hasText} kind={sure?"sure":""} onPress={()=>{if(sure){onClear();setSure(false);}else setSure(true);}}>{sure?"✓?":"✕"}</Press>
  <Press label={t("Отправить")} disabled={!canSend} kind="wide send" onPress={onSend}>{t("Отправить")}</Press>
 </Focusable>;
}
export function BackBar({onBack}:{onBack:()=>void}){
 return <div className="dai-bar dai-back-bar"><DialogButton className="dai-bar-button wide" onClick={onBack}>{t("Назад")}</DialogButton></div>;
}
