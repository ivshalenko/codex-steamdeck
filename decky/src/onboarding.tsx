import {useEffect,useRef,useState,type ReactNode} from 'react';
import {callable} from '@decky/api';
import {Dropdown,Focusable,Navigation,TextField} from '@decky/ui';
import {t,systemText,getUILanguage,uiLanguages,type UILanguage} from './i18n';
import {Action,GameCheckbox,Hint} from './controls';
import {message,nextStep,pending,providerFor,services,usesKey,type SignInEntry} from './signin';

const signin=callable<[action:string,service?:string,code?:string,console?:boolean,switchAccount?:boolean],unknown>('signin');
const setProviderKey=callable<[key:string],unknown>('set_provider_key');
const customSave=callable<[name:string,baseUrl:string,models:string,key:string],{id:string}>('custom_save');

export type Setup={step:number;service:string};
type Props={
 step:number;service:string;onChange:(next:Setup)=>void;onClose:()=>void;
 // Selects the chat service in the backend once it is signed in.
 onProvider:(provider:string)=>Promise<void>;
 onLanguage:(language:UILanguage)=>Promise<void>;
 presets:{name:string;url:string}[];readOnly:boolean;
 // Set while delete-without-asking is still the factory default.
 approveDefault:boolean;onAskBeforeDelete:()=>Promise<void>;
 recording:boolean;processing:boolean;heard:string;micError:string;onMic:()=>void;
};
// Which service is being signed in; survives the panel closing behind the browser.
let awaiting="";

export function Onboarding(props:Props){
 const {step,service,onChange}=props;
 const [list,setList]=useState<SignInEntry[]>([]);
 const [error,setError]=useState(""),[busy,setBusy]=useState(false);
 const [code,setCode]=useState(""),[key,setKey]=useState(""),[preset,setPreset]=useState("");
 const [name,setName]=useState(""),[url,setUrl]=useState(""),[models,setModels]=useState("");
 const [apiBilling,setApiBilling]=useState(false),[replace,setReplace]=useState(false);
 const [tick,setTick]=useState(0);
 const alive=useRef(true),lock=useRef(false);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const entry=list.find(item=>item.id===service)||null;
 const listed=services.find(item=>item.id===service);
 const title=listed?t(listed.name):entry?.name||service;
 const fail=(e:unknown)=>{if(alive.current)setError(String(e instanceof Error?e.message:e));};
 const merge=(next:SignInEntry)=>{if(alive.current)setList(old=>[...old.filter(item=>item.id!==next.id),next]);};
 const refreshStatus=async()=>{const result=await signin("status") as {services:SignInEntry[]};if(alive.current)setList(result.services);};
 const go=(work:()=>Promise<void>)=>void(async()=>{
  if(lock.current)return;lock.current=true;setBusy(true);setError("");
  try{await work();}catch(e){fail(e);}finally{lock.current=false;if(alive.current)setBusy(false);}
 })();
 useEffect(()=>{setError("");setReplace(false);void refreshStatus().catch(fail);},[step,service]);
 // Live status while the backend installs or waits for the browser.
 const waiting=step===1&&pending(entry);
 useEffect(()=>{
  if(!waiting)return;
  const timer=setTimeout(()=>void refreshStatus().catch(()=>{}).then(()=>{if(alive.current)setTick(value=>value+1);}),1500);
  return()=>clearTimeout(timer);
 },[waiting,tick]);
 const finish=async(provider:string)=>{awaiting="";await props.onProvider(provider);if(alive.current){setKey("");setCode("");onChange({step:2,service:""});}};
 useEffect(()=>{if(step===1&&awaiting===service&&entry?.signedIn===true&&!pending(entry))go(()=>finish(providerFor(service)));},[entry?.signedIn,entry?.state]);
 const start=(switchAccount=false)=>go(async()=>{
  awaiting=service;merge(await signin("start",service,"",service==="claude"&&apiBilling,switchAccount) as SignInEntry);
 });
 const cancel=()=>go(async()=>{awaiting="";await signin("cancel",service);await refreshStatus();});
 const sendCode=()=>go(async()=>{merge(await signin("code",service,code.trim()) as SignInEntry);setCode("");});
 const saveKey=()=>go(async()=>{
  if(service==="custom"){
   const result=await customSave(name.trim(),url.trim(),models,key.trim());await finish(result.id);return;
  }
  // The key is stored for the selected service, so select it first.
  await props.onProvider(providerFor(service));await setProviderKey(key.trim());await finish(providerFor(service));
 });
 const open=(address:string)=>{Navigation.NavigateToExternalWeb(address);Navigation.CloseSideMenus();};

 const header=(label:string)=><><small className="dai-step-count">{t("Шаг {0} из 3",step+1)}</small><h3>{label}</h3></>;
 const problem=error&&<p className="dai-repair-error" role="alert">{systemText(error)}</p>;
 const bottom=(children:ReactNode)=><div className="dai-setup-bottom">{children}</div>;
 const skip=<Action onClick={()=>{awaiting="";props.onClose();}}>{t("Пропустить")}</Action>;

 if(step===2)return <Focusable className="dai-setup">
  {header(t("Проверка микрофона"))}
  <p className="dai-muted">{t("Необязательно. Запись никуда не отправляется.")}</p>
  <Action recording={props.recording} disabled={props.processing} onClick={props.onMic}>{props.recording?t("Стоп"):t("Проверить микрофон")}</Action>
  {props.processing&&<p className="dai-muted" role="status">{t("Завершаю распознавание…")}</p>}
  {props.heard&&<p role="status">{t("Услышано: ")}{props.heard}</p>}
  {props.micError&&<p className="dai-repair-error" role="alert">{systemText(props.micError)}</p>}
  <Action primary disabled={props.recording} onClick={props.onClose}>{t("Перейти в чат")}</Action>
  {bottom(<Action onClick={()=>onChange({step:0,service:""})}>{t("Назад")}</Action>)}
 </Focusable>;

 if(step!==1||!service)return <Focusable className="dai-setup">
  {header(t("Выберите сервис ИИ"))}
  {props.approveDefault&&<><p className="dai-repair-error" role="alert">{t("«Подтверждать всё» включено по умолчанию: агент без вопросов может удалять игры, файлы и сохранения и форматировать накопители. Вернуть удалённое нельзя.")}</p><Action disabled={busy} onClick={()=>go(props.onAskBeforeDelete)}>{t("Спрашивать перед удалением")}</Action></>}
  <Dropdown menuLabel={t("Язык интерфейса")} selectedOption={getUILanguage()} rgOptions={uiLanguages.map(([data,label])=>({data,label}))} onChange={item=>go(()=>props.onLanguage(item.data as UILanguage))}/>
  {[...services.filter(item=>item.id!=="custom"),...list.filter(item=>item.id.startsWith("custom:")).map(item=>({id:item.id,name:item.name,note:""})),services[services.length-1]].map(item=>{
   const signed=list.find(found=>found.id===item.id)?.signedIn===true;
   return <div className="dai-service" key={item.id}><Action onClick={()=>onChange({step:1,service:item.id})}><span>{item.id.startsWith("custom:")?item.name:t(item.name)}{signed?" ✓":""}</span>{item.note&&<small>{t(item.note)}</small>}</Action></div>;
  })}
  {problem}
  {bottom(skip)}
 </Focusable>;

 const kind=entry?nextStep(entry):null;
 const keyForm=usesKey(service)&&(kind==="key"||(kind==="signed"&&replace));
 return <Focusable className="dai-setup">
  {header(title)}
  {!entry&&!error&&<p className="dai-muted" role="status">{t("Проверяю вход…")}</p>}
  {entry&&<p className={"dai-setup-status"+(kind==="pending"?" live":"")} role="status">{message(entry,getUILanguage(),systemText)}</p>}
  {props.readOnly&&<p className="dai-muted">{t("Режим только чтения: действия, меняющие устройство, отключены.")}</p>}
  {kind==="signin"&&<>
   <Action primary disabled={busy||props.readOnly} onClick={()=>start()}>{busy?t("Открываю…"):t("Войти")}</Action>
   {service==="claude"&&<><GameCheckbox label={t("Оплата через API")} checked={apiBilling} onChange={()=>setApiBilling(!apiBilling)}/><Hint text={t("Отметьте, если платите за Claude по API (Anthropic Console), а не по подписке.")}/></>}
  </>}
  {kind==="pending"&&entry&&<>
   {entry.userCode&&<><p className="dai-muted">{t("Введите этот код на странице входа:")}</p><p className="dai-phone-code">{entry.userCode}</p></>}
   {entry.url&&<Action primary={!entry.browserOpened} onClick={()=>open(entry.url!)}>{t("Открыть страницу входа")}</Action>}
   {entry.url&&entry.browserOpened===false&&<p className="dai-login-url">{entry.url}</p>}
   {entry.acceptsCode&&entry.state==="waiting"&&<><TextField value={code} placeholder={t("Код со страницы входа")} onChange={e=>setCode(e.target.value)}/><Action disabled={busy||!code.trim()} onClick={sendCode}>{t("Отправить код")}</Action></>}
   <Action onClick={cancel}>{t("Отмена")}</Action>
  </>}
  {keyForm&&<>
   {service==="custom"&&<>
    <Dropdown menuLabel={t("Сервис")} strDefaultLabel={t("Выберите сервис")} selectedOption={preset} rgOptions={[...props.presets.map(item=>({data:item.url,label:item.name})),{data:"own",label:t("Свой адрес")}]} onChange={item=>{const value=String(item.data);setPreset(value);const found=props.presets.find(x=>x.url===value);setUrl(found?found.url:"");setName(found?found.name.split(" · ")[0]:"");}}/>
    {preset==="own"&&<><TextField value={name} placeholder={t("Название (например, Groq)")} onChange={e=>setName(e.target.value)}/><TextField value={url} placeholder={t("Адрес API, например https://api.groq.com/openai/v1")} onChange={e=>setUrl(e.target.value)}/><TextField value={models} placeholder={t("Модели через запятую (необязательно)")} onChange={e=>setModels(e.target.value)}/></>}
   </>}
   <TextField bIsPassword value={key} placeholder={t("Ключ API")} onChange={e=>setKey(e.target.value)}/>
   <Action primary disabled={busy||props.readOnly||!key.trim()||(service==="custom"&&(!name.trim()||!url.trim()))} onClick={saveKey}>{busy?t("Проверяю…"):t("Войти")}</Action>
   {entry?.helpUrl&&<Action onClick={()=>open(entry.helpUrl!)}>{t("Где взять ключ")}</Action>}
   <Hint text={t("Ключ хранится в системном хранилище SteamOS.")}/>
  </>}
  {kind==="recheck"&&<Action primary disabled={busy} onClick={()=>go(refreshStatus)}>{t("Проверить снова")}</Action>}
  {kind==="signed"&&!replace&&<>
   <Action primary disabled={busy} onClick={()=>go(()=>finish(providerFor(service)))}>{t("Продолжить")}</Action>
   {usesKey(service)?<Action onClick={()=>setReplace(true)}>{t("Заменить ключ")}</Action>:<Action disabled={busy||props.readOnly} onClick={()=>start(true)}>{t("Другой аккаунт")}</Action>}
  </>}
  {problem}
  {bottom(<><Action onClick={()=>{if(pending(entry))cancel();awaiting="";onChange({step:0,service:""});}}>{t("Назад")}</Action>{skip}</>)}
 </Focusable>;
}
