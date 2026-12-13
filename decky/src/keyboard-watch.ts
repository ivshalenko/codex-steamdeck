// Watches the Steam on-screen keyboard. Steam types some keys only when the
// finger lifts; if that lift never reaches it, the letter waits for the next
// tap and the player presses the same key again and again. Only counts are
// kept, never which keys or what was typed.
export type KeyStats={presses:number;lost:number};
export const statsKey='deck-ai-keyboard-stats';
export function readStats(raw:string|null):KeyStats{
 try{const value=JSON.parse(raw||'');if(Number.isFinite(value.presses)&&Number.isFinite(value.lost))return {presses:value.presses,lost:value.lost};}catch{}
 return {presses:0,lost:0};
}
// A few lost lifts among many presses can be a finger sliding off the screen.
export const faulty=(stats:KeyStats)=>stats.lost>=3&&stats.lost>=stats.presses*0.03;

export function createTracker(stored:KeyStats,save:(stats:KeyStats)=>void){
 const stats={...stored},down=new Set<number>();
 const report=()=>{
  if(stats.presses>2000){stats.presses=Math.round(stats.presses/2);stats.lost=Math.round(stats.lost/2);}
  save({...stats});
 };
 return {
  // still: fingers on the screen right now, this one included.
  start(id:number,still:number[]){
   for(const earlier of down)if(!still.includes(earlier)){down.delete(earlier);stats.lost++;}
   down.add(id);stats.presses++;report();
  },
  end(id:number){down.delete(id);},
  cancel(id:number){if(down.delete(id)){stats.lost++;report();}},
  // The keyboard closed: what is still down was never lifted.
  closed(){if(down.size){stats.lost+=down.size;down.clear();report();}},
 };
}

type Manager={IsShowingVirtualKeyboard?:{Value?:boolean}};
type SteamWindow={m_VirtualKeyboardManager?:Manager;VirtualKeyboardManager?:Manager;BrowserWindow?:Window};
const focused=():SteamWindow|undefined=>(globalThis as unknown as {SteamUIStore?:{GetFocusedWindowInstance?:()=>SteamWindow}}).SteamUIStore?.GetFocusedWindowInstance?.();
// Where the Steam keyboard starts, in pixels of its window; null when hidden.
export function steamKeyboardTop():number|null{
 try{
  const instance=focused(),manager=instance?.m_VirtualKeyboardManager||instance?.VirtualKeyboardManager;
  if(!manager?.IsShowingVirtualKeyboard?.Value)return null;
  const keys=Array.from(instance!.BrowserWindow!.document.querySelectorAll('[data-key]'));
  return keys.length?Math.min(...keys.map(key=>key.getBoundingClientRect().top))-4:null;
 }catch{return null;}
}

export function hideSteamKeyboard(){
 try{
  const instance=focused(),manager=(instance?.m_VirtualKeyboardManager||instance?.VirtualKeyboardManager) as {SetVirtualKeyboardHidden?:()=>void}|undefined;
  manager?.SetVirtualKeyboardHidden?.();
 }catch{}
}
export function startKeyboardWatch(onFault:()=>void){
 let told=false;
 const tracker=createTracker(readStats(localStorage.getItem(statsKey)),stats=>{
  localStorage.setItem(statsKey,JSON.stringify(stats));
  if(!told&&faulty(stats)){told=true;onFault();}
 });
 const onKey=(event:Event)=>!!(event.target as Element|null)?.closest?.('[data-key]');
 const listeners:[string,(event:Event)=>void][]=[
  ['touchstart',event=>{if(!onKey(event))return;const touch=event as TouchEvent,still=Array.from(touch.touches,item=>item.identifier);for(const item of Array.from(touch.changedTouches))tracker.start(item.identifier,still);}],
  ['touchend',event=>{for(const item of Array.from((event as TouchEvent).changedTouches))tracker.end(item.identifier);}],
  ['touchcancel',event=>{for(const item of Array.from((event as TouchEvent).changedTouches))tracker.cancel(item.identifier);}],
 ];
 let watched:Document|null=null;
 const listen=(doc:Document|null)=>{
  if(doc===watched)return;
  for(const [name,listener] of listeners){watched?.removeEventListener(name,listener,true);doc?.addEventListener(name,listener,{capture:true,passive:true});}
  watched=doc;
 };
 // The keyboard window exists only now and then; look for it now and then.
 const timer=setInterval(()=>{
  if(steamKeyboardTop()===null){tracker.closed();return;}
  listen(focused()?.BrowserWindow?.document||null);
 },500);
 return()=>{clearInterval(timer);listen(null);};
}
