#!/usr/bin/env python3
"""Claude Code PreToolUse hook used while "approve everything" is ticked.

Claude then runs without permission prompts, so every tool call passes here:
dangerous ones are refused, the rest are journaled first. Unticking the box,
read-only mode or the time limit stop a run that has already started.
Exit 0 lets the call run; exit 2 refuses it and shows Claude the message.
"""
import json,sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
import safety

HARMLESS={'Read','Glob','Grep','LS','TodoWrite','NotebookRead'}


def refusal(event,state,home=None):
    """Why the call must not run on its own, or None."""
    state=Path(state);tool=str(event.get('tool_name') or '');data=event.get('tool_input') or {}
    if tool in HARMLESS:return None
    if (state/'read-only').exists():return 'Включён режим только чтения.'
    if not safety.auto_approve_status(state)['enabled']:return 'Режим «разрешать всё» выключен.'
    params={'cwd':event.get('cwd')};method='';changes=None
    if tool=='Bash':params['command']=str(data.get('command') or '')
    elif tool in ('Write','Edit','MultiEdit','NotebookEdit'):
        path=data.get('file_path') or data.get('notebook_path')
        method='item/fileChange/requestApproval';changes=[{'path':path,'kind':{'type':'update'}}]
    else:params['command']=None
    if 'command' in params and params['command'] is None:
        record={'command':tool+' '+json.dumps(data,ensure_ascii=False)[:2000],'cwd':event.get('cwd')}
    else:
        reason=None if safety.full_approve(state) else safety.manual_reason(params,method,changes=changes,home=home,
                                    protected=[state,Path(__file__).resolve().parent])
        if reason:return reason+' Попросите пользователя выполнить это самостоятельно.'
        record=params
    safety.journal_append(state,record,kind='claude '+tool,changes=changes)
    return None


def main(argv=None,stdin=None):
    try:
        state=(sys.argv[1:] if argv is None else argv)[0]
        reason=refusal(json.load(stdin or sys.stdin),state)
    except Exception as error:  # anything unexpected refuses: a crash would let the call run
        reason='Проверка безопасности не сработала: '+str(error)[:200]
    if reason:
        print(reason,file=sys.stderr);return 2
    return 0


if __name__=='__main__':sys.exit(main())
