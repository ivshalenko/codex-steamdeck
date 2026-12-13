import {callable} from '@decky/api';
import {ConfirmModal,Focusable,showModal} from '@decky/ui';
import {t} from './i18n';
import {Action,GameCheckbox,Hint} from './controls';

type Options={autoApprove:boolean;autoApproveFull:boolean;autoApproveMinutes:number};
const setOptions=callable<[full?:boolean|null,minutes?:number|null],Options>('auto_approve_options');
export type AutoState={autoApprove?:boolean;autoApproveFull?:boolean|null;autoApproveDefault?:boolean;autoApproveMinutes?:number|null};
export const timeLimits=[0,30,60] as const;

export function AutoApprove({state,disabled,onToggle,apply}:{state:AutoState;disabled:boolean;onToggle:()=>void;apply:(work:()=>Promise<unknown>)=>void}){
 const full=!!state.autoApproveFull,minutes=state.autoApproveMinutes||0;
 const save=(nextFull:boolean|null,nextMinutes:number|null)=>apply(()=>setOptions(nextFull,nextMinutes));
 const toggleFull=()=>{
  if(full){save(false,null);return;}
  showModal(<ConfirmModal strTitle={t("Подтверждать всё?")} strDescription={t("Агент без вопросов сможет удалять файлы и форматировать накопители. Сохранения игр и другие данные можно потерять навсегда, вернуть их будет нельзя.")+" "+t("Это касается и наблюдаемых компьютеров.")} strOKButtonText={t("Включить")} strCancelButtonText={t("Отмена")} onOK={()=>save(true,null)}/>);
 };
 return <div className="dai-auto-settings">
  <div className="dai-check-row"><GameCheckbox label={t("Разрешать всё без подтверждения")} checked={!!state.autoApprove} disabled={disabled} onChange={onToggle}/></div>
  <div className="dai-check-row"><GameCheckbox label={t("Подтверждать всё, включая удаление и форматирование")} checked={full} disabled={disabled} onChange={toggleFull}/></div>
  {state.autoApproveDefault&&<p className="dai-repair-error" role="alert">{t("«Подтверждать всё» включено по умолчанию: агент без вопросов может удалять игры, файлы и сохранения и форматировать накопители. Вернуть удалённое нельзя.")}</p>}
  <span className="dai-label">{t("Срок действия")}</span>
  <Focusable className="dai-segmented" flow-children="horizontal">{timeLimits.map(value=><Action key={value} selected={minutes===value} disabled={disabled} onClick={()=>save(null,value)}>{value?t("{0} мин",value):t("Без срока")}</Action>)}</Focusable>
  <Hint text={t("Агент сам выполняет команды, меняет файлы и ставит программы, в том числе на выбранном удалённом устройстве. Пароли и вопросы с ответом остаются за вами. Уже начатый ответ Claude снятие галочки не прерывает.")}/>
 </div>;
}
