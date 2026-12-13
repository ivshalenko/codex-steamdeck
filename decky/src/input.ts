// Gamepad input rules, kept free of Steam imports so they can be tested.
// Numbers are @decky/ui GamepadButton values.
export const buttons={talk:3,l1:5,r1:6,backLeftUpper:23,backLeftLower:24,backRightUpper:25,backRightLower:26} as const;
export type Hand="off"|"left"|"right";
export const readHand=(raw:string|null):Hand=>raw==="left"||raw==="right"?raw:"off";
// X and Y stay as they are; one-hand mode adds the rear buttons of that side.
export function isTalk(button:number,hand:Hand){return button===buttons.talk||(hand==="left"&&button===buttons.backLeftUpper)||(hand==="right"&&button===buttons.backRightUpper);}
export function isSend(button:number,hand:Hand){return (hand==="left"&&button===buttons.backLeftLower)||(hand==="right"&&button===buttons.backRightLower);}
export function bumperTab<T extends string>(button:number,tabs:readonly T[],current:T):T|null{
 const step=button===buttons.l1?-1:button===buttons.r1?1:0;
 if(!step||!tabs.length)return null;
 const at=tabs.indexOf(current);
 return at<0?tabs[0]:tabs[(at+step+tabs.length)%tabs.length];
}
// One button for both styles: hold it while speaking (release stops), or tap to
// start and tap again to stop. A lost release leaves a tapped recording, which
// the silence and 90 second limits of the backend end by themselves.
type Hold={recording:()=>boolean;start:()=>Promise<unknown>;stop:()=>Promise<unknown>;now?:()=>number;holdMs?:number;duplicateMs?:number};
export function createHoldToTalk({recording,start,stop,now=Date.now,holdMs=500,duplicateMs=250}:Hold){
 let down=false,owns=false,starting=false,at=-Infinity,run:Promise<unknown>=Promise.resolve();
 const stopAfterStart=()=>void run.then(()=>stop(),()=>{});
 return {
  press(){
   // Steam may report one press twice (button event and action handler).
   if(now()-at<duplicateMs)return;
   down=true;owns=false;at=now();
   if(starting){stopAfterStart();return;}
   if(recording()){void stop();return;}
   owns=true;starting=true;run=start();
   const done=()=>{starting=false;};void run.then(done,done);
  },
  release(){
   if(!down)return;down=false;
   if(owns&&now()-at>=holdMs){owns=false;stopAfterStart();}
  },
  // The view is going away, so a release can no longer arrive.
  cancel(){if(down){down=false;if(owns){owns=false;stopAfterStart();}}},
 };
}
