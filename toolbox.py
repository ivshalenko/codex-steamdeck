"""The panel's tools: a fixed list of named actions, long ones run as jobs.

Nothing here takes a command line or an arbitrary path from the panel.
"""
import threading,uuid
from pathlib import Path

import device_memory
import games
import maintenance
import performance
import safety
import steam_tools
import usage_meter

_jobs={};_lock=threading.Lock()


def _logs(args,home):
    folder=performance.log_dir(args['appid'],args['profile'])
    return performance.find_logs(folder) if folder.is_dir() else []


def _compare(ctx,args):
    before=_logs({'appid':args['appid'],'profile':args.get('before','baseline')},ctx['home'])
    after=_logs({'appid':args['appid'],'profile':args['after']},ctx['home'])
    if not before or not after:raise ValueError('Нет замеров для сравнения. Поиграйте с каждым профилем две-три минуты.')
    return performance.compare(before[-1],after[-1])


def _apply_profile(ctx,args):
    backup=steam_tools.backup_saves(args['appid'],'before performance profile',ctx['home'],ctx['state'])
    try:result=performance.apply_profile(args['appid'],args['profile'],home=ctx['home'])
    except Exception as error:
        if backup['ok']:raise
        raise RuntimeError(str(error)[:300]+' '+backup['message'])
    return {**result,'save_backup':backup}


def _shared(ctx):return Path(ctx['home'])/'deck-ai-profiles.json'


# name: (function(ctx,args), changes something, may take long)
TOOLS={
    'self_check':(lambda c,a:maintenance.self_check(c['home']),False,True),
    'after_update':(lambda c,a:maintenance.after_update(c['home']),False,False),
    'restore_plugins':(lambda c,a:maintenance.restore_plugins(c['home']),True,True),
    'storage_report':(lambda c,a:maintenance.storage_report(c['home']),False,True),
    'delete_storage':(lambda c,a:maintenance.delete_storage(a['keys'],c['home']),True,True),
    'problem_report':(lambda c,a:maintenance.problem_report(c['home'],extra_lines=c.get('stderr',())),False,True),
    'games':(lambda c,a:games.list_games(c['home']),False,True),
    'proton':(lambda c,a:games.proton_report(a['appid'],c['home']),False,True),
    'diagnose':(lambda c,a:games.diagnose(a['appid'],c['home']),False,True),
    'set_proton':(lambda c,a:games.set_proton(a['appid'],str(a['tool']),c['home'],state=c['state']),True,True),
    'undo_proton':(lambda c,a:games.undo_proton(a['appid'],c['home'],state=c['state']),True,True),
    'heroic':(lambda c,a:games.heroic_games(c['home']),False,True),
    'itch':(lambda c,a:games.itch_games(c['home']),False,True),
    'open_storage':(lambda c,a:steam_tools.open_storage(),False,True),
    'open_layouts':(lambda c,a:steam_tools.open_community_layouts(a['appid']),False,True),
    'profiles':(lambda c,a:{'profiles':performance.PROFILES,'manual':performance.MANUAL_STEPS,**performance.status(home=c['home'])},False,False),
    'apply_profile':(_apply_profile,True,True),
    'undo_profile':(lambda c,a:performance.undo(a['appid'],c['home']),True,True),
    'compare_profile':(_compare,False,True),
    'battery':(lambda c,a:performance.battery(),False,False),
    'export_profiles':(lambda c,a:performance.export_profiles(_shared(c),c['home']),False,False),
    'import_profiles':(lambda c,a:performance.import_profiles(_shared(c),c['home']),True,False),
    'usage':(lambda c,a:{service:usage_meter.summary(row) for service,row in usage_meter.snapshot(c['state']).items()},False,False),
    'reset_usage':(lambda c,a:usage_meter.reset(state_dir=c['state']),True,False),
    'memory':(lambda c,a:device_memory.entries(state_dir=c['state']),False,False),
    'forget':(lambda c,a:device_memory.remove(a['id'],state_dir=c['state']),True,False),
    'journal':(lambda c,a:safety.journal_read(c['state']),False,False),
    'backup_saves':(lambda c,a:safety.snapshot_saves(c['state'],a['appid'],c['home']),True,True),
    'list_backups':(lambda c,a:safety.list_backups(c['state'],a.get('appid')),False,False),
    'restore_saves':(lambda c,a:safety.restore_saves(c['state'],a['appid'],a['backup'],c['home']),True,True),
}


def _run(ident,function,ctx,args):
    try:result={'state':'done','result':function(ctx,args)}
    except Exception as error:result={'state':'failed','error':str(error)[:550]}
    with _lock:_jobs[ident].update(result)


def call(name,args,ctx):
    if name not in TOOLS:raise ValueError('Unknown tool: '+str(name))
    function,changes,slow=TOOLS[name]
    if changes and ctx.get('read_only'):
        raise ValueError('Включён режим только чтения: действия запрещены. Отключите его в настройках.')
    args=dict(args or {})
    if not slow:return {'state':'done','result':function(ctx,args)}
    with _lock:
        for ident,job in _jobs.items():  # a second press joins the running job
            if job['state']=='running' and (job['name'],job['args'])==(name,args):return {'state':'running','job':ident}
        for ident in [i for i,j in _jobs.items() if j['state']!='running'][:-20]:del _jobs[ident]
        ident=uuid.uuid4().hex;_jobs[ident]={'name':name,'args':args,'state':'running'}
    threading.Thread(target=_run,args=(ident,function,ctx,args),daemon=True).start()
    return {'state':'running','job':ident}


def result(ident):
    with _lock:
        job=_jobs.get(str(ident))
        if not job:return {'state':'failed','error':'Задача не найдена. Запустите её ещё раз.'}
        return {key:value for key,value in job.items() if key not in ('name','args')}


def busy():
    with _lock:return any(job['state']=='running' and TOOLS[job['name']][1] for job in _jobs.values())
