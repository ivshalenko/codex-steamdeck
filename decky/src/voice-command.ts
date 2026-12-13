// "отправь" / "сотри" / "повтори": decide once per recording what to do.
import type {DictationDraft} from './dictation';
export type VoiceCommand='send'|'clear'|'repeat';
export type CommandPlan={id:string;action:VoiceCommand|'none';draft:string|null};
type Input={voiceCommand?:string|null;voiceState:string;voiceId?:string;voiceText:string;handled:string;discarded:string;session:DictationDraft|null;owner:string;draft:string};
const rendered=(base:string,text:string)=>text.trim()?(base?base.trimEnd()+' ':'')+text.trim()+' ':base;

export function planVoiceCommand(input:Input):CommandPlan|null{
 const {voiceCommand:command,voiceId:id,session}=input;
 if(command!=='send'&&command!=='clear'&&command!=='repeat')return null;
 if(input.voiceState!=='done'||!id||id===input.handled||id===input.discarded)return null;
 // Only a recording this panel saw, so a stale result can never send anything.
 if(session?.id!==id)return null;
 const skip:CommandPlan={id,action:'none',draft:null};
 if(session.thread!==input.owner)return skip;
 const final=rendered(session.base,input.voiceText);
 // The draft holds the live transcript or the final one; anything else was typed by the user.
 if(input.draft!==rendered(session.base,session.text)&&input.draft!==final)return skip;
 if(command==='clear')return {id,action:'clear',draft:''};
 if(command==='send'&&!final.trim())return {id,action:'none',draft:final};
 return {id,action:command,draft:final};
}

export function lastUserText(messages:{role:string;text:string}[]){
 for(let i=messages.length-1;i>=0;i--)if(messages[i].role==='user'&&messages[i].text.trim())return messages[i].text;
 return '';
}
