// Plain-HTML stand-ins for the Steam components the panel uses.
import {forwardRef,useState,useEffect,type ReactNode} from 'react';
export const GamepadButton={INVALID:0,OK:1,CANCEL:2,SECONDARY:3,OPTIONS:4,BUMPER_LEFT:5,BUMPER_RIGHT:6} as const;
export const DialogButton=({className='',children,...props}:any)=><button type="button" className={'DialogButton '+className} {...props}>{children}</button>;
const steamOnly=['flow-children','focusClassName','onActivate','onSecondaryButton','onSecondaryActionDescription','onOptionsButton','onOptionsActionDescription','actionDescriptionMap','onButtonDown','onButtonUp','onCancel'];
export const Focusable=forwardRef(({children,...props}:any,ref:any)=>{
 const html=Object.fromEntries(Object.entries(props).filter(([key])=>!steamOnly.includes(key)));
 return <div ref={ref} {...html} onClick={props.onActivate}>{children}</div>;
});
export const ScrollPanel=forwardRef(({children,...props}:any,ref:any)=><div ref={ref} {...props}>{children}</div>);
export const TextField=({bIsPassword,...props}:any)=><div className="DialogInput_Wrapper"><input className="DialogInput" type={bIsPassword?'password':'text'} {...props}/></div>;
export const Dropdown=({selectedOption,rgOptions=[],strDefaultLabel,disabled}:any)=><button type="button" role="combobox" aria-expanded="false" className="DialogButton" disabled={disabled}><span className="DialogDropDown_CurrentDisplay">{rgOptions.find((o:any)=>o.data===selectedOption)?.label??strDefaultLabel??''}</span> ▾</button>;
let show:(node:ReactNode)=>void=()=>{};
export function ModalHost(){
 const [node,setNode]=useState<ReactNode>(null);
 useEffect(()=>{show=setNode;},[]);
 return node?<div className="preview-modal">{node}</div>:null;
}
export const showModal=(node:ReactNode)=>show(node);
export const ConfirmModal=({strTitle,strDescription,strOKButtonText,strCancelButtonText,bAlertDialog,onOK,children}:any)=><div className="preview-dialog"><h2>{strTitle}</h2>{strDescription&&<p>{strDescription}</p>}{children}<div><button onClick={()=>{onOK?.();show(null);}}>{strOKButtonText}</button>{!bAlertDialog&&<button onClick={()=>show(null)}>{strCancelButtonText}</button>}</div></div>;
export const Navigation={Navigate(){},NavigateToExternalWeb(){},CloseSideMenus(){},OpenQuickAccessMenu(){}};
export const Router={MainRunningAppID:undefined,Navigate(){}};
