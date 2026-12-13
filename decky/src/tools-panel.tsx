import {readStats,faulty,statsKey} from './keyboard-watch';
import {useEffect,useRef,useState,type ReactNode} from 'react';
import {callable} from '@decky/api';
import {ConfirmModal,Dropdown,Focusable,TextField,showModal} from '@decky/ui';
import qrcode from 'qrcode-generator';
import {t,systemText,getUILanguage} from './i18n';
import {Action,GameCheckbox,Hint} from './controls';
import {Licences} from './licences';
import {runTool,formatSize,Cancelled,type ToolReply} from './jobs';
import {phoneCall,phoneStore} from './phone-client';

const toolCall=callable<[name:string,args?:Record<string,unknown>],ToolReply>('tool');
const toolPoll=callable<[job:string],ToolReply>('tool_result');

type Check={id:string;status:'ok'|'warn'|'fail';message:string;action:string};
export type Recovery={os_updated:boolean;needs_decky:boolean;missing:string[];can_restore:boolean;message:string;action:string};
type StorageItem={key:string;kind:string;appid:string;name?:string|null;size:number;installed:boolean;orphan:boolean;protected:boolean;reason:string;warning:string};
type Storage={items:StorageItem[];missing_libraries:string[];total:number};
type Game={appid:number;name:string;source:string;installed:boolean};
type Tool={tool:string;name:string};
type Proton={current:string;protondb:null|{found:boolean;reason?:string;tier?:string;trendingTier?:string;total?:number};installed:Tool[];suggestion:{tool:string|null;name?:string;note:string}};
type Diagnosis={current_proton:string;logs:{kind:string;modified:string}[];problems:{id:string;title:string;fix:string;evidence:string[]}[];notes:string[]};
type Itch={store:string;game_id:number;title:string;present:boolean;in_steam:boolean;name_taken:boolean;add_command:string|null;note?:string};
type Heroic={store:string;app_name:string;title:string;present:boolean;in_steam:boolean;name_taken:boolean;add_command:string};
type Applied={profile:string;manual?:boolean};
type Profiles={profiles:Record<string,{title:string;fps_limit:number}>;games:Record<string,{title?:string;applied?:Applied|null}>};
type Applied2={title:string;launch_options:string;launch_options_written:boolean;manual_steps:string[];warnings:string[]};
type Comparison={change:Record<string,{before:number;after:number;delta:number;percent:number|null}>;warnings:string[]};
type Battery={available:boolean;reason?:string;status?:string;percent?:number|null;power_w?:number|null;minutes_left?:number|null;minutes_to_full?:number|null};
type Backup={id:string;created:number;bytes:number;entries:number;label?:string;skippedCount?:number};
type JournalEntry={time:number;host?:string;kind?:string;command?:string;files?:string[];reason?:string};
type MemoryEntry={id:string;kind:string;title:string;details?:string;result?:string};

export type ToolsContext={
 readOnly:boolean;
 copy:(text:string)=>void;
 // Present only when the selected service can run commands.
 askAgent?:(command:string)=>void;
 open:(screen:string)=>void;
 recovery:Recovery|null;
 setRecovery:(value:Recovery)=>void;
};

export function loadRecovery(){return runTool<Recovery>(toolCall,toolPoll,'after_update');}
const games=new Map<number,Game>();

function KeyboardCheck(){
 const [stats,setStats]=useState(()=>readStats(localStorage.getItem(statsKey)));
 const bad=faulty(stats);
 return <Card><span className={'dai-check '+(bad?'bad':'ok')}>{bad?'!':'✓'} {bad?t('Клавиатура Steam теряет нажатия'):t('Клавиатура Steam: сбоев не замечено')}</span>
  <span>{t('Нажатий: {0}, не засчитано: {1}',stats.presses,stats.lost)}</span>
  {bad&&<span>{t('Что помогает: перезагрузить Steam Deck, обновить SteamOS, диктовать голосом или подключить физическую клавиатуру.')}</span>}
  {stats.presses>0&&<Action onClick={()=>{localStorage.removeItem(statsKey);setStats({presses:0,lost:0});}}>{t('Считать заново')}</Action>}
 </Card>;
}
function useTask(){
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[done,setDone]=useState('');
 const alive=useRef(true),lock=useRef(false);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const tool=<T,>(name:string,args:Record<string,unknown>={})=>runTool<T>(toolCall,toolPoll,name,args,{cancelled:()=>!alive.current});
 const go=(work:()=>Promise<void>)=>void(async()=>{
  if(lock.current)return;
  lock.current=true;setBusy(true);setError('');setDone('');
  try{await work();}
  catch(e){if(alive.current&&!(e instanceof Cancelled))setError(e instanceof Error?e.message:String(e));}
  finally{lock.current=false;if(alive.current)setBusy(false);}
 })();
 const status=<div className="dai-task-status">{busy&&<p className="dai-muted" role="status">{t('Выполняется…')}</p>}{error&&<p className="dai-repair-error" role="alert">{systemText(error)}</p>}{done&&<p className="dai-check ok" role="status">{systemText(done)}</p>}</div>;
 return {busy,error,go,tool,setDone,status};
}
function confirm(title:string,body:ReactNode,ok:string,onOK:()=>void){
 showModal(<ConfirmModal strTitle={title} strOKButtonText={ok} strCancelButtonText={t('Отмена')} onOK={onOK}><div style={{maxHeight:'40vh',overflow:'auto',whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{body}</div></ConfirmModal>);
}
// Focusable so the D-pad can scroll through read-only text.
function Card({children}:{children:ReactNode}){return <Focusable className="dai-card" focusClassName="dai-focused" onActivate={()=>{}}>{children}</Focusable>;}
const date=(seconds:number)=>new Date(seconds*1000).toLocaleString();
const english=()=>getUILanguage()!=='ru';

const groups=[
 {title:'Игры',items:[['games','Игры: Proton, профили, сохранения'],['profiles','Профили и батарея'],['heroic','Игры Heroic (GOG и Epic)'],['itch','Игры itch.io'],['storage','Хранилище']]},
 {title:'Если что-то сломалось',items:[['check','Самопроверка и восстановление'],['report','Отчёт о проблеме'],['journal','Журнал действий']]},
 {title:'Ещё',items:[['phone','Телефон как клавиатура'],['memory','Память об этом Deck'],['usage','Расход токенов'],['licences','Лицензии']]},
] as const;
const menu=groups.flatMap<readonly [string,string]>(group=>group.items);

export function ToolsPanel({screen,backAtBottom,...context}:ToolsContext&{screen:string}&{backAtBottom?:boolean}){
 const {open}=context;
 const title=screen.startsWith('game:')?games.get(Number(screen.slice(5)))?.name||screen.slice(5):t(menu.find(([id])=>id===screen)?.[1]||'Инструменты');
 return <div className="dai-stack-content dai-tools">
  {!backAtBottom&&<Action onClick={()=>open(screen==='menu'?'':screen.startsWith('game:')?'games':'menu')}>{t('Назад')}</Action>}
  <h3>{title}</h3>
  {context.readOnly&&<p className="dai-muted">{t('Режим только чтения: действия, меняющие устройство, отключены.')}</p>}
  {screen==='menu'&&groups.map(group=><div className="dai-tool-group" key={group.title}><h4>{t(group.title)}</h4>{group.items.map(([id,label])=><Action key={id} onClick={()=>open(id)}>{t(label)}</Action>)}</div>)}
  {screen==='check'&&<CheckScreen {...context}/>}
  {screen==='phone'&&<PhoneScreen {...context}/>}
  {screen==='games'&&<GamesScreen {...context}/>}
  {screen.startsWith('game:')&&<GameScreen key={screen} appid={Number(screen.slice(5))} {...context}/>}
  {screen==='profiles'&&<ProfilesScreen {...context}/>}
  {screen==='heroic'&&<HeroicScreen {...context}/>}
  {screen==='storage'&&<StorageScreen {...context}/>}
  {screen==='itch'&&<ItchScreen {...context}/>}
  {screen==='licences'&&<Licences/>}
  {screen==='report'&&<ReportScreen {...context}/>}
  {screen==='journal'&&<JournalScreen/>}
  {screen==='usage'&&<UsageScreen {...context}/>}
  {screen==='memory'&&<MemoryScreen {...context}/>}
 </div>;
}

function CheckScreen({readOnly,recovery,setRecovery}:ToolsContext){
 const task=useTask();const [checks,setChecks]=useState<Check[]|null>(null);
 const check=()=>task.go(async()=>{setChecks(null);setRecovery(await task.tool<Recovery>('after_update'));setChecks(await task.tool<Check[]>('self_check'));});
 useEffect(()=>{check();},[]);
 const restore=()=>task.go(async()=>{
  const result=await task.tool<{ok:boolean;message:string}>('restore_plugins');
  setRecovery(await task.tool<Recovery>('after_update'));
  if(!result.ok)throw new Error(result.message);
  task.setDone(result.message);
 });
 return <>
  {!!recovery?.missing.length&&<Card><strong>{systemText(recovery.message)}</strong><span>{systemText(recovery.action)}</span></Card>}
  {recovery?.can_restore&&<Action primary disabled={task.busy||readOnly} onClick={restore}>{t('Восстановить плагины')}</Action>}
  {task.status}
  <KeyboardCheck/>
  {checks?.map((item,i)=><Card key={item.id+i}><span className={'dai-check '+(item.status==='ok'?'ok':'bad')}>{item.status==='ok'?'✓':item.status==='warn'?'!':'✗'} {systemText(item.message)}</span>{item.action&&<span className="dai-muted">{systemText(item.action)}</span>}</Card>)}
  <Action disabled={task.busy} onClick={check}>{t('Проверить ещё раз')}</Action>
 </>;
}

function PhoneScreen({readOnly}:ToolsContext){
 const task=useTask();const [info,setInfo]=useState(phoneStore.snapshot());
 useEffect(()=>{const off=phoneStore.subscribe(setInfo);task.go(async()=>phoneStore.set(await phoneCall('info')));return off;},[]);
 const act=(action:string,value?:boolean)=>task.go(async()=>{
  if(action==='stop')await phoneStore.take();
  phoneStore.set(await phoneCall(action,value));
 });
 let qr='';
 if(info.running&&info.url){const code=qrcode(0,'M');code.addData(info.url);code.make();qr=code.createDataURL(5);}
 return <>
  <Hint text={t('Откройте адрес на телефоне в той же сети и введите код. Текст с телефона попадает в черновик чата и сам не отправляется.')}/>
  {!info.running?<Action primary disabled={task.busy||readOnly} onClick={()=>act('start')}>{t('Включить подключение телефона')}</Action>:<>
   <Card><strong className="dai-phone-url">{info.url}</strong>
    {info.code?<span className="dai-phone-code">{info.code}</span>:<span>{info.locked?t('Слишком много неверных кодов. Подождите несколько минут.'):info.paired?t('✓ Телефон подключён'):t('Код истёк. Запросите новый.')}</span>}
    {!!info.code&&<span className="dai-muted">{t('Код действует ещё {0} с',info.codeSeconds||0)}</span>}
    <span className="dai-muted">{t('Отключится без активности через {0} мин',Math.ceil((info.stopsIn||0)/60))}</span></Card>
   {qr&&<img className="dai-repair-qr" src={qr} alt={t('QR с адресом для телефона')}/>}
   {info.warning&&<p className="dai-notice">{t('Обычный HTTP в локальной сети: другие устройства в ней могут прочитать или подменить код, сеанс и сообщения. Используйте только в сети, которой доверяете.')}</p>}
   <GameCheckbox label={t('Разрешить отправку с телефона')} checked={!!info.sendEnabled} disabled={task.busy||readOnly} onChange={()=>{
    if(info.sendEnabled)act('send',false);
    else confirm(t('Разрешить отправку с телефона?'),t('Подключённый телефон сможет сам отправлять сообщения ИИ в текущий чат. При включённом «⚡ Авто» отправка с телефона не работает.'),t('Разрешить'),()=>act('send',true));
   }}/>
   <Action disabled={task.busy||readOnly} onClick={()=>act('new_code')}>{t('Новый код (отключит телефон)')}</Action>
   <Action disabled={task.busy} onClick={()=>act('stop')}>{t('Выключить')}</Action>
  </>}
  {task.status}
 </>;
}

function GamesScreen({open}:ToolsContext){
 const task=useTask();const [list,setList]=useState<Game[]|null>(null),[query,setQuery]=useState(''),[limit,setLimit]=useState(30);
 const load=()=>task.go(async()=>{const result=await task.tool<Game[]>('games');result.forEach(game=>games.set(game.appid,game));setList(result);});
 useEffect(()=>{load();},[]);
 const found=(list||[]).filter(game=>game.name.toLocaleLowerCase().includes(query.toLocaleLowerCase()));
 return <>{task.status}
  {task.error&&<Action onClick={load}>{t('Повторить')}</Action>}
  {list&&<TextField value={query} placeholder={t('Найти игру…')} onChange={e=>setQuery(e.target.value)}/>}
  {found.slice(0,limit).map(game=><Action key={game.source+game.appid} onClick={()=>open('game:'+game.appid)}>{game.name}{game.source==='non-steam'?t(' · не из Steam'):''}</Action>)}
  {found.length>limit&&<Action onClick={()=>setLimit(limit+30)}>{t('Показать ещё')}</Action>}
  {list&&!found.length&&<p className="dai-muted">{t('Игры не найдены.')}</p>}
 </>;
}

const profileNames:[string,string][]=[['battery','Батарея'],['balance','Баланс'],['smooth','Плавность'],['baseline','Замер без ограничения']];
const metricNames:Record<string,string>={logged_fps:'FPS',low_1_percent_fps:'1% low FPS',frametime_ms:'Кадр, мс',battery_power_w:'Батарея, Вт',cpu_power_w:'CPU, Вт',gpu_power_w:'GPU, Вт'};

function GameScreen({appid,readOnly,copy}:ToolsContext&{appid:number}){
 const task=useTask(),name=games.get(appid)?.name||String(appid);
 const [proton,setProton]=useState<Proton|null>(null),[choice,setChoice]=useState('');
 const [diagnosis,setDiagnosis]=useState<Diagnosis|null>(null);
 const [applied,setApplied]=useState<Applied2|null>(null),[comparison,setComparison]=useState<Comparison|null>(null),[after,setAfter]=useState('balance');
 const [backups,setBackups]=useState<Backup[]|null>(null);
 const locked=task.busy||readOnly;
 const loadProton=async()=>{const result=await task.tool<Proton>('proton',{appid});setProton(result);setChoice(result.suggestion.tool??result.current);};
 const loadBackups=async()=>setBackups(await task.tool<Backup[]>('list_backups',{appid}));
 const setTool=(value:string)=>confirm(t('Изменить версию Proton?'),name+'\n'+(value||t('По умолчанию Steam')),t('Изменить'),()=>task.go(async()=>{
  const result=await task.tool<{changed:boolean}>('set_proton',{appid,tool:value});await loadProton();
  task.setDone(result.changed?t('Версия Proton изменена. Подействует при следующем запуске.'):t('Эта версия уже выбрана.'));
 }));
 const apply=(profile:string,label:string)=>confirm(t('Применить профиль?'),name+' · '+label+'\n'+t('Изменятся параметры запуска игры и настройки MangoHud. Это можно отменить.'),t('Применить'),()=>task.go(async()=>{
  setApplied(await task.tool<Applied2>('apply_profile',{appid,profile}));
 }));
 return <>
  {task.status}
  <h4>Proton</h4>
  <Action disabled={task.busy} onClick={()=>task.go(loadProton)}>{t('Показать версию и рейтинг ProtonDB')}</Action>
  {proton&&<><Card>
    <span>{t('Сейчас: {0}',proton.current||t('По умолчанию Steam'))}</span>
    {proton.protondb?.found?<span>ProtonDB: {proton.protondb.trendingTier||proton.protondb.tier}{proton.protondb.total?t(' · отчётов: {0}',proton.protondb.total):''}</span>:<span className="dai-muted">ProtonDB: {systemText(proton.protondb?.reason||'')}</span>}
    <span>{t('Предложение: {0}',proton.suggestion.name||'—')}</span>
    <span className="dai-muted">{systemText(proton.suggestion.note)}</span></Card>
   <Dropdown menuLabel={t('Версия Proton')} selectedOption={choice} rgOptions={[{data:'',label:t('По умолчанию Steam')},...proton.installed.map(item=>({data:item.tool,label:item.name}))]} onChange={item=>setChoice(String(item.data))}/>
   <Action disabled={locked||choice===proton.current} onClick={()=>setTool(choice)}>{t('Применить версию')}</Action></>}
  <Action disabled={locked} onClick={()=>confirm(t('Вернуть прежнюю версию Proton?'),name,t('Вернуть'),()=>task.go(async()=>{const result=await task.tool<{tool:string}>('undo_proton',{appid});if(proton)await loadProton();task.setDone(t('Возвращено: {0}',result.tool||t('По умолчанию Steam')));}))}>{t('Отменить выбор Proton')}</Action>
  <h4>{t('Не запускается')}</h4>
  <Action disabled={task.busy} onClick={()=>task.go(async()=>setDiagnosis(await task.tool<Diagnosis>('diagnose',{appid})))}>{t('Разобрать логи')}</Action>
  {diagnosis&&<>
   {diagnosis.problems.map(problem=><Card key={problem.id}><strong>{systemText(problem.title)}</strong><span>{systemText(problem.fix)}</span><span className="dai-muted">{problem.evidence.join('\n')}</span></Card>)}
   {diagnosis.notes.map(note=><Card key={note}><span className="dai-muted">{systemText(note)}</span></Card>)}
   {!!diagnosis.logs.length&&<p className="dai-muted">{t('Прочитаны логи: {0}',diagnosis.logs.length)}</p>}
  </>}
  <h4>{t('Профиль производительности')}</h4>
  <Focusable className="dai-more-grid" flow-children="grid">{profileNames.map(([id,label])=><Action key={id} disabled={locked} onClick={()=>apply(id,t(label))}>{t(label)}</Action>)}</Focusable>
  {applied&&<Card><strong>{t('Профиль «{0}» применён',systemText(applied.title))}</strong>
   {applied.warnings.map(text=><span className="dai-repair-error" key={text}>{systemText(text)}</span>)}
   {applied.manual_steps.map(text=><span key={text}>{systemText(text)}</span>)}</Card>}
  {applied&&!applied.launch_options_written&&<Action onClick={()=>copy(applied.launch_options)}>{t('Копировать параметры запуска')}</Action>}
  <Action disabled={locked} onClick={()=>confirm(t('Отменить профиль?'),name,t('Отменить профиль'),()=>task.go(async()=>{const result=await task.tool<{manual_steps:string[];restored_launch_options:string}>('undo_profile',{appid});setApplied(null);task.setDone(result.manual_steps.length?t('Верните в «Параметры запуска»: {0}',result.restored_launch_options):t('Профиль отменён.'));}))}>{t('Отменить профиль')}</Action>
  <Dropdown menuLabel={t('Сравнить с замером без ограничения')} selectedOption={after} rgOptions={profileNames.slice(0,3).map(([data,label])=>({data,label:t(label)}))} onChange={item=>setAfter(String(item.data))}/>
  <Action disabled={task.busy} onClick={()=>task.go(async()=>{setComparison(null);setComparison(await task.tool<Comparison>('compare_profile',{appid,before:'baseline',after}));})}>{t('Сравнить замеры')}</Action>
  {comparison&&<Card>{Object.entries(comparison.change).map(([key,row])=><span key={key}>{t(metricNames[key]||key)}: {row.before} → {row.after}{row.percent===null?'':' ('+(row.percent>0?'+':'')+row.percent+'%)'}</span>)}{comparison.warnings.map(text=><span className="dai-muted" key={text}>{systemText(text)}</span>)}</Card>}
  <h4>{t('Управление')}</h4>
  <Action disabled={task.busy} onClick={()=>task.go(async()=>{await task.tool('open_layouts',{appid});})}>{t('Раскладки управления сообщества')}</Action>
  <h4>{t('Сохранения')}</h4>
  <Action disabled={locked} onClick={()=>task.go(async()=>{const result=await task.tool<Backup|null>('backup_saves',{appid});await loadBackups();if(!result)throw new Error(t('Сохранения не найдены.'));task.setDone(t('Копия создана: {0}',formatSize(result.bytes))+(result.skippedCount?t(' · пропущено: {0}',result.skippedCount):''));})}>{t('Сделать копию сохранений')}</Action>
  <Action disabled={task.busy} onClick={()=>task.go(loadBackups)}>{t('Показать копии')}</Action>
  {backups&&!backups.length&&<p className="dai-muted">{t('Копий пока нет.')}</p>}
  {backups?.map(backup=><Action key={backup.id} disabled={locked} onClick={()=>confirm(t('Восстановить сохранения?'),name+'\n'+date(backup.created)+'\n'+t('Сначала закройте игру. Файлы из копии заменят текущие; перед этим будет сделана копия текущих.'),t('Восстановить'),()=>task.go(async()=>{const result=await task.tool<{restored:number}>('restore_saves',{appid,backup:backup.id});await loadBackups();task.setDone(t('Восстановлено файлов: {0}',result.restored));}))}>{t('Восстановить')}: {date(backup.created)} · {formatSize(backup.bytes)}{backup.label==='before-restore'?t(' · перед восстановлением'):''}</Action>)}
 </>;
}

function ProfilesScreen({readOnly,open}:ToolsContext){
 const task=useTask();const [data,setData]=useState<Profiles|null>(null),[battery,setBattery]=useState<Battery|null>(null);
 const load=async()=>{setBattery(await task.tool<Battery>('battery'));setData(await task.tool<Profiles>('profiles'));};
 useEffect(()=>{task.go(load);},[]);
 const applied=Object.entries(data?.games||{}).filter(([,game])=>game.applied);
 return <>
  {battery&&<Card>{battery.available?<>
    <span>{t('Заряд: {0}%',battery.percent??'—')}{battery.power_w!=null?t(' · расход {0} Вт',battery.power_w):''}</span>
    {battery.minutes_left!=null&&<span>{t('Осталось примерно {0} мин',battery.minutes_left)}</span>}
    {battery.minutes_to_full!=null&&<span>{t('До полного заряда примерно {0} мин',battery.minutes_to_full)}</span>}
   </>:<span>{t('Батарея не найдена.')}</span>}</Card>}
  <Action disabled={task.busy} onClick={()=>task.go(load)}>{t('Обновить')}</Action>
  <h4>{t('Применённые профили')}</h4>
  {data&&!applied.length&&<p className="dai-muted">{t('Профили пока не применялись. Выберите игру в разделе «Игры».')}</p>}
  {applied.map(([appid,game])=><Action key={appid} onClick={()=>{if(!games.has(Number(appid)))games.set(Number(appid),{appid:Number(appid),name:game.title||appid,source:'steam',installed:true});open('game:'+appid);}}>{(game.title||appid)+' · '+t(profileNames.find(([id])=>id===game.applied?.profile)?.[1]||game.applied?.profile||'')}</Action>)}
  <Hint text={t('Файл обмена: deck-ai-profiles.json в домашней папке. Импорт только сохраняет настройки, ничего не применяя.')}/>
  <Action disabled={task.busy} onClick={()=>task.go(async()=>{const result=await task.tool<{profiles:number}>('export_profiles');task.setDone(t('Экспортировано профилей: {0}',result.profiles));})}>{t('Экспорт профилей')}</Action>
  <Action disabled={task.busy||readOnly} onClick={()=>confirm(t('Импортировать профили?'),t('Настройки из файла заменят одноимённые сохранённые профили.'),t('Импорт'),()=>task.go(async()=>{const result=await task.tool<{imported:unknown[]}>('import_profiles');await load();task.setDone(t('Импортировано профилей: {0}',result.imported.length));}))}>{t('Импорт профилей')}</Action>
  {task.status}
 </>;
}

function HeroicScreen({askAgent,copy,readOnly}:ToolsContext){
 const task=useTask();const [list,setList]=useState<Heroic[]|null>(null);
 useEffect(()=>{task.go(async()=>setList(await task.tool<Heroic[]>('heroic')));},[]);
 return <>{task.status}
  {list&&!list.length&&<p className="dai-muted">{t('Установленных игр Heroic не найдено.')}</p>}
  {list?.map(game=><div className="dai-section" key={game.store+game.app_name}><Card><strong>{game.title}</strong><span className="dai-muted">{game.store}{game.in_steam?t(' · уже в Steam'):game.name_taken?t(' · такое название уже есть в Steam'):''}{game.present?'':t(' · папка игры недоступна')}</span></Card>
   {!game.in_steam&&(askAgent?<Action disabled={readOnly} onClick={()=>askAgent(game.add_command)}>{t('Попросить агента добавить в Steam')}</Action>:<Action onClick={()=>copy(game.add_command)}>{t('Копировать команду добавления')}</Action>)}</div>)}
 </>;
}

function StorageScreen({readOnly}:ToolsContext){
 const task=useTask();const [report,setReport]=useState<Storage|null>(null),[selected,setSelected]=useState<string[]>([]),[limit,setLimit]=useState(20);
 const [refused,setRefused]=useState<{key:string;reason:string}[]>([]);
 const load=async()=>{setSelected([]);setReport(await task.tool<Storage>('storage_report'));};
 useEffect(()=>{task.go(load);},[]);
 const label=(item:StorageItem)=>(item.name||'AppID '+item.appid)+' · '+(item.kind==='shadercache'?t('кэш шейдеров'):t('префикс Proton'))+' · '+formatSize(item.size);
 const chosen=(report?.items||[]).filter(item=>!item.protected&&selected.includes(item.key));
 const total=chosen.reduce((sum,item)=>sum+item.size,0);
 const remove=()=>confirm(t('Удалить безвозвратно?'),chosen.map(item=>label(item)+(item.warning?'\n'+systemText(item.warning):'')).join('\n\n'),t('Удалить'),()=>task.go(async()=>{
  const result=await task.tool<{deleted:string[];refused:{key:string;reason:string}[];freed:number}>('delete_storage',{keys:chosen.map(item=>item.key)});
  setRefused(result.refused);await load();task.setDone(t('Удалено: {0} · освобождено {1}',result.deleted.length,formatSize(result.freed)));
 }));
 return <>
  {report&&<p className="dai-muted">{t('Всего кэшей и префиксов: {0}',formatSize(report.total))}</p>}
  {!!report?.missing_libraries.length&&<p className="dai-notice">{t('Часть библиотек Steam недоступна (вставьте SD-карту).')}</p>}
  {task.status}
  <Action disabled={task.busy} onClick={()=>task.go(async()=>{await task.tool('open_storage');})}>{t('Перенести игры между накопителями')}</Action>
  {refused.map(item=><p className="dai-repair-error" key={item.key}>{item.key.split('/').pop()}: {systemText(item.reason)}</p>)}
  {!!chosen.length&&<Action primary disabled={task.busy||readOnly} onClick={remove}>{t('Удалить выбранное ({0}) · {1}',chosen.length,formatSize(total))}</Action>}
  {report?.items.slice(0,limit).map(item=><div className="dai-storage-item" key={item.key}>
   <GameCheckbox label={label(item)} checked={selected.includes(item.key)} disabled={item.protected||task.busy||readOnly} onChange={()=>setSelected(old=>old.includes(item.key)?old.filter(key=>key!==item.key):[...old,item.key])}/>
   {item.orphan&&<small className="dai-muted">{t('Игра не установлена')}</small>}
   {item.reason&&<small className="dai-muted">{t('Защищено: ')}{systemText(item.reason)}</small>}
   {item.warning&&<small className="dai-repair-error">{systemText(item.warning)}</small>}
  </div>)}
  {(report?.items.length||0)>limit&&<Action onClick={()=>setLimit(limit+20)}>{t('Показать ещё')}</Action>}
  {!!chosen.length&&<Action primary disabled={task.busy||readOnly} onClick={remove}>{t('Удалить выбранное ({0}) · {1}',chosen.length,formatSize(total))}</Action>}
  <Action disabled={task.busy} onClick={()=>task.go(load)}>{t('Обновить')}</Action>
 </>;
}

function ItchScreen({askAgent,copy,readOnly}:ToolsContext){
 const task=useTask();const [list,setList]=useState<Itch[]|null>(null);
 useEffect(()=>{task.go(async()=>setList(await task.tool<Itch[]>('itch')));},[]);
 return <>{task.status}
  {list&&!list.length&&<p className="dai-muted">{t('Установленных игр itch.io не найдено.')}</p>}
  {list?.map(game=><div className="dai-section" key={game.game_id+game.title}><Card><strong>{game.title}</strong><span className="dai-muted">{game.in_steam?t('уже в Steam'):game.name_taken?t('такое название уже есть в Steam'):game.present?'itch.io':t('папка игры недоступна')}</span>{game.note&&<span className="dai-muted">{systemText(game.note)}</span>}</Card>
   {!game.in_steam&&game.add_command&&(askAgent?<Action disabled={readOnly} onClick={()=>askAgent(game.add_command!)}>{t('Попросить агента добавить в Steam')}</Action>:<Action onClick={()=>copy(game.add_command!)}>{t('Копировать команду добавления')}</Action>)}</div>)}
 </>;
}

function ReportScreen({copy}:ToolsContext){
 const task=useTask();const [report,setReport]=useState('');
 const lines=report.split('\n'),blocks:string[]=[];
 for(let i=0;i<lines.length;i+=8)blocks.push(lines.slice(i,i+8).join('\n'));
 return <>
  <p className="dai-muted">{t('Отчёт собирается на устройстве и никуда не отправляется. Проверьте текст перед тем, как кому-то его передать.')}</p>
  <Action disabled={task.busy} onClick={()=>task.go(async()=>setReport(await task.tool<string>('problem_report')))}>{t('Собрать отчёт')}</Action>
  {task.status}
  {report&&<><Action onClick={()=>{copy(report);task.setDone(t('Текст скопирован'));}}>{t('Копировать')}</Action>{blocks.map((block,i)=><Card key={i}><pre className="dai-snippet">{block}</pre></Card>)}</>}
 </>;
}

function JournalScreen(){
 const task=useTask();const [list,setList]=useState<JournalEntry[]|null>(null);
 useEffect(()=>{task.go(async()=>setList(await task.tool<JournalEntry[]>('journal')));},[]);
 return <>
  <p className="dai-muted">{t('Действия, разрешённые автоматически (до 50 последних).')}</p>{task.status}
  {list&&!list.length&&<p className="dai-muted">{t('Записей пока нет.')}</p>}
  {list?.map((item,i)=><Card key={i}><small className="dai-muted">{date(item.time)} · {item.host||'Steam Deck'}</small>{item.command&&<pre className="dai-snippet">{item.command.slice(0,400)}</pre>}{item.files?.slice(0,8).map(file=><span key={file}>{file}</span>)}{!item.command&&!item.files&&<span>{item.reason||item.kind}</span>}</Card>)}
 </>;
}

const services:Record<string,string>={codex:'Codex',claude:'Claude Code',deepseek:'DeepSeek',tokenharbor:'TokenHarbor'};
function UsageScreen({readOnly}:ToolsContext){
 const task=useTask();const [usage,setUsage]=useState<Record<string,string>|null>(null);
 const load=async()=>setUsage(await task.tool<Record<string,string>>('usage'));
 useEffect(()=>{task.go(load);},[]);
 const line=(text:string)=>{const shown=systemText(text);return english()?shown.replace(/неизвестно/g,'unknown').replace('(оценка CLI)','(CLI estimate)'):shown;};
 return <>{task.status}
  {usage&&!Object.keys(usage).length&&<p className="dai-muted">{t('Расход пока не учтён.')}</p>}
  {Object.entries(usage||{}).map(([name,text])=><Card key={name}><strong>{services[name]||name}</strong><span>{line(text)}</span></Card>)}
  <Action disabled={task.busy||readOnly||!usage||!Object.keys(usage).length} onClick={()=>confirm(t('Сбросить счётчики?'),t('Накопленный расход будет забыт.'),t('Сброс'),()=>task.go(async()=>{await task.tool('reset_usage');await load();}))}>{t('Сбросить счётчики')}</Action>
 </>;
}

function MemoryScreen({readOnly}:ToolsContext){
 const task=useTask();const [list,setList]=useState<MemoryEntry[]|null>(null),[limit,setLimit]=useState(20);
 const load=async()=>setList(await task.tool<MemoryEntry[]>('memory'));
 useEffect(()=>{task.go(load);},[]);
 return <>
  <Hint text={t('Что Deck AI помнит об установленном и исправленном на этом устройстве.')}/>{task.status}
  {list&&!list.length&&<p className="dai-muted">{t('Записей пока нет.')}</p>}
  {list?.slice(0,limit).map(item=><div className="dai-section" key={item.id}><Card><strong>{item.result==='worked'?'✓ ':item.result==='failed'?'✗ ':''}{item.title}</strong>{item.details&&<span className="dai-muted">{item.details}</span>}</Card>
   <Action disabled={task.busy||readOnly} onClick={()=>confirm(t('Забыть эту запись?'),item.title,t('Забыть'),()=>task.go(async()=>{await task.tool('forget',{id:item.id});await load();}))}>{t('Забыть')}</Action></div>)}
  {(list?.length||0)>limit&&<Action onClick={()=>setLimit(limit+20)}>{t('Показать ещё')}</Action>}
 </>;
}
