// Panel tools: a tool call either answers at once or returns a job to poll.
export type ToolReply={state:'done'|'running'|'failed';result?:unknown;error?:string;job?:string};
type Options={wait?:(ms:number)=>Promise<void>;cancelled?:()=>boolean;interval?:number};
export class Cancelled extends Error{}

export async function runTool<T>(call:(name:string,args:Record<string,unknown>)=>Promise<ToolReply>,poll:(job:string)=>Promise<ToolReply>,name:string,args:Record<string,unknown>={},options:Options={}):Promise<T>{
 const wait=options.wait||((ms:number)=>new Promise<void>(done=>setTimeout(done,ms)));
 const stopped=()=>!!options.cancelled?.();
 let reply=await call(name,args);
 const job=reply.job;
 let lost=0,delay=options.interval||400;
 while(reply.state==='running'&&job){
  await wait(delay);
  if(stopped())throw new Cancelled();
  delay=Math.min(2000,Math.round(delay*1.3));
  // A slow or restarting bridge may miss one poll; the job keeps running.
  try{reply=await poll(job);lost=0;}catch(error){if(++lost>=3)throw error;}
 }
 if(reply.state==='failed')throw new Error(reply.error||'');
 return reply.result as T;
}

export function formatSize(bytes:number){
 if(!(bytes>0))return '0 MB';
 const gb=bytes/1024**3;
 return gb>=1?gb.toFixed(1)+' GB':Math.max(1,Math.round(bytes/1024**2))+' MB';
}
