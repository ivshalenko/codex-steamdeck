import {callable} from '@decky/api';
import {createPhoneStore,type PhoneInfo} from './phone';
export const phoneCall=callable<[action:string,value?:boolean],PhoneInfo>('phone');
const phoneTake=callable<[action:string],{drafts:string[]}>('phone');
export const phoneStore=createPhoneStore({info:()=>phoneCall('info'),take:()=>phoneTake('take')});
