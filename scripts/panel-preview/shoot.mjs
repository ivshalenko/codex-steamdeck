// Renders the panel with mocked Steam and backend, then saves screenshots.
//   npm i react@19 react-dom@19 esbuild puppeteer-core qrcode-generator@2.0.4   (in a local folder, never on the NAS)
//   NODE_MODULES=/that/folder/node_modules node scripts/panel-preview/shoot.mjs <output folder>
import {createRequire} from 'node:module';
import {mkdirSync,readFileSync,writeFileSync,mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,dirname,resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';

const here=dirname(fileURLToPath(import.meta.url));
const modules=resolve(process.env.NODE_MODULES||'node_modules');
const require=createRequire(join(modules,'x.js'));
const {build}=require('esbuild'),puppeteer=require('puppeteer-core');
const out=resolve(process.argv[2]||'panel-shots');mkdirSync(out,{recursive:true});
const work=mkdtempSync(join(tmpdir(),'deck-ai-preview-'));

await build({
 entryPoints:[join(here,'entry.tsx')],bundle:true,outfile:join(work,'app.js'),format:'iife',jsx:'automatic',
 nodePaths:[modules],alias:{'@decky/ui':join(here,'ui-mock.tsx'),'@decky/api':join(here,'api-mock.ts'),react:join(modules,'react'),'react-dom':join(modules,'react-dom')},
 loader:{'.png':'dataurl','.svg':'dataurl','.css':'text'},define:{'process.env.NODE_ENV':'"production"'},logLevel:'warning',
});
const page0=`<!doctype html><meta charset="utf-8"><style>
html,body{height:100%}body{margin:0;background:#0e141b;color:#f0f4f8;font-family:-apple-system,"Helvetica Neue",Arial,sans-serif}
button{font:inherit;color:inherit;background:#23303d;border:0;cursor:pointer}
input{font:inherit;width:100%;box-sizing:border-box;background:#23303d;color:inherit;border:0;padding:6px 8px}
#root{height:100vh}.preview-slot{display:flex;flex-direction:column;height:100vh}
.preview-modal{position:fixed;inset:0;background:#000b;display:flex;align-items:center;justify-content:center;z-index:99}
.preview-dialog{background:#23262e;padding:14px;margin:10px;border-radius:6px;font-size:13px}.preview-dialog h2{font-size:15px;margin:0 0 8px}
.preview-dialog div{display:flex;gap:6px;margin-top:10px}.preview-dialog button{flex:1;padding:8px}
</style><div id="root"></div><script src="app.js"></script>`;
writeFileSync(join(work,'index.html'),page0);

const done={'deck-ai-onboarding':'done'};
const click=text=>async page=>{
 const found=await page.evaluate(text=>{const node=[...document.querySelectorAll('button')].find(b=>(b.textContent+' '+(b.getAttribute('aria-label')||'')).includes(text));node?.click();return !!node;},text);
 if(!found)throw new Error('No button: '+text);
};
const wide={width:854,height:534};
const shots=[
 ['01-setup-service',{}],
 ['02-setup-sign-in',{storage:{'deck-ai-onboarding':'1','deck-ai-setup-service':'codex'}}],
 ['03-setup-waiting',{storage:{'deck-ai-onboarding':'1','deck-ai-setup-service':'claude'},claude:{state:'waiting',url:'https://claude.ai/oauth/authorize?example',browserOpened:true,acceptsCode:true,action:{id:'finish_in_browser',ru:'',en:''},message:{ru:'Войдите на открывшейся странице. Если она покажет код, вставьте его сюда.',en:'Sign in on the page that opened. If it shows a code, paste it here.'}}}],
 ['04-setup-key',{storage:{'deck-ai-onboarding':'1','deck-ai-setup-service':'tokenharbor'}}],
 ['05-setup-microphone',{storage:{'deck-ai-onboarding':'2'}}],
 ['06-chat',{storage:done}],
 ['07-chat-empty',{storage:done,messages:[]}],
 ['08-more',{storage:done,steps:[click('Ещё')]}],
 ['09-tools',{storage:done,steps:[click('Ещё'),click('Инструменты')]}],
 ['10-licences',{storage:done,steps:[click('Ещё'),click('Инструменты'),click('Лицензии')]}],
 ['11-approve-everything',{storage:done,steps:[click('Ещё'),click('Подтверждать всё')]}],
 ['12-one-hand-left-auto',{storage:{...done,'deck-ai-one-hand':'left'},snapshot:{autoApprove:true,autoApproveFull:true,autoApproveMinutes:30,autoApproveRemaining:1500}}],
 ['13-chat-english',{storage:{...done,'deck-ai-language':'en'}}],
 ['14-settings-fullscreen',{storage:done,fullscreen:true,viewport:wide,steps:[click('Настройки')]}],
 ['15-chat-fullscreen',{storage:done,fullscreen:true,viewport:wide}],
 ['16-tools-storage',{storage:done,steps:[click('Ещё'),click('Инструменты'),click('Хранилище')]}],
 ['17-default-first-run',{snapshot:{autoApprove:true,autoApproveFull:true,autoApproveDefault:true}}],
 ['18-default-settings',{storage:done,fullscreen:true,viewport:wide,snapshot:{autoApprove:true,autoApproveFull:true,autoApproveDefault:true},steps:[click('Настройки'),async page=>page.evaluate(()=>document.querySelector('.dai-auto-settings .dai-repair-error')?.scrollIntoView({block:'center'}))]}],
 ['19-default-toast',{storage:done,snapshot:{autoApprove:true,autoApproveFull:true,autoApproveDefault:true}}],
];
const work2=[{role:'user',id:'u1',text:'Отметь победу над боссом в четвёртом слоте'},
 ...[1,2,3,4,5,6].map(n=>({role:'tool',id:'t'+n,text:'$ ls ~/.local/share/Steam/steamapps/common\n[код 0]\n/home/deck/.local/share/Steam/steamapps/common/Game '+n})),
 {role:'assistant',id:'a1',text:'Исправил **четвёртый слот Silksong**. Награда **«Жемчужина глубин»** уже в инвентаре.\n\nСделал резервную копию. Загрузите четвёртый слот.'}];
shots.push(['20-chat-commands',{storage:done,messages:work2}]);
const openKeys=async page=>{await page.evaluate(()=>document.querySelector('.dai-draft-box').click());};
const typeKeys=text=>async page=>{for(const letter of text){await page.evaluate(letter=>{const node=[...document.querySelectorAll('.dai-key')].find(k=>k.textContent.toLowerCase()===letter||(letter===' '&&k.textContent==='Пробел'));node.click();},letter);}};
shots.push(['22-keyboard',{storage:done,steps:[openKeys,typeKeys('привет как дела')]}],['23-keyboard-symbols',{storage:done,steps:[openKeys,click('123')]}],['24-keyboard-fullscreen',{storage:done,fullscreen:true,viewport:wide,steps:[openKeys,typeKeys('аааллл')]}]);
const browser=await puppeteer.launch({executablePath:process.env.CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,userDataDir:join(work,'profile'),args:['--allow-file-access-from-files']});
let failed=0;
try{
 for(const [name,scenario] of shots){
  const page=await browser.newPage();const errors=[];
  page.on('pageerror',error=>errors.push(String(error.stack).slice(0,900)));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
  await page.setViewport({width:300,height:600,deviceScaleFactor:2,...scenario.viewport});
  await page.evaluateOnNewDocument(value=>{
   window.__scenario=value;localStorage.clear();localStorage.setItem('deck-ai-language','ru');
   for(const [key,item] of Object.entries(value.storage||{}))localStorage.setItem(key,item);
  },{...scenario,steps:undefined});
  await page.goto(pathToFileURL(join(work,'index.html')).href);
  const pause=()=>new Promise(r=>setTimeout(r,500));await pause();
  try{for(const step of scenario.steps||[]){await step(page);await pause();}}catch(error){errors.push(String(error));}
  // Anything wider than the view would be cut off in the Steam panel.
  const overflow=await page.evaluate(()=>[...document.querySelectorAll('.dai-root *')].filter(n=>{const r=n.getBoundingClientRect();return r.width&&r.right>innerWidth+1;}).slice(0,3).map(n=>n.className||n.tagName));
  if(overflow.length)errors.push('wider than the view: '+overflow.join(', '));
  await page.screenshot({path:join(out,name+'.png')});await page.close();
  console.log(name,errors.length?'PROBLEM '+errors.join(' | '):'ok');failed+=errors.length?1:0;
 }
}finally{await browser.close();}
process.exitCode=failed?1:0;
