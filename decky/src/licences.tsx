import {Focusable} from '@decky/ui';
import {t} from './i18n';

// Summary of docs/LICENSES-THIRD-PARTY.md (checked 2026-12-13, 1.0.0-rc.27).
const groups:{title:string;items:[string,string][]}[]=[
 {title:"В составе Deck AI",items:[
  ["websockets 15.0.1","BSD-3-Clause"],["@decky/api 1.1.3","LGPL-2.1"],["qrcode-generator 2.0.4","MIT"],
  ["OpenAI Codex 0.166.0","Apache-2.0"],["Ratatui (Codex)","MIT"],
 ]},
 {title:"Внутри пакета Codex",items:[
  ["GStreamer 1.28.6","LGPL-2.1"],["GLib 2.88.3","LGPL-2.1+"],["proxy-libintl 0.5","LGPL (GNU Library GPL 2)"],["libffi, PCRE2","MIT / BSD-3-Clause"],
  ["Opus, zlib, sljit","собственные уведомления"],["bubblewrap","LGPL"],["ripgrep","Unlicense / MIT"],
 ]},
 {title:"Скачивается на устройство",items:[
  ["Vosk и модели","Apache-2.0"],["faster-whisper и модели","MIT"],["CTranslate2, onnxruntime","MIT"],["huggingface-hub, tokenizers","Apache-2.0"],
  ["PyAV","BSD-3-Clause"],["tqdm","MPL-2.0 / MIT"],["piper-tts 1.8.0","GPL-3.0-or-later"],["pathvalidate","MIT"],
  ["Голоса Piper","у каждого голоса свои условия"],["Decky Loader","GPL-2.0"],
 ]},
];

export function Licences(){
 return <>
  <p className="dai-muted">{t("Deck AI распространяется по лицензии Apache-2.0. Ниже — сторонние компоненты.")}</p>
  {groups.map(group=><Focusable className="dai-card" focusClassName="dai-focused" key={group.title} onActivate={()=>{}}><strong>{t(group.title)}</strong>{group.items.map(([name,licence])=><span className="dai-licence" key={name}><span>{t(name)}</span><span className="dai-muted">{t(licence)}</span></span>)}</Focusable>)}
  <p className="dai-muted">{t("Claude Code вы ставите по условиям Anthropic. Названия и логотипы принадлежат их владельцам. Полный список: docs/LICENSES-THIRD-PARTY.md.")}</p>
 </>;
}
