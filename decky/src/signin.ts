// Pure helpers for the browser sign-in screen (backend: signin.py).
export type Text={ru:string;en:string};
export type SignInEntry={
 id:string;name:string;installed:boolean;signedIn:boolean|null;state:string;message:Text;
 action:(Text&{id:string})|null;url?:string;browserOpened?:boolean;acceptsCode?:boolean;userCode?:string;helpUrl?:string;error?:string;
};
export const services=[
 {id:"codex",name:"Codex · ChatGPT",note:"Нужен аккаунт ChatGPT"},
 {id:"claude",name:"Claude Code",note:"Нужен аккаунт Claude"},
 {id:"openrouter",name:"DeepSeek · OpenRouter",note:"Вход через браузер, есть бесплатные модели"},
 {id:"tokenharbor",name:"DeepSeek · TokenHarbor",note:"По ключу API"},
 {id:"custom",name:"Другой облачный ИИ",note:"OpenAI, Gemini, Groq и другие — по ключу API"},
] as const;
// The sign-in service id and the chat provider id differ only for OpenRouter.
export const providerFor=(service:string)=>service==="openrouter"?"deepseek":service;
export const serviceFor=(provider:string)=>provider==="deepseek"?"openrouter":provider;
export const usesKey=(service:string)=>service==="tokenharbor"||service==="custom"||service.startsWith("custom:");
export const pending=(entry:SignInEntry|null)=>!!entry&&entry.state!=="idle";
export type Step="signed"|"pending"|"key"|"recheck"|"signin";
export function nextStep(entry:SignInEntry):Step{
 if(pending(entry))return "pending";
 if(entry.signedIn===true)return "signed";
 const action=entry.action?.id;
 if(action==="unlock_storage"||action==="retry")return "recheck";
 if(action==="add_key"||action==="add_connection")return "key";
 return "signin";
}
// signin.py sends Russian and English; other languages translate the Russian text.
export const message=(entry:SignInEntry,language:string,translate:(source:string)=>string)=>{
 const text=entry.message;
 if(!text)return "";
 if(language==="ru"||language==="en")return text[language]||"";
 const translated=translate(text.ru);
 return translated&&translated!==text.ru?translated:text.en||"";
};
