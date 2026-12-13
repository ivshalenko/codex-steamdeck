import {useState,type ReactNode} from 'react';
import {DialogButton} from '@decky/ui';
import {t} from './i18n';
export function Action({children,onClick,disabled=false,primary=false,recording=false,selected,label}:{label?:string;children:ReactNode;onClick:()=>void;disabled?:boolean;primary?:boolean;recording?:boolean;selected?:boolean}) {
 return <DialogButton className={"dai-button"+(primary?" dai-primary":"")+(recording?" dai-recording":"")+(selected?" dai-selected":"")} aria-pressed={selected} aria-label={label} disabled={disabled} onClick={onClick}>{children}</DialogButton>;
}
export function GameCheckbox({checked,onChange,label,disabled=false}:{checked:boolean;onChange:()=>void;label?:string;disabled?:boolean}){
 const name=label||t("Игра");
 return <div className="dai-game-check" role="checkbox" aria-checked={checked} aria-label={name}><DialogButton className="dai-button" disabled={disabled} onClick={onChange}><span className="dai-check-box" aria-hidden="true">{checked?"✓":""}</span>{name}</DialogButton></div>;
}
// Explanations stay one press away.
export function Hint({text}:{text:string}){
 const [open,setOpen]=useState(false);
 return <div className="dai-hint"><DialogButton className="dai-button" aria-label={t("Что это")} aria-expanded={open} onClick={()=>setOpen(!open)}>?</DialogButton>{open&&<p className="dai-muted">{text}</p>}</div>;
}
