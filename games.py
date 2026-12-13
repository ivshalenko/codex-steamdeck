#!/usr/bin/env python3
"""Safe ready-made commands about games on a Steam Deck. Every command prints JSON.

    games.py list [--all]              installed Steam games and non-Steam shortcuts
    games.py proton APPID [--offline]  ProtonDB rating and a suggested Proton version
    games.py diagnose APPID            why a game does not start (reads logs only)
    games.py set-proton APPID TOOL     choose a Proton version ("" = Steam default)
    games.py undo-proton APPID         restore the previous choice
    games.py heroic                    GOG/Epic games from Heroic, ready to add to Steam
    games.py itch                      games installed by the itch app, ready to add to Steam
    games.py backup APPID              copy a game's saves (do this before installing over it)

Only set-proton and undo-proton change games; both copy the saves first.
Nothing here downloads games.
"""
import argparse,json,os,re,shlex,sqlite3,struct,sys,tempfile,time,urllib.error,urllib.request
from pathlib import Path

HERE=Path(__file__).resolve().parent
PROTONDB='https://www.protondb.com/api/v1/reports/summaries/{}.json'
HEROIC_ID='com.heroicgameslauncher.hgl'
STEAM_ROOTS=('.local/share/Steam','.steam/steam','.steam/root','.var/app/com.valvesoftware.Steam/.local/share/Steam')
TAIL=2_000_000


def _home(home):
    return Path(home) if home else Path.home()


def _appid(value):
    text=str(value).strip()
    if not re.fullmatch(r'[0-9]{1,10}',text) or not 0<int(text)<2**32:raise ValueError('Неверный appid: '+text[:40])
    return int(text)


def _read(path,limit=20_000_000):
    """Text of a file, or its last `limit` bytes; empty when it cannot be read."""
    try:
        with open(path,'rb') as stream:
            stream.seek(0,os.SEEK_END);size=stream.tell();stream.seek(max(0,size-limit))
            return stream.read(limit).decode('utf-8','replace')
    except OSError:return ''


def _json_file(path):
    try:return json.loads(_read(path))
    except ValueError:return None


# --- Valve KeyValues -------------------------------------------------------

def parse_vdf(text):
    """Text VDF as nested dicts with lower-case keys. Tolerates a broken tail."""
    tokens=re.finditer(r'"((?:\\.|[^"\\])*)"|([{}])|//[^\n]*|([^\s{}"]+)',text)
    root={};stack=[root];key=None
    for match in tokens:
        quoted,brace,bare=match.groups()
        if brace=='{':
            child={}
            if key is not None:stack[-1][key]=child
            stack.append(child);key=None
        elif brace=='}':
            if len(stack)>1:stack.pop()
            key=None
        elif quoted is not None or bare is not None:
            value=re.sub(r'\\(.)',lambda m:{'n':'\n','t':'\t'}.get(m[1],m[1]),quoted) if quoted is not None else bare
            if key is None:key=value.lower()
            else:stack[-1][key]=value;key=None
    return root


def parse_binary_vdf(data):
    """Binary VDF (shortcuts.vdf). Raises ValueError on damaged data."""
    position=0

    def text():
        nonlocal position
        end=data.index(b'\0',position)
        value=data[position:end].decode('utf-8','replace');position=end+1
        return value

    def mapping(depth):
        nonlocal position
        if depth>16:raise ValueError('VDF is nested too deeply')
        result={}
        while position<len(data):
            kind=data[position];position+=1
            if kind==8:return result
            key=text().lower()
            if kind==0:result[key]=mapping(depth+1)
            elif kind==1:result[key]=text()
            elif kind in (2,3,7):
                pattern={2:'<i',3:'<f',7:'<Q'}[kind]
                result[key]=struct.unpack_from(pattern,data,position)[0];position+=struct.calcsize(pattern)
            else:raise ValueError('Unknown VDF field type %d'%kind)
        return result

    try:return mapping(0)
    except (struct.error,IndexError) as error:raise ValueError('Damaged VDF: '+str(error))


# --- Library ----------------------------------------------------------------

def _unique(paths):
    seen=set();result=[]
    for path in paths:
        real=os.path.realpath(path)
        if real not in seen and os.path.isdir(real):seen.add(real);result.append(Path(real))
    return result


def steam_roots(home=None):
    return _unique(_home(home)/relative for relative in STEAM_ROOTS)


def library_folders(home=None):
    found=[]
    for root in steam_roots(home):
        found.append(root)
        for name in ('steamapps/libraryfolders.vdf','config/libraryfolders.vdf'):
            entries=parse_vdf(_read(root/name)).get('libraryfolders',{})
            if not isinstance(entries,dict):continue
            for key,value in entries.items():
                if not key.isdigit():continue
                path=value.get('path') if isinstance(value,dict) else value
                if path:found.append(Path(path))
    return _unique(found)


def _is_tool(name):
    return bool(re.match(r'(Proton\b|Steam Linux Runtime|Steamworks Common|SteamVR$)',name))


def steam_games(home=None,include_tools=False):
    games={}
    for library in library_folders(home):
        for manifest in sorted(library.glob('steamapps/appmanifest_*.acf')):
            state=parse_vdf(_read(manifest)).get('appstate')
            if not isinstance(state,dict):continue
            try:appid=_appid(state.get('appid',''));flags=int(state.get('stateflags') or 0)
            except ValueError:continue
            name=state.get('name') or 'appid %d'%appid
            if _is_tool(name) and not include_tools:continue
            folder=state.get('installdir','')
            games.setdefault(appid,{'appid':appid,'name':name,'source':'steam','installed':bool(flags&4),
                'library':str(library),'directory':str(library/'steamapps/common'/folder) if folder else ''})
    return list(games.values())


def shortcuts(home=None):
    result={}
    for root in steam_roots(home):
        for path in sorted(root.glob('userdata/*/config/shortcuts.vdf')):
            try:entries=parse_binary_vdf(path.read_bytes()).get('shortcuts',{})
            except (OSError,ValueError):continue
            for entry in entries.values():
                if not isinstance(entry,dict) or not isinstance(entry.get('appid'),int):continue
                appid=entry['appid']&0xffffffff
                result[appid]={'appid':appid,'name':entry.get('appname',''),'source':'non-steam','installed':True,
                    'exe':entry.get('exe',''),'directory':entry.get('startdir','').strip('"'),
                    'options':redact(entry.get('launchoptions','')),'user':path.parents[1].name}
    return list(result.values())


def list_games(home=None,include_tools=False):
    games=steam_games(home,include_tools)+shortcuts(home)
    return sorted(games,key=lambda game:(game['name'].lower(),game['appid']))


def _game(appid,home):
    return next((game for game in list_games(home,True) if game['appid']==appid),None)


# --- Proton and ProtonDB ------------------------------------------------------

def _official_id(folder):
    """Steam's internal name of an official Proton, derived from its folder name."""
    if 'Experimental' in folder:return 'proton_experimental'
    if 'Hotfix' in folder:return 'proton_hotfix'
    match=re.match(r'Proton (\d+)\.(\d+)',folder)
    if not match:return None
    major,minor=match.groups()
    return 'proton_'+major+('' if minor=='0' and int(major)>=5 else minor)


def installed_protons(home=None):
    found={}
    for library in library_folders(home):
        for script in library.glob('steamapps/common/Proton*/proton'):
            name=script.parent.name;tool=_official_id(name)
            if tool:found.setdefault(tool,{'tool':tool,'name':name,'custom':False,'path':str(script.parent)})
    for root in steam_roots(home):
        for manifest in root.glob('compatibilitytools.d/*/compatibilitytool.vdf'):
            tools=parse_vdf(_read(manifest)).get('compatibilitytools',{}).get('compat_tools',{})
            # parse_vdf lower-cases keys, so take the internal name as written.
            written=re.findall(r'"([^"\n]+)"\s*(?://[^\n]*)?\s*\{',_read(manifest))
            for key,value in tools.items():
                tool=next((w for w in written if w.lower()==key),key)
                label=value.get('display_name',tool) if isinstance(value,dict) else tool
                found.setdefault(tool,{'tool':tool,'name':label,'custom':True,'path':str(manifest.parent)})
    return sorted(found.values(),key=lambda item:_version(item['name']),reverse=True)


def _version(name):
    return [int(part) for part in re.findall(r'\d+',name)]


def protondb(appid,opener=urllib.request.urlopen):
    appid=_appid(appid)
    request=urllib.request.Request(PROTONDB.format(appid),headers={'User-Agent':'deck-ai'})
    try:
        with opener(request,timeout=15) as response:data=json.loads(response.read(100_000))
    except urllib.error.HTTPError as error:
        if error.code==404:return {'appid':appid,'found':False,'reason':'на ProtonDB нет отчётов об этой игре'}
        raise RuntimeError('ProtonDB ответил с ошибкой %d'%error.code)
    except (OSError,ValueError):
        raise RuntimeError('Не удалось получить ответ ProtonDB. Проверьте интернет.')
    if not isinstance(data,dict) or 'tier' not in data:raise RuntimeError('ProtonDB вернул неожиданный ответ.')
    keys=('tier','trendingTier','bestReportedTier','confidence','score','total')
    return {'appid':appid,'found':True,**{key:data.get(key) for key in keys}}


def suggest_proton(rating,protons):
    """A rule of thumb: the ProtonDB summary does not say which version people used."""
    official=[p for p in protons if not p['custom'] and p['tool'] not in ('proton_experimental','proton_hotfix')]
    experimental=[p for p in protons if p['tool']=='proton_experimental']
    custom=[p for p in protons if p['custom'] and 'ge-proton' in (p['tool']+p['name']).lower()]
    tier=(rating or {}).get('trendingTier') or (rating or {}).get('tier')
    if tier in ('silver','bronze','borked'):order=custom+experimental+official
    else:order=official+experimental+custom
    note='Это эвристика: сводка ProtonDB не сообщает, какая версия Proton помогла.'
    if tier=='borked':note+=' По отчётам игра не работает: смена Proton может не помочь.'
    if tier=='native':note+=' Есть версия для Linux, Proton может быть не нужен.'
    if not order:return {'tool':None,'alternatives':[],'note':'Установленный Proton не найден. Установите Proton Experimental из библиотеки Steam (Инструменты).'}
    return {'tool':order[0]['tool'],'name':order[0]['name'],'alternatives':[p['tool'] for p in order[1:4]],'note':note}


def proton_report(appid,home=None,offline=False,opener=urllib.request.urlopen):
    appid=_appid(appid);protons=installed_protons(home)
    rating=None
    if not offline:
        try:rating=protondb(appid,opener)
        except RuntimeError as error:rating={'appid':appid,'found':False,'reason':str(error)}
    return {'appid':appid,'current':current_tool(appid,home),'protondb':rating,'installed':protons,
            'suggestion':suggest_proton(rating,protons)}


# --- Choosing the Proton version -------------------------------------------

def _journal(home):
    base=_home(home)/'.local/state'
    # The same folder the app already uses; creating a new one would hide its data.
    folders=[base/name for name in ('deck-ai','deck-voice','codex-steamdeck')]
    return next((path for path in folders if path.is_dir()),folders[0])/'proton-changes.json'


def _history(home):
    path=_journal(home)
    if not path.exists():return {}
    data=_json_file(path)
    if not isinstance(data,dict):raise RuntimeError('Журнал изменений Proton повреждён: '+str(path))
    return data


def _save(home,data):
    path=_journal(home);path.parent.mkdir(parents=True,exist_ok=True)
    handle,temporary=tempfile.mkstemp(dir=str(path.parent),suffix='.tmp')
    with os.fdopen(handle,'w') as stream:json.dump(data,stream)
    os.replace(temporary,str(path))


def current_tool(appid,home=None):
    """The per-game override ('' when the game follows Steam's default)."""
    value='';written=0.0
    for root in steam_roots(home):
        path=root/'config/config.vdf';node=parse_vdf(_read(path))
        for key in ('installconfigstore','software','valve','steam','compattoolmapping',str(appid)):
            node=node.get(key,{}) if isinstance(node,dict) else {}
        if path.is_file():written=max(written,path.stat().st_mtime)
        if isinstance(node,dict) and node.get('name'):value=node['name'];break
    ours=_history(home).get(str(appid))
    # Steam saves config.vdf with a delay; our newer change wins until then.
    if ours and ours['time']>written:return ours['tool']
    return value


def _steam_tools():
    if str(HERE) not in sys.path:sys.path.insert(0,str(HERE))
    import steam_tools
    return steam_tools


def _adapter():
    return _steam_tools()._adapter()


def backup_saves(appid,home=None,state=None,reason='on request'):
    appid=_appid(appid)
    return {'appid':appid,**_steam_tools().backup_saves(appid,reason,home,state)}


SET_JS='''(async()=>{
 const p=PAYLOAD,apps=SteamClient.Apps;
 if(p.tool){
  const names=(await apps.GetAvailableCompatTools(p.appid)).map(t=>t.strToolName);
  if(!names.includes(p.tool))return {ok:false,available:names};
 }
 apps.SpecifyCompatTool(p.appid,p.tool);
 return {ok:true};
})()'''


def _apply(appid,tool,adapter):
    try:result=(adapter or _adapter()).evaluate(SET_JS.replace('PAYLOAD',json.dumps({'appid':appid,'tool':tool})))
    except Exception as error:
        raise RuntimeError('Steam не подтвердил изменение. Steam и Decky должны быть запущены. ('+str(error)[:200]+')')
    if not isinstance(result,dict) or not result.get('ok'):
        available=result.get('available') if isinstance(result,dict) else None
        raise RuntimeError('Steam не предлагает «%s» для этой игры. Доступно: %s'%(tool,', '.join(available or []) or 'неизвестно'))


def _check_tool(tool):
    if not re.fullmatch(r'[A-Za-z0-9_.+() -]{0,100}',tool):raise ValueError('Недопустимое имя инструмента совместимости.')


def set_proton(appid,tool,home=None,adapter=None,state=None):
    appid=_appid(appid);_check_tool(tool)
    game=_game(appid,home)
    if not game:raise ValueError('Игра с appid %d не найдена среди установленных. Смотрите `games.py list`.'%appid)
    if tool and game['source']=='non-steam':
        exe=game['exe'].strip().strip('"').lower()
        if Path(exe).name in ('flatpak','xdg-open','heroic') or exe.endswith(('.sh','.appimage')):
            raise ValueError('Это ярлык Linux-программы: Proton сломает запуск. Для игр Heroic версия выбирается в самом Heroic.')
    previous=current_tool(appid,home)
    if previous==tool:return {'appid':appid,'tool':tool,'previous':previous,'changed':False}
    data=_history(home)  # a damaged journal stops the change before anything happens
    backup=_steam_tools().backup_saves(appid,'before Proton change',home,state)
    _apply(appid,tool,adapter)
    past=data.get(str(appid),{}).get('past',[])
    data[str(appid)]={'tool':tool,'time':time.time(),'past':(past+[{'from':previous,'to':tool}])[-20:]};_save(home,data)
    return {'appid':appid,'tool':tool,'previous':previous,'changed':True,'save_backup':backup,
            'undo':'games.py undo-proton %d'%appid}


def undo_proton(appid,home=None,adapter=None,force=False,state=None):
    appid=_appid(appid);data=_history(home);entry=data.get(str(appid))
    if not entry or not entry['past']:raise ValueError('Для этой игры нет изменений, сделанных через games.py.')
    last=entry['past'][-1];now=current_tool(appid,home)
    if now!=last['to'] and not force:
        raise RuntimeError('Версию меняли вручную (сейчас «%s»). Добавьте --force, чтобы всё равно вернуть «%s».'%(now,last['from']))
    _check_tool(last['from'])
    backup=_steam_tools().backup_saves(appid,'before Proton change',home,state)
    _apply(appid,last['from'],adapter)
    # The entry stays, so the restored value counts until Steam rewrites config.vdf.
    entry['past'].pop();entry.update(tool=last['from'],time=time.time());_save(home,data)
    return {'appid':appid,'tool':last['from'],'undone':last['to'],'save_backup':backup}


# --- Game does not start -----------------------------------------------------

_DLL=r'(?i)(?:import_dll|loader_init|LdrInitializeThunk|which is needed by|Library )[^\n]*?'
PROBLEMS=(
    ('vcrun','Не хватает библиотек Microsoft Visual C++',
     (_DLL+r'\b(?:msvcp\d+\w*|vcruntime\d+\w*|msvcr\d+|concrt140|vcomp\d+|mfc\d+\w*)\.dll',),
     'Установите Protontricks из Discover и выполните: flatpak run com.github.Matoking.protontricks {appid} vcrun2022 (для старых игр — vcrun2013 или vcrun2010). Либо попробуйте другую версию Proton.'),
    ('dotnet','Не хватает .NET',
     (r'(?i)Wine Mono is not installed',r'(?i)You must install or update \.NET',r'(?i)err:mscoree:',r'(?i)requires (?:the )?\.NET (?:Framework|Runtime|Desktop)',r'System\.IO\.FileNotFoundException: Could not load file or assembly'),
     'Сначала попробуйте GE-Proton или Proton Experimental. Если не поможет: flatpak run com.github.Matoking.protontricks {appid} dotnet48 (долго; версию .NET уточните по требованиям игры).'),
    ('directx','Не хватает компонентов DirectX',
     (_DLL+r'\b(?:d3dx9_\d+|d3dx1[01]_\d+|d3dcompiler_\d+|xinput\d_\d|xaudio2_\d|x3daudio1_\d)\.dll',),
     'Выполните: flatpak run com.github.Matoking.protontricks {appid} d3dx9 (или d3dcompiler_47, xact — по названию файла из лога).'),
    ('anticheat','Античит не даёт запустить игру',
     (r'(?i)(?:EasyAntiCheat|Easy Anti-Cheat|BattlEye)[^\n]*(?:error|fail|not supported|unsupported|cannot|could not|missing|blocked)',r'(?i)cannot run under (?:wine|virtual machine|proton)',r'(?i)(?:failed to (?:initialize|load)|missing)[^\n]*(?:EasyAntiCheat|Easy Anti-Cheat|BattlEye)'),
     'Обходить античит нельзя. Проверьте игру на areweanticheatyet.com. Если разработчик поддерживает Proton, установите в библиотеке (Инструменты) «Proton EasyAntiCheat Runtime» или «Proton BattlEye Runtime» и проверьте целостность файлов.'),
    ('vulkan','Ошибка Vulkan или графического драйвера',
     (r'VK_ERROR_[A-Z_]+',r'(?i)vkCreate(?:Instance|Device)[^\n]*fail',r'(?i)failed to (?:create|initialize)[^\n]*vulkan',r'(?i)DXVK: No adapters found',r'(?i)Required Vulkan extension'),
     'Обновите SteamOS и перезагрузите Deck. Уберите свои параметры запуска. Попробуйте PROTON_USE_WINED3D=1 %command% или другую версию Proton.'),
    ('permissions','Нет прав на чтение или запись',
     (r'(?i)Permission denied',r'PermissionError',r'(?i)Read-only file system',r'(?i)Operation not permitted',r'(?i)Failed to symlink'),
     'Проверьте, что диск с игрой не смонтирован только для чтения и принадлежит пользователю deck. Библиотеки на NTFS/exFAT с Proton не работают: перенесите игру на ext4. Для своей программы для Linux: chmod +x на её файл. Не запускайте Steam через sudo.'),
    ('disk','Не хватает места на диске',
     (r'(?i)No space left on device',r'(?i)Disk write (?:error|failure)',r'(?i)not enough (?:free )?(?:disk )?space'),
     'Освободите место на диске с игрой и на внутреннем накопителе.'),
    ('prefix','Повреждён префикс Proton',
     (r'(?i)could not load kernel32\.dll',r'(?i)wine client error:0: version mismatch',r'(?i)Prefix has an invalid version',r'(?i)Failed to (?:create|upgrade) (?:the )?prefix'),
     'Закройте игру и переименуйте папку steamapps/compatdata/{appid} (не удаляйте: внутри могут быть сохранения). Steam создаст новую при запуске.'),
)


def redact(text):
    """Launch lines in logs can carry store tokens and passwords."""
    text=re.sub(r'(?i)((?:password|passwd|token|ticket|secret|auth_\w+|epicusername|epicuserid|apikey|api_key)["\']?\s*[=: ]\s*)[^\s"\'&]+',r'\1[скрыто]',text)
    return re.sub(r'\beyJ[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]+){1,2}','[скрыто]',text)


def _about(text,appid):
    """Lines of a shared Steam log that concern this game, with a little context."""
    lines=text.splitlines();mention=re.compile(r'(?i)(?:appid|app|game|compatdata/|steam_app_|gameid)\W{0,3}%d(?!\d)'%appid)
    other=re.compile(r'(?i)\bapp(?:id)?\W{0,3}(\d+)')
    keep=[]
    for number,line in enumerate(lines):
        if not mention.search(line):continue
        keep.append(number)
        for following in range(number+1,min(number+4,len(lines))):
            if any(int(found)!=appid for found in other.findall(lines[following])):break
            keep.append(following)
    return [lines[number] for number in sorted(set(keep))]


def find_logs(appid,home=None):
    """(kind, path, relevant lines) for every log that mentions the game."""
    appid=_appid(appid);found=[]
    proton=_home(home)/('steam-%d.log'%appid)
    if proton.is_file():found.append(('proton',proton,_read(proton,TAIL).splitlines()))
    for root in steam_roots(home):
        for name in ('compat_log.txt','console_log.txt','console-linux.txt','gameprocess_log.txt','content_log.txt'):
            path=root/'logs'/name
            lines=_about(_read(path,TAIL),appid)
            if lines:found.append(('steam',path,lines))
    return found


def detect_problems(lines,appid):
    result=[]
    for key,title,patterns,fix in PROBLEMS:
        expression=re.compile('|'.join('(?:%s)'%p.replace('(?i)','') for p in patterns),re.I)
        evidence=[]
        for line in lines:
            if expression.search(line):
                line=redact(line.strip())[:300]
                if line not in evidence:evidence.append(line)
        if evidence:result.append({'id':key,'title':title,'fix':fix.replace('{appid}',str(appid)),'evidence':evidence[-3:]})
    return result


def diagnose(appid,home=None):
    appid=_appid(appid);game=_game(appid,home);logs=find_logs(appid,home)
    problems=detect_problems([line for _,_,lines in logs for line in lines],appid);notes=[]
    directory=game and game.get('directory')
    if game is None:notes.append('Игра с таким appid не найдена среди установленных. Если она на SD-карте, проверьте, что карта вставлена.')
    elif directory and not os.path.isdir(directory):notes.append('Папка игры отсутствует: '+directory+'. Проверьте SD-карту или целостность файлов.')
    elif directory and game['source']=='steam' and not os.access(directory,os.W_OK):notes.append('В папку игры нельзя писать: '+directory)
    if game and game['source']=='steam' and not game['installed']:notes.append('Steam считает, что игра установлена не полностью или ждёт обновления.')
    if game and game['source']=='non-steam':
        target=game['exe'].strip().strip('"')
        if os.path.isabs(target) and not os.path.exists(target):notes.append('Файл из ярлыка не найден: '+target)
        if 'heroic://' in game.get('options',''):notes.append('Игра запускается через Heroic: подробный лог смотрите в самом Heroic.')
    if not any(kind=='proton' for kind,_,_ in logs):
        notes.append('Подробного лога Proton нет. Добавьте в параметры запуска игры PROTON_LOG=1 %%command%%, запустите её и повторите: появится ~/steam-%d.log.'%appid)
    if not problems:notes.append('Известных признаков ошибок не найдено. Это не значит, что их нет.')
    return {'appid':appid,'name':game['name'] if game else None,'current_proton':current_tool(appid,home),
            'logs':[{'kind':kind,'path':str(path),'modified':time.strftime('%Y-%m-%d %H:%M',time.localtime(path.stat().st_mtime))} for kind,path,_ in logs],
            'problems':problems,'notes':notes}


# --- Heroic (GOG and Epic) ----------------------------------------------------

def _titles(*sources):
    """app_name -> title from the first readable Heroic library cache."""
    titles={}
    for path,key in sources:
        data=_json_file(path)
        entries=data.get(key) if isinstance(data,dict) else None
        for entry in entries if isinstance(entries,list) else []:
            if isinstance(entry,dict) and entry.get('app_name') and entry.get('title'):
                titles.setdefault(str(entry['app_name']),str(entry['title']))
    return titles


def _heroic_installed(config):
    gog=_titles((config/'store_cache/gog_library.json','games'),(config/'gog_store/library.json','games'))
    epic=_titles((config/'store_cache/legendary_library.json','library'))
    data=_json_file(config/'legendaryConfig/legendary/installed.json')
    for key,entry in (data.items() if isinstance(data,dict) else []):
        if isinstance(entry,dict) and not entry.get('is_dlc'):
            yield 'legendary',str(entry.get('app_name') or key),entry.get('title') or epic.get(key),entry.get('install_path','')
    data=_json_file(config/'gog_store/installed.json')
    entries=data.get('installed') if isinstance(data,dict) else None
    for entry in entries if isinstance(entries,list) else []:
        if isinstance(entry,dict) and entry.get('appName') and not entry.get('is_dlc'):
            name=str(entry['appName'])
            yield 'gog',name,gog.get(name),entry.get('install_path','')


def heroic_games(home=None,system='/usr/bin'):
    home=_home(home);system=Path(system);result=[];seen=set()
    existing=[(s['name'].lower(),s['options']) for s in shortcuts(home)]
    for flatpak,config in ((True,home/'.var/app'/HEROIC_ID/'config/heroic'),(False,home/'.config/heroic')):
        for runner,name,title,directory in _heroic_installed(config):
            # The id goes into launch options, so accept only plain identifiers.
            if not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',name) or (runner,name) in seen:continue
            seen.add((runner,name))
            source='heroic'
            if not title:title=Path(str(directory)).name;source='folder'
            title=' '.join(str(title).split())
            if not title:continue
            uri='heroic://launch?appName=%s&runner=%s'%(name,runner)
            if flatpak:exe=str(system/'flatpak');options='run %s --no-gui --no-sandbox "%s"'%(HEROIC_ID,uri)
            elif (system/'heroic').is_file():exe=str(system/'heroic');options='--no-gui "%s"'%uri
            else:exe=str(system/'xdg-open');options='"%s"'%uri
            argv=['python3',str(HERE/'steam_tools.py'),'add',exe,'--name',title,'--options',options]
            result.append({'store':'Epic' if runner=='legendary' else 'GOG','app_name':name,'title':title,'title_source':source,
                'directory':directory,'present':bool(directory) and os.path.isdir(directory),
                'exe':exe,'options':options,'uri':uri,
                'in_steam':any('appName=%s&'%name in o or re.search(r'launch/(?:\w+/)?%s(?![\w.-])'%re.escape(name),o) is not None for _,o in existing),
                'name_taken':any(n==title.lower() for n,_ in existing),
                'add_command':' '.join(shlex.quote(part) for part in argv)})
    return sorted(result,key=lambda game:game['title'].lower())


# --- itch.io app ---------------------------------------------------------------
# The itch app installs through butler, which records installs in its SQLite
# database: caves (one per installed game, with the launch candidates found in
# `verdict`), games and install_locations. Only those three tables are read; the
# same database also holds the account's API key in another table.

ITCH_CONFIGS=('.config/itch','.var/app/io.itch.itch/config/itch')
ITCH_QUERY=('''select g.title,c.game_id,c.install_folder_name,c.custom_install_folder,l.path,c.verdict
 from caves c left join games g on g.id=c.game_id
 left join install_locations l on l.id=c.install_location_id''')


def _itch_rows(database):
    connection=sqlite3.connect(database.as_uri()+'?mode=ro',uri=True,timeout=3)
    try:return connection.execute(ITCH_QUERY).fetchall()
    finally:connection.close()


def _itch_programs(directory,verdict):
    """Files that can start the game: Linux ones if any, else Windows, shallowest only."""
    try:candidates=json.loads(verdict or '{}').get('candidates') or []
    except (ValueError,AttributeError):return []
    found=[]
    for entry in candidates if isinstance(candidates,list) else []:
        if not isinstance(entry,dict) or not isinstance(entry.get('path'),str):continue
        path=os.path.normpath(os.path.join(directory,entry['path']))
        if not path.startswith(os.path.join(directory,'')) or '"' in path or not os.path.isfile(path):continue
        found.append((entry.get('flavor'),entry.get('depth') or 0,path))
    for flavors in (('linux','script'),('windows','windows-script')):
        pool=[(depth,path) for flavor,depth,path in found if flavor in flavors]
        if pool:
            top=min(depth for depth,_ in pool)
            return sorted({path for depth,path in pool if depth==top})
    return []


def itch_games(home=None):
    home=_home(home);result=[];seen=set()
    existing=shortcuts(home)
    names={item['name'].lower() for item in existing}
    targets={item['exe'].strip().strip('"') for item in existing}
    for config in ITCH_CONFIGS:
        database=home/config/'db/butler.db'
        if not database.is_file():continue
        try:rows=_itch_rows(database.resolve())
        except sqlite3.Error as error:
            raise RuntimeError('Не удалось прочитать базу приложения itch: '+str(error)[:200])
        for title,game_id,folder,custom,location,verdict in rows:
            directory=custom or (os.path.join(location,folder) if location and folder else '')
            if not directory or not os.path.isabs(directory):continue
            directory=os.path.normpath(directory)
            if directory in seen:continue
            seen.add(directory)
            title=' '.join(str(title or os.path.basename(directory)).split())
            programs=_itch_programs(directory,verdict)
            game={'store':'itch.io','game_id':game_id,'title':title,'directory':directory,
                'present':os.path.isdir(directory),'candidates':programs,'exe':None,'add_command':None,
                'in_steam':any(path in targets for path in programs),'name_taken':title.lower() in names}
            if len(programs)==1:
                game['exe']=programs[0]
                argv=['python3',str(HERE/'steam_tools.py'),'add',programs[0],'--name',title]
                game['add_command']=' '.join(shlex.quote(part) for part in argv)
            elif programs:game['note']='Несколько файлов запуска: выберите нужный из candidates.'
            else:game['note']='Файл запуска не определён (например, HTML-, Java- или Love-игра): запускайте из приложения itch.'
            result.append(game)
    return sorted(result,key=lambda game:game['title'].lower())


# --- CLI ----------------------------------------------------------------------

def main(argv=None,home=None):
    parser=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('list').add_argument('--all',action='store_true',help='include Proton and runtimes')
    proton=sub.add_parser('proton');proton.add_argument('appid');proton.add_argument('--offline',action='store_true')
    sub.add_parser('diagnose').add_argument('appid')
    choose=sub.add_parser('set-proton');choose.add_argument('appid');choose.add_argument('tool')
    undo=sub.add_parser('undo-proton');undo.add_argument('appid');undo.add_argument('--force',action='store_true')
    sub.add_parser('heroic');sub.add_parser('itch')
    sub.add_parser('backup').add_argument('appid')
    args=parser.parse_args(argv)
    try:
        if args.command=='list':result=list_games(home,args.all)
        elif args.command=='proton':result=proton_report(args.appid,home,args.offline)
        elif args.command=='diagnose':result=diagnose(args.appid,home)
        elif args.command=='set-proton':result=set_proton(args.appid,args.tool,home)
        elif args.command=='undo-proton':result=undo_proton(args.appid,home,force=args.force)
        elif args.command=='itch':result=itch_games(home)
        elif args.command=='backup':result=backup_saves(args.appid,home)
        else:result=heroic_games(home)
    except Exception as error:
        print(json.dumps({'error':str(error)},ensure_ascii=False));return 1
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 1 if args.command=='backup' and not result['ok'] else 0


if __name__=='__main__':sys.exit(main())
