// Fake backend. A screenshot scenario sets window.__scenario before the bundle runs.
const scenario:any=(window as any).__scenario||{};
const pair=(ru:string,en:string)=>({ru,en});
const entry=(id:string,extra:object)=>({id,name:id,installed:true,signedIn:false,state:'idle',message:pair('Нужно войти в аккаунт.','You need to sign in.'),action:{id:'sign_in',ru:'Войти через браузер',en:'Sign in with the browser'},...extra});
const services=[
 entry('codex',{}),
 entry('claude',scenario.claude||{}),
 entry('openrouter',{signedIn:true,action:null,message:pair('Вход выполнен, можно пользоваться.','Signed in and ready.')}),
 entry('tokenharbor',{action:{id:'add_key',ru:'Добавить ключ',en:'Add a key'},helpUrl:'https://tokenharbor.ai',message:pair('Нужен API-ключ этого сервиса.','This service needs an API key.')}),
 entry('custom',{action:{id:'add_connection',ru:'Подключить сервис',en:'Connect a service'},message:pair('Можно добавить любой облачный ИИ по его API-ключу.','Add any cloud AI with its API key.')}),
];
const snapshot={
 ready:true,status:'Готов',provider:'codex',sshHosts:[],account:{email:'player@example.test'},
 threads:[{id:'t1',name:'Proton для старой игры',updatedAt:1}],threadId:'t1',active:false,
 messages:scenario.messages??[
  {id:'1',role:'user',text:'Игра вылетает на заставке. Что проверить?'},
  {id:'2',role:'assistant',text:'Сначала смените версию Proton, затем проверьте логи:\n\n```bash\nls ~/steam-*.log\n```'},
 ],
 models:[{id:'m',name:'GPT-5.5',efforts:[],defaultEffort:'',tiers:['default']}],model:'m',effort:'',tier:'default',
 screenshots:[],videos:[],outbox:[],voiceState:'idle',voiceText:'',voiceError:'',speechReady:false,
 autoApprove:false,autoApproveFull:false,autoApproveMinutes:0,autoApproveRemaining:null,
 presets:[{name:'OpenAI',url:'https://api.openai.com/v1'},{name:'Groq',url:'https://api.groq.com/openai/v1'}],
 ...scenario.snapshot,
};
const replies:Record<string,(...args:any[])=>unknown>={
 signin:()=>({services}),
 keyboard_status:()=>({supported:false}),
 tool:(name:string)=>name==='self_check'&&scenario.checks?{state:'done',result:scenario.checks}:name==='storage_report'?{state:'done',result:{items:[{key:'a',kind:'shadercache',appid:'620',name:'Portal 2',size:2.4e9,installed:true,orphan:false,protected:false,reason:'',warning:''}],missing_libraries:[],total:2.4e9}}:({state:'done',result:{os_updated:false,needs_decky:false,missing:[],can_restore:false,message:'',action:''}}),
 update_status:()=>({installed:{plugin:'1.0.0-rc.27'},preferences:{automatic:false,channel:'automatic'}}),
 library_status:()=>({available:false,hasBackup:false,version:''}),
 poll_events:()=>({latest:0,notifications:[]}),
 repair_status:()=>({case:null,remote:{state:'off'}}),
 phone:()=>({running:false}),
};
export function callable(name:string){return async(...args:unknown[])=>replies[name]?replies[name](...args):snapshot;}
export const definePlugin=(factory:()=>unknown)=>factory;
const routes:Record<string,any>={};(window as any).__routes=routes;
export const routerHook={addRoute:(path:string,page:unknown)=>{routes[path]=page;},removeRoute(){}};
// A stand-in for the Steam notification, so its text can be read in a screenshot.
export const toaster={toast(value:any){const node=document.createElement('div');node.style.cssText='position:fixed;left:8px;right:8px;bottom:8px;z-index:100;background:#2b3442;border:1px solid #8fd3ff;border-radius:6px;padding:8px 10px;font-size:12px';const title=document.createElement('b'),body=document.createElement('div');title.textContent=String(value?.title||'');body.textContent=String(value?.body||'');node.append(title,body);document.body.append(node);}};
