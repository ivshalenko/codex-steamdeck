#!/usr/bin/env python3
"""Self-check, recovery after SteamOS updates, Steam storage and problem reports.

    maintenance.py check                 self-check
    maintenance.py after-update          what disappeared since the last check
    maintenance.py restore               put remembered Decky plugins back
    maintenance.py storage               shader caches and Proton prefixes
    maintenance.py delete KEY [KEY ...]  delete exactly these entries from `storage`
    maintenance.py report                problem report to review (never sent)

No passwords are read or stored here and nothing is uploaded.
"""
import argparse,getpass,ipaddress,json,os,platform,re,shutil,socket,struct,subprocess,sys,tempfile,time
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.append(str(HERE))
import steam_tools
try:
    from runtime_paths import resolve_app_dir,resolve_state_dir
except ImportError:
    # Source checkout has decky/runtime_paths.py; the plugin keeps it above runtime/.
    sys.path.append(str(HERE/'decky' if (HERE/'decky/runtime_paths.py').is_file() else HERE.parent))
    from runtime_paths import resolve_app_dir,resolve_state_dir

GB=1024**3
LSFG='Decky LSFG-VK'
NETWORK_HOSTS=(('api.openai.com',443),('api.anthropic.com',443),('github.com',443))
NON_STEAM=0x80000000  # Steam gives every non-Steam shortcut an id with the high bit set
KINDS=('shadercache','compatdata')


# --- self-check ------------------------------------------------------------

def _result(ident,status,message,action=''):
    return {'id':ident,'status':status,'message':message,'action':action}


def _run(args,env=None):
    return subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=5,env=env)


def _audio_env(home):
    runtime=f'/run/user/{os.getuid()}'
    env=dict(os.environ)
    env.update({'HOME':str(home),'XDG_RUNTIME_DIR':runtime,'PULSE_SERVER':f'unix:{runtime}/pulse/native',
                'PULSE_COOKIE':str(Path(home)/'.config/pulse/cookie'),'LC_ALL':'C'})
    return env


def check_microphone(home,run=_run):
    fix='Откройте настройки звука Steam и выберите микрофон.'
    pactl='/usr/bin/pactl' if Path('/usr/bin/pactl').exists() else shutil.which('pactl')
    if not pactl:return _result('microphone','fail','Не найдена утилита pactl.','Обновите SteamOS или переустановите пакет libpulse.')
    try:
        env=_audio_env(home);found=run([pactl,'get-default-source'],env=env);source=found.stdout.strip()
        if found.returncode or not source:return _result('microphone','fail','Микрофон не найден.',fix)
        if source.endswith('.monitor'):return _result('microphone','fail','Вместо микрофона выбран звук игры.',fix)
        if 'yes' in run([pactl,'get-source-mute',source],env=env).stdout.lower():
            return _result('microphone','warn','Микрофон выключен (без звука).','Включите микрофон в настройках звука Steam.')
    except (OSError,subprocess.TimeoutExpired):
        return _result('microphone','fail','Звуковая служба не отвечает.','Перезагрузите Steam Deck и повторите проверку.')
    return _result('microphone','ok','Микрофон выбран.')


def check_network(connect=socket.create_connection):
    reached=0
    for address in NETWORK_HOSTS:
        try:connect(address,timeout=4).close();reached+=1
        except OSError:pass
    if not reached:return _result('network','fail','Нет доступа к интернету.','Проверьте Wi-Fi в настройках Steam.')
    if reached<len(NETWORK_HOSTS):
        return _result('network','warn','Часть сервисов (OpenAI, Anthropic, GitHub) недоступна.','Проверьте VPN, прокси или повторите позже.')
    return _result('network','ok','Интернет работает.')


def _processes(proc='/proc'):
    """(command name, command line) of every process we may read."""
    for folder in Path(proc).glob('[0-9]*'):
        try:yield (folder/'comm').read_text().strip(),(folder/'cmdline').read_bytes().replace(b'\0',b' ').decode('utf-8','replace')
        except OSError:pass


def check_steam(proc='/proc'):
    if any(name=='steam' for name,_ in _processes(proc)):return _result('steam','ok','Steam запущен.')
    return _result('steam','warn','Steam не запущен.','Запустите Steam: без него не работают плагины и добавление игр.')


def _decky_installed(home):
    return (Path(home)/'homebrew/services/PluginLoader').is_file()


DECKY_HELP='Установите Decky Loader официальным установщиком с decky.xyz в режиме рабочего стола. Пароль администратора вводите только сами.'


def check_decky(home,proc='/proc'):
    if not _decky_installed(home):return _result('decky','fail','Decky Loader не установлен.',DECKY_HELP)
    if not any('PluginLoader' in name or 'PluginLoader' in line for name,line in _processes(proc)):
        return _result('decky','warn','Decky Loader установлен, но не запущен.','Перезагрузите Steam Deck.')
    return _result('decky','ok','Decky Loader работает.')


def layer_installed(home):
    folder=Path(home)/'.local/share/vulkan/implicit_layer.d'
    return any(re.search(r'(?i)lsfg|ls_frame',path.name) for path in folder.glob('*.json'))


def check_plugins(home):
    present=steam_tools.installed_plugins(home);results=[]
    for ident,name in (('steamgriddb','SteamGridDB'),('lsfg_plugin',LSFG)):
        if name in present:results.append(_result(ident,'ok',f'Плагин {name} установлен.'))
        else:results.append(_result(ident,'warn',f'Плагин {name} не установлен.','Нажмите «Восстановить плагины» или установите его из магазина Decky.'))
    if layer_installed(home):results.append(_result('lsfg_layer','ok','Слой lsfg-vk установлен.'))
    else:results.append(_result('lsfg_layer','warn','Слой lsfg-vk не установлен.','Откройте Decky LSFG-VK и нажмите Install LSFG-VK.'))
    return results


def _find_cli(home,name):
    for candidate in (shutil.which(name),Path(home)/'.local/bin'/name,Path(home)/'.npm-global/bin'/name,
                      Path('/usr/local/bin')/name,Path('/opt/homebrew/bin')/name):
        if candidate and Path(candidate).is_file() and os.access(candidate,os.X_OK):return str(candidate)
    return None


def signed_in(binary,arguments,home,run=subprocess.run):
    """True, False or None (unknown), from the exit code alone; output is discarded unread."""
    try:
        from backend import clean_subprocess_environment
        env=clean_subprocess_environment()
    except Exception:env=dict(os.environ)
    env['HOME']=str(home)
    try:code=run([binary,*arguments],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL,timeout=20,env=env).returncode
    except (OSError,subprocess.TimeoutExpired):return None
    return {0:True,1:False}.get(code)


def check_agents(home):
    found={name:_find_cli(home,name) for name in ('codex','claude')}
    missing='fail' if not any(found.values()) else 'warn'
    results=[]
    for name,title,status,action,login in (
            ('codex','Codex',('login','status'),'Установите Codex из настроек Deck AI.','Войдите в аккаунт Codex из Deck AI.'),
            ('claude','Claude Code',('auth','status'),'Установите Claude Code по официальной инструкции Anthropic.','Откройте «Настроить Claude Code» и выполните вход.')):
        if not found[name]:results.append(_result(name,missing,f'{title} не найден.',action));continue
        state=signed_in(found[name],status,home)
        if state:results.append(_result(name,'ok',f'{title} установлен, вход выполнен.'))
        elif state is False:results.append(_result(name,'warn',f'{title} установлен, но вход не выполнен.',login))
        else:results.append(_result(name,'warn',f'{title} установлен, но проверить вход не удалось.','Повторите проверку позже.'))
    return results


def check_disk(home,usage=shutil.disk_usage):
    free=usage(str(home)).free;text=f'Свободно {free/GB:.1f} ГБ.'
    action='Откройте «Хранилище» и удалите лишние кэши шейдеров или игры.'
    if free<GB:return _result('disk','fail','Почти нет места. '+text,action)
    if free<5*GB:return _result('disk','warn','Мало места. '+text,action)
    return _result('disk','ok',text)


def self_check(home=None):
    """List of {id,status:'ok'|'warn'|'fail',message,action}; one broken check never hides the others."""
    home=Path(home or Path.home());results=[]
    checks=(('microphone',lambda:check_microphone(home)),('network',check_network),('steam',check_steam),
            ('decky',lambda:check_decky(home)),('plugins',lambda:check_plugins(home)),
            ('agents',lambda:check_agents(home)),('disk',lambda:check_disk(home)))
    for ident,check in checks:
        try:found=check()
        except Exception as error:found=_result(ident,'warn','Проверка не выполнилась: '+str(error)[:160],'Повторите проверку.')
        results.extend(found if isinstance(found,list) else [found])
    return results


# --- after a SteamOS update ------------------------------------------------

def _state_file(home,state=None):
    return Path(state or resolve_state_dir(Path(home)))/'maintenance.json'


def _read_state(path):
    try:
        data=json.loads(path.read_text())
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):return {}


def _write_state(path,data):
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,name=tempfile.mkstemp(prefix='.maintenance-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as stream:json.dump(data,stream)
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def _os_release(path='/etc/os-release'):
    try:lines=Path(path).read_text().splitlines()
    except OSError:return {}
    return {key:value.strip('"') for key,_,value in (line.partition('=') for line in lines) if value}


def after_update(home=None,state=None,os_release='/etc/os-release'):
    """Compare with what was installed before and remember what is installed now.

    Call at startup. Returns {os_updated,needs_decky,missing,can_restore,message,action}.
    """
    home=Path(home or Path.home());path=_state_file(home,state);saved=_read_state(path)
    release=_os_release(os_release);build=release.get('BUILD_ID') or release.get('VERSION_ID') or ''
    present=set()
    if _decky_installed(home):present.add('decky')
    present|=set(steam_tools.PLUGINS)&steam_tools.installed_plugins(home)
    if layer_installed(home):present.add('lsfg-vk')
    remembered=set(saved.get('installed') or [])
    missing=sorted(remembered-present)
    updated=bool(saved.get('build') and build and saved['build']!=build)
    # Keep the old build number until everything is back, so the notice survives restarts.
    _write_state(path,{'installed':sorted(remembered|present),'build':saved.get('build') if missing and saved.get('build') else build})
    needs_decky='decky' in missing or (bool(missing) and not _decky_installed(home))
    if not missing:message='Все ранее установленные компоненты на месте.';action=''
    else:
        message=('После обновления SteamOS пропали: ' if updated else 'Пропали: ')+', '.join('Decky Loader' if x=='decky' else x for x in missing)+'.'
        action=DECKY_HELP+' Затем нажмите «Восстановить плагины».' if needs_decky else 'Нажмите «Восстановить плагины».'
    return {'os_updated':updated,'needs_decky':needs_decky,'missing':missing,
            'can_restore':bool(missing) and not needs_decky,'message':message,'action':action}


def restore_plugins(home=None,state=None,adapter=None,versions=None,sleep=time.sleep):
    """Reinstall only the remembered plugins, through steam_tools.ensure_plugins (may take minutes)."""
    home=Path(home or Path.home())
    if not _decky_installed(home):return {'ok':False,'needs_decky':True,'message':DECKY_HELP,'report':{}}
    remembered=set(_read_state(_state_file(home,state)).get('installed') or [])
    present=steam_tools.installed_plugins(home)
    wanted={name for name in steam_tools.PLUGINS if name in remembered and name not in present}
    layer=LSFG in present and 'lsfg-vk' in remembered and not layer_installed(home)
    if not wanted and not layer:return {'ok':True,'needs_decky':False,'message':'Восстанавливать нечего.','report':{}}
    if wanted and versions is None:versions=steam_tools.store_versions()
    # ensure_plugins handles both plugins; offering only the wanted versions keeps it from adding others.
    offered={name:value for name,value in (versions or {}).items() if name in wanted}
    report=steam_tools.ensure_plugins(home,adapter=adapter,versions=offered,sleep=sleep)
    report={name:value for name,value in report.items() if name in wanted or name in present or name=='lsfg-vk'}
    failed=any(str(value).startswith('failed') for value in report.values())
    return {'ok':not failed,'needs_decky':False,'report':report,
            'message':'Не всё удалось восстановить. Проверьте сеть и повторите.' if failed else 'Плагины восстановлены.'}


# --- storage ---------------------------------------------------------------

def parse_vdf(text):
    """Valve's text KeyValues into nested dicts (keys lower-cased)."""
    root={};stack=[root];key=None
    for match in re.finditer(r'"((?:\\.|[^"\\])*)"|([{}])|//[^\n]*',text):
        quoted,brace=match.group(1),match.group(2)
        if brace=='{':
            child={};stack[-1][key or '']=child;stack.append(child);key=None
        elif brace=='}':
            if len(stack)>1:stack.pop()
            key=None
        elif quoted is not None:
            value=re.sub(r'\\(.)',r'\1',quoted)
            if key is None:key=value.lower()
            else:stack[-1][key]=value;key=None
    return root


def parse_binary_vdf(data):
    """Steam's binary KeyValues (shortcuts.vdf). Raises ValueError when damaged."""
    at=0
    def text():
        nonlocal at
        end=data.index(b'\0',at);value=data[at:end].decode('utf-8','replace');at=end+1
        return value
    def mapping(depth):
        nonlocal at
        result={}
        while True:
            kind=data[at];at+=1
            if kind==8:return result
            key=text().lower()
            if kind==0 and depth<8:result[key]=mapping(depth+1)
            elif kind==1:result[key]=text()
            elif kind in (2,3):result[key]=struct.unpack_from('<I',data,at)[0];at+=4
            elif kind==7:result[key]=struct.unpack_from('<Q',data,at)[0];at+=8
            else:raise ValueError('Unknown VDF type.')
    try:return mapping(0)
    except (IndexError,struct.error) as error:raise ValueError('Damaged VDF.') from error


def _steam_roots(home):
    found=[]
    for relative in ('.local/share/Steam','.steam/steam','.steam/root'):
        path=Path(home)/relative
        if (path/'steamapps').is_dir() and path.resolve() not in found:found.append(path.resolve())
    return found


def steam_libraries(home):
    """(available library roots, unavailable paths, app ids Steam lists for any library)."""
    roots=_steam_roots(home);libraries=list(roots);missing=[];listed=set()
    for root in roots:
        for file in (root/'steamapps/libraryfolders.vdf',root/'config/libraryfolders.vdf'):
            if not file.exists():continue
            try:folders=parse_vdf(file.read_text(errors='replace')).get('libraryfolders')
            except OSError:folders=None
            if not isinstance(folders,dict):missing.append(str(file));continue
            for key,entry in folders.items():
                if not key.isdigit():continue
                if isinstance(entry,dict):
                    listed.update(entry.get('apps') or {});entry=entry.get('path')
                if not entry:continue
                path=Path(entry)
                if not (path/'steamapps').is_dir():
                    if str(path) not in missing:missing.append(str(path))
                elif path.resolve() not in libraries:libraries.append(path.resolve())
    return libraries,missing,listed


def _manifests(libraries,missing):
    """appid -> game name. A library that cannot be listed is reported as missing."""
    games={}
    for library in libraries:
        try:names=os.listdir(library/'steamapps')
        except OSError:missing.append(str(library));continue
        for name in names:
            match=re.fullmatch(r'appmanifest_(\d+)\.acf',name)
            if not match:continue
            try:title=parse_vdf((library/'steamapps'/name).read_text(errors='replace')).get('appstate',{}).get('name')
            except (OSError,AttributeError):title=None
            games[match[1]]=title or games.get(match[1])
    return games


def _shortcuts(home):
    """(appid -> name of non-Steam games, prefix ids their launch options use, readable)."""
    names={};used=set();readable=True
    for root in _steam_roots(home):
        for file in root.glob('userdata/*/config/shortcuts.vdf'):
            try:
                data=file.read_bytes()
                entries=parse_binary_vdf(data).get('shortcuts',{}) if data else {}
                for entry in entries.values():
                    if 'appid' in entry:names[str(entry['appid']&0xffffffff)]=entry.get('appname')
                    for value in entry.values():
                        if isinstance(value,str):used.update(re.findall(r'compatdata/+(\d+)',value))
            except (OSError,ValueError,AttributeError,TypeError):readable=False
    return names,used,readable


def _running_games(proc='/proc'):
    return {match for _,line in _processes(proc) for match in re.findall(r'SteamLaunch AppId=(\d+)',line)}


def _measure(path):
    """(bytes on disk, safe). Symlinks are never followed; a mount point inside makes it unsafe."""
    total=0;safe=True;pending=[str(path)]
    try:device=os.lstat(path).st_dev
    except OSError:return 0,False
    while pending:
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    info=entry.stat(follow_symlinks=False)
                    if info.st_dev!=device:safe=False;continue
                    total+=getattr(info,'st_blocks',0)*512 or info.st_size
                    if entry.is_dir(follow_symlinks=False):pending.append(entry.path)
        except OSError:safe=False
    return total,safe


def _inside(path,library):
    real=os.path.realpath(path);base=os.path.realpath(library)
    return real.startswith(base.rstrip(os.sep)+os.sep)


def storage_report(home=None,proc='/proc'):
    """{items,libraries,missing_libraries,total}; each item has a `key` to pass to delete_storage."""
    home=Path(home or Path.home())
    libraries,missing,listed=steam_libraries(home)
    games=_manifests(libraries,missing)
    shortcuts,used,readable=_shortcuts(home)
    running=_running_games(proc)
    items=[];seen=set()
    for library in libraries:
        for kind in KINDS:
            folder=library/'steamapps'/kind
            if not _inside(folder,library):continue
            try:entries=sorted(os.scandir(folder),key=lambda entry:entry.name)
            except OSError:continue
            for entry in entries:
                if not re.fullmatch(r'\d+',entry.name) or not entry.is_dir(follow_symlinks=False):continue
                real=os.path.realpath(entry.path)
                if real in seen:continue
                seen.add(real);appid=entry.name;size,safe=_measure(entry.path)
                non_steam=int(appid)>=NON_STEAM or appid in shortcuts
                installed=appid in games
                known=installed or appid in listed or appid in shortcuts or appid=='0'
                orphan=not known and not missing and not (kind=='compatdata' and non_steam) and readable
                reason='';warning=''
                if not safe:reason='Внутри есть смонтированный диск или недоступные файлы.'
                elif appid in running:reason='Эта игра сейчас запущена.'
                elif kind=='compatdata':
                    if non_steam:reason='Префикс игры не из Steam: в нём могут быть сохранения.'
                    elif appid in used:reason='Этот префикс использует игра не из Steam.'
                    elif appid=='0':reason='Служебный префикс Steam.'
                    elif not readable:reason='Не удалось прочитать список игр не из Steam.'
                    elif missing and not installed:reason='Часть библиотек Steam недоступна (вставьте SD-карту).'
                    else:warning='Удаление сотрёт настройки и сохранения, которых нет в Steam Cloud.'
                items.append({'key':entry.path,'kind':kind,'appid':appid,'name':games.get(appid) or shortcuts.get(appid),
                              'library':str(library),'size':size,'installed':installed,'orphan':orphan,
                              'non_steam':non_steam,'protected':bool(reason),'reason':reason,'warning':warning})
    items.sort(key=lambda item:-item['size'])
    return {'items':items,'libraries':[str(x) for x in libraries],'missing_libraries':missing,
            'total':sum(item['size'] for item in items)}


def delete_storage(keys,home=None,proc='/proc'):
    """Delete exactly the listed `key`s after scanning again. Returns {deleted,refused,freed}."""
    if isinstance(keys,(str,bytes)) or not all(isinstance(key,str) for key in keys):
        raise TypeError('Pass a list of keys from storage_report.')
    keys=list(dict.fromkeys(keys));deleted=[];refused=[];freed=0
    if not keys:return {'deleted':deleted,'refused':refused,'freed':freed}
    current={item['key']:item for item in storage_report(home,proc)['items']}
    for key in keys:
        item=current.get(key)
        if not item:refused.append({'key':key,'reason':'Такого кэша или префикса нет в отчёте.'});continue
        if item['protected']:refused.append({'key':key,'reason':item['reason']});continue
        if os.path.islink(key) or not _inside(key,item['library']):
            refused.append({'key':key,'reason':'Путь ведёт за пределы библиотеки.'});continue
        try:shutil.rmtree(key)  # rmtree removes links inside without following them
        except OSError as error:refused.append({'key':key,'reason':'Не удалось удалить: '+str(error.strerror or error)});continue
        deleted.append(key);freed+=item['size']
    return {'deleted':deleted,'refused':refused,'freed':freed}


# --- problem report --------------------------------------------------------

def _private_words(home):
    """User, computer and SSH host names that must not leave the device."""
    words={Path(home).name,os.environ.get('USER',''),os.environ.get('LOGNAME',''),socket.gethostname()}
    try:words.add(getpass.getuser())
    except Exception:pass
    words.add(socket.gethostname().split('.')[0])
    try:
        for line in (Path(home)/'.ssh/config').read_text(errors='replace').splitlines():
            match=re.match(r'(?i)\s*(host|hostname|user)[\s=]+(.+)',line)
            if match:words.update(match[2].split())
    except OSError:pass
    # "deck", "steamos" and friends are factory defaults; hiding them would mangle product names.
    return sorted((w for w in words if len(w)>2 and w.lower() not in
                   ('deck','steamdeck','steamos','root','user','localhost','github.com') and '*' not in w),key=len,reverse=True)


def _ip(match):
    value=match[0]
    try:ipaddress.ip_address(value.split('%')[0])
    except ValueError:return value
    return '<ip>' if len(value)>2 else value


def redact(text,home=None):
    home=Path(home or Path.home());text=str(text)
    text=re.sub(r'-----BEGIN [^-]*PRIVATE KEY-----.*?(-----END [^-]*-----|\Z)','<key>',text,flags=re.S)
    for path in {str(home),os.path.realpath(home)}:
        if len(path)>1:text=text.replace(path,'~')
    text=re.sub(r'(?:/var)?/(?:home|Users)/[^/\s\'":]+','~',text)
    text=re.sub(r'(/run/media|/media|/mnt)/[^\s\'":]+',r'\1/<диск>',text)
    # Anything in the home folder outside app and Steam directories may name personal files.
    text=re.sub(r'~/(?!\.local/|\.steam/|\.config/|homebrew/)[^\'"\n]+','~/…',text)
    text=re.sub(r'(?i)\b([a-z][a-z0-9+.-]*://)[^/\s\'"@]+@',r'\1<secret>@',text)
    text=re.sub(r'(?i)([?&](?:[\w-]*(?:token|key|secret|code|sig|auth|password))=)[^&\s\'"]+',r'\1<secret>',text)
    text=re.sub(r'(?i)\b(authorization|cookie|set-cookie)(["\']?\s*[:=]\s*).+',r'\1\2<secret>',text)
    text=re.sub(r'(?i)\bbearer\s+[\w.~+/=-]+','Bearer <secret>',text)
    text=re.sub(r'(?i)((?:password|passwd|secret|token|api[_-]?key|пароль)["\']?(?:\s*[:=]\s*|\s+is\s+))("[^"]*"|\'[^\']*\'|[^\s,;]+)',r'\1<secret>',text)
    text=re.sub(r'\b(?:sk|rk|pk|ghp|gho|ghs|github_pat|xox[abp]|AIza)[-_]?[\w-]{12,}','<secret>',text)
    text=re.sub(r'\beyJ[\w-]+\.[\w-]+\.[\w-]+','<secret>',text)
    text=re.sub(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)*','<email>',text)
    text=re.sub(r'(?i)\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b','<mac>',text)
    text=re.sub(r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])',_ip,text)
    text=re.sub(r'(?i)(?<![\w:])[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7}(?:%\w+)?(?![\w:])',_ip,text)
    # Long mixed strings are almost always keys or identifiers.
    text=re.sub(r'(?<![\w+/=-])(?=[\w+=-]*\d)(?=[\w+=-]*[A-Za-z])[\w+=-]{32,}(?![\w+/=-])','<secret>',text)
    text=re.sub(r'(?i)\b(hostname|host)( |=)(?!<)[\w.-]+',r'\1\2<host>',text)
    for word in _private_words(home):
        text=re.sub(r'(?i)(?<![^\W_])'+re.escape(word)+r'(?![^\W_])','<имя>',text)
    return text


def _tail(path,limit=65536):
    try:
        if path.is_symlink() or not path.is_file():return []
        with path.open('rb') as stream:
            stream.seek(max(0,path.stat().st_size-limit))
            return stream.read(limit).decode('utf-8','replace').splitlines()
    except OSError:return []


def error_lines(home,state=None,extra=(),limit=40):
    home=Path(home);state=Path(state or resolve_state_dir(home))
    def recent(paths):
        dated=[]
        for path in paths:
            try:dated.append((path.stat().st_mtime,str(path),path))
            except OSError:pass
        return [path for _,_,path in sorted(dated)[-3:]]
    lines=[]
    for path in recent((home/'homebrew/logs/Deck AI').glob('*.log'))+recent(state.glob('updates/jobs/*/worker.log')):
        lines+=_tail(path)
    for name in ('updates/job.json','updates/release.json'):
        saved=_read_state(state/name).get('error')
        if saved:lines.append(f'{name}: error: {saved}')
    lines+=[line for value in extra for line in str(value).splitlines()]
    wanted=re.compile(r'(?i)error|exception|traceback|failed|fatal|critical|warning|ошибк|не удалось')
    return [line.strip()[:600] for line in lines if wanted.search(line)][-limit:]


def _versions(home,os_release='/etc/os-release'):
    release=_os_release(os_release)
    def read(path,key=None):
        try:
            text=path.read_text()
            return str(json.loads(text).get(key) if key else text.strip())[:40]
        except (OSError,ValueError,AttributeError):return 'нет'
    app=resolve_app_dir(home)
    return {'SteamOS':' '.join(filter(None,(release.get('PRETTY_NAME'),release.get('VERSION_ID'),release.get('BUILD_ID')))) or platform.system(),
            'Ядро':platform.release(),'Python':platform.python_version(),
            'Deck AI':read(app/'VERSION'),
            'Плагин Deck AI':read(Path(home)/'homebrew/plugins/Deck AI/package.json','version'),
            'Decky Loader':read(Path(home)/'homebrew/services/.loader.version')}


def problem_report(home=None,state=None,extra_lines=(),checks=None):
    """Plain text for the user to read and copy. Nothing is sent anywhere."""
    home=Path(home or Path.home())
    text=['Отчёт о проблеме Deck AI',time.strftime('%Y-%m-%d'),'','Версии:']
    text+=[f'  {name}: {value}' for name,value in _versions(home).items()]
    text+=['','Самопроверка:']
    for item in self_check(home) if checks is None else checks:
        text.append(f"  [{item['status']}] {item['id']}: {item['message']}")
    text+=['','Последние строки с ошибками:']
    text+=['  '+line for line in error_lines(home,state,extra_lines)] or ['  нет']
    # Redact line by line so no pattern can swallow the rest of the report.
    block=redact('\n'.join(text),home)
    return block+'\n\nПроверьте текст перед отправкой: автоматическая очистка может что-то пропустить.\n'


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    sub=parser.add_subparsers(dest='command',required=True)
    for name in ('check','after-update','restore','storage','report'):sub.add_parser(name)
    sub.add_parser('delete').add_argument('keys',nargs='+')
    args=parser.parse_args(argv)
    try:
        if args.command=='report':print(problem_report());return 0
        result={'check':self_check,'after-update':after_update,'restore':restore_plugins,'storage':storage_report,
                'delete':lambda:delete_storage(args.keys)}[args.command]()
    except Exception as error:
        print('Error: '+str(error),file=sys.stderr);return 1
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if args.command=='delete':return 1 if result['refused'] else 0
    if args.command=='restore':return 0 if result['ok'] else 1
    return 0


if __name__=='__main__':sys.exit(main())
