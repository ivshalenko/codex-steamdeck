// Phone remote state. Text from the phone only ever lands in the draft.
export type PhoneInfo={running:boolean;url?:string;code?:string|null;codeSeconds?:number;paired?:boolean;sendEnabled?:boolean;locked?:boolean;stopsIn?:number;warning?:string};
type Api={info:()=>Promise<PhoneInfo>;take:()=>Promise<{drafts:string[]}>};
// ready() is false while there is no chat to receive text, or dictation is writing into the draft.
export type PhoneSink={ready:()=>boolean;append:(texts:string[])=>void};
type Timer={set:(fn:()=>void,ms:number)=>unknown;clear:(id:unknown)=>void};

export function appendDrafts(current:string,texts:string[]){
 const added=texts.map(text=>text.trim()).filter(Boolean).join('\n');
 if(!added)return current;
 const existing=current.trimEnd();
 return (existing?existing+' ':'')+added+' ';
}

export function createPhoneStore(api:Api,timer:Timer={set:(fn,ms)=>setTimeout(fn,ms),clear:id=>clearTimeout(id as ReturnType<typeof setTimeout>)}){
 let value:PhoneInfo={running:false},sink:PhoneSink|null=null,handle:unknown,generation=0,looping=false;
 const listeners=new Set<(value:PhoneInfo)=>void>();
 const publish=(next:PhoneInfo)=>{value=next;listeners.forEach(listener=>listener(next));};
 const take=async()=>{
  if(!sink?.ready())return;
  const result=await api.take();
  if(result.drafts.length)sink.append(result.drafts);
 };
 const halt=()=>{looping=false;generation++;if(handle!==undefined)timer.clear(handle);handle=undefined;};
 const loop=(mine:number)=>{handle=timer.set(()=>void(async()=>{
  try{
   await take();
   const next=await api.info();
   if(mine!==generation)return;
   publish(next);
   if(!next.running){halt();return;}
  }catch{}
  if(mine===generation)loop(mine);
 })(),2000);};
 return {
  snapshot:()=>value,
  subscribe:(listener:(value:PhoneInfo)=>void)=>{listeners.add(listener);return()=>{listeners.delete(listener);};},
  connect:(next:PhoneSink)=>{sink=next;},
  take,
  set:(next:PhoneInfo)=>{publish(next);if(!next.running)halt();else if(!looping){looping=true;loop(++generation);}},
  dispose:halt
 };
}
