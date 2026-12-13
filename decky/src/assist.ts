// Pure helpers for the panel's beginner features. UI strings are translation keys.
import type {QuickAction} from './quick';

// A scenario only fills the draft; the player reviews and sends it.
export const scenarios=[
 {id:"install",label:"Поставить игру",prompt:"Помоги поставить игру на мой Steam Deck. Спроси, откуда она (Steam, другой магазин или свой файл), проверь свободное место и совместимость, объясни шаги и ничего не устанавливай без моего согласия. Игра:"},
 {id:"launch",label:"Починить запуск",prompt:"Игра не запускается или вылетает. Найди причину по логам и версии Proton, предлагай исправления по одному, начиная с самого безопасного, и спрашивай меня перед изменениями. Игра:"},
 {id:"battery",label:"Экономить батарею",prompt:"Помоги экономить батарею. Спроси, сколько я хочу играть, и по шагам предложи настройки Steam Deck и игры: лимит кадров, частоту экрана, TDP, яркость и графику. Скажи, чем я жертвую. Игра:"},
 {id:"controls",label:"Настроить управление",prompt:"Помоги настроить управление. Спроси, что мне неудобно, и по шагам предложи раскладку Steam Input: кнопки, стики, гироскоп и трекпады, и как её включить. Игра:"},
] as const;
export function withScenario(draft:string,prompt:string,game=""){
 const current=draft.trim();
 if(current.includes(prompt))return draft;
 return (current?current+" ":"")+prompt+" "+game;
}

export type Step={mark:string;text:string;done:boolean};
export type Block=
 {type:"text";text:string}|
 {type:"code";lang:string;code:string;closed:boolean}|
 {type:"steps";items:Step[]};
const openFence=/^(\s*)(`{3,}|~{3,})\s*([^`\s]*)[^`]*$/;
const stepLine=/^ {0,3}(?:(\d{1,2})[.)](?:\s+\[([ xX])\])?|[-*+]\s+\[([ xX])\])\s+(\S.*)$/;
export function parseAnswer(source:string):Block[]{
 const lines=source.replace(/\r\n?/g,"\n").split("\n"),blocks:Block[]=[];
 let text:string[]=[];
 const flush=()=>{const value=text.join("\n").replace(/^\n+|\s+$/g,"");if(value)blocks.push({type:"text",text:value});text=[];};
 for(let i=0;i<lines.length;i++){
  const fence=openFence.exec(lines[i]);
  if(fence){
   const [,indent,marker,lang]=fence,code:string[]=[];let closed=false;
   for(i++;i<lines.length;i++){
    const end=lines[i].trim();
    if(end.length>=marker.length&&end===marker[0].repeat(end.length)){closed=true;break;}
    code.push(lines[i].startsWith(indent)?lines[i].slice(indent.length):lines[i]);
   }
   flush();blocks.push({type:"code",lang:lang.toLowerCase(),code:code.join("\n"),closed});
   continue;
  }
  if(!stepLine.test(lines[i])){text.push(lines[i]);continue;}
  const items:Step[]=[],start=i;let explicit=false,end=i;
  for(;i<lines.length;i++){
   const match=stepLine.exec(lines[i]);
   if(match){
    const box=match[2]??match[3];
    explicit=explicit||box!==undefined||Number(match[1])>1;
    items.push({mark:match[1]||"",text:match[4],done:box==="x"||box==="X"});end=i;
   }else if(/^\s{2,}\S/.test(lines[i])&&!openFence.test(lines[i])){items[items.length-1].text+="\n"+lines[i].trim();end=i;}
   else if(lines[i].trim())break;
  }
  i=end;
  // A lone "1. …" line is ordinary prose, not a checklist.
  if(items.length<2&&!explicit){text.push(...lines.slice(start,end+1));continue;}
  flush();blocks.push({type:"steps",items});
 }
 flush();return blocks;
}

// What "Выполнить" would ask for. Empty means the block is not a shell command.
export function shellCommand(lang:string,code:string){
 const session=["console","terminal","shellsession","shell-session"].includes(lang);
 if(!session&&!["bash","sh","shell","zsh"].includes(lang))return "";
 const lines=code.split("\n"),filled=lines.filter(line=>line.trim());
 const prompts=filled.filter(line=>line.startsWith("$ "));
 // Terminal transcripts mix commands with output: take the prompted lines only.
 if(session||(prompts.length&&prompts.length===filled.length))return prompts.map(line=>line.slice(2)).join("\n").trim();
 return code.trim();
}
export function runPrompt(intro:string,command:string){
 const longest=Math.max(2,...(command.match(/`+/g)||[]).map(run=>run.length));
 const fence="`".repeat(longest+1);
 return intro+"\n\n"+fence+"sh\n"+command+"\n"+fence;
}

export type Favourite={source:string}|{error:"empty"|"long"|"full"|"exists"};
// Favourites are the existing quick phrases: one "label | text" per line.
export function addFavourite(current:QuickAction[],phrase:string):Favourite{
 const text=phrase.replace(/\s*\n\s*/g," ").trim();
 if(!text)return {error:"empty"};
 if(text.length>2000)return {error:"long"};
 if(current.some(([,value])=>value===text))return {error:"exists"};
 if(current.length>=8)return {error:"full"};
 const base=text.replace(/\|/g," ").trim().slice(0,24).trim()||"★";
 let label=base;
 for(let n=2;current.some(([name])=>name===label);n++)label=base.slice(0,21).trim()+" "+n;
 return {source:[...current,[label,text]].map(([name,value])=>name+" | "+value).join("\n")};
}

export const onboardingKey="deck-ai-onboarding";
// null: finished or skipped. Otherwise the step to resume, 0..2.
export function readOnboarding(raw:string|null){
 if(raw==="done")return null;
 const step=Number(raw);
 return Number.isInteger(step)&&step>0&&step<3?step:0;
}
