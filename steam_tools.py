#!/usr/bin/env python3
"""Finish a game or program installation on Steam Deck.

    steam_tools.py ensure-plugins            SteamGridDB and Decky LSFG-VK
    steam_tools.py add PATH [--name TITLE]   add to Steam as a non-Steam game
    steam_tools.py clean-name PATH           show the title `add` would use
    steam_tools.py open-storage              Steam's storage screen (move games to/from SD card)
    steam_tools.py open-layouts APPID        Steam's community controller layouts for a game

Plugins are installed by Decky Loader itself from the official Decky store, so
it downloads them, checks the published SHA-256 and fetches their extra files.
No passwords are read or stored here.
"""
import argparse,json,re,sys,time,urllib.request
from pathlib import Path

HERE=Path(__file__).resolve().parent
PLUGINS=('SteamGridDB','Decky LSFG-VK')
STORE='https://plugins.deckbrew.xyz/plugins'
ARTIFACT='https://cdn.tzatzikiweeb.moe/file/steam-deck-homebrew/versions/{}.zip'
EXTENSIONS=('.exe','.sh','.appimage','.x86_64','.x86','.bat','.lnk','.desktop','.msi','.run','.bin')
GENERIC={'game','start','launch','launcher','run','play','setup','app','main','client','bin','x64','x86','win64','win32','binaries','shipping'}
CONTAINERS={'deck','home','games','downloads','applications','desktop','documents','common','steamapps','media','mnt','run','opt'}
NOISE=re.compile(r'(?i)(?<![^\W_])(x86[_-]64|win64|win32|win|x64|x86|amd64|linux|shipping|portable|setup|installer|gog|repack|v\d+(\.\d+)*|\d+\.\d+(\.\d+)+)(?![^\W_])')


def _words(value):
    spaced=' ' in value  # a name already written with spaces keeps "SimCity" whole
    value=re.sub(r'[\[\(\{][^\]\)\}]*[\]\)\}]',' ',value)
    value=re.sub(r'[-_]v?\d+(\.\d+)+$','',value)
    value=NOISE.sub(' ',value)
    value=re.sub(r'[_+]+|(?<!\d)\.|\.(?!\d)|\s-|-\s',' ',value)
    if not spaced:value=value.replace('-',' ')  # "Half-Life 2" keeps its hyphen
    if not spaced:value=re.sub(r'(?<=[a-zа-я])(?=[A-ZА-Я])',' ',value)
    value=' '.join(value.split())
    if value.islower():value=value.title()
    return re.sub(r'(?<=[^\W\d_]{3})(?=\d+(?![^\W_]))',' ',value)


def _compact(value):
    return re.sub(r'[\W_]','',value).lower()


def _fuller(short,folder):
    """True when the folder name spells out what the file name abbreviates."""
    a,b=_compact(short),_compact(folder)
    initials=''.join(word if word.isdigit() else word[0] for word in re.split(r'[\W_]+',folder) if word).lower()
    return bool(a) and (a==b or (len(a)>=4 and a in b) or (len(initials)>=3 and a==initials))


def clean_name(path):
    """A readable title: no .exe, version, platform or repack tags."""
    path=Path(path)
    stem=path.name
    while True:
        extension=next((e for e in EXTENSIONS if stem.lower().endswith(e) and len(stem)>len(e)),None)
        if not extension:break
        stem=stem[:-len(extension)]
    stem=re.sub(r'(?i)(?<=[a-z0-9])[_-]?(x86[_-]64|x64|x86)$','',stem)

    def meaningful(words):
        return bool(words) and not all(word.lower() in GENERIC for word in words.split())

    title=_words(stem)
    folders=[words for words in (_words(parent.name) for parent in path.parents if parent.name) if meaningful(words) and words.lower() not in CONTAINERS]
    if not meaningful(title):return folders[0] if folders else title or stem
    if folders and _fuller(stem,folders[0]):return folders[0]
    return title


def _adapter():
    for folder in (HERE,HERE.parent):
        if (folder/'updates.py').is_file():sys.path.insert(0,str(folder));break
    # In the installed plugin updates.py sits in runtime/ and its helper one level up.
    if (HERE.parent/'runtime_paths.py').is_file():sys.path.append(str(HERE.parent))
    from updates import DeckyAdapter
    for folder in (HERE/'vendor',HERE.parent/'vendor',HERE/'decky/vendor'):
        if list(folder.glob('websockets-*.whl')):return DeckyAdapter(folder)
    return DeckyAdapter(HERE/'vendor')


def backup_saves(appid,reason,home=None,state=None):
    """Snapshot a game's saves before an automatic change.

    Never raises and never stops the change; the caller must pass the report on.
    """
    try:
        for folder in (HERE,HERE/'decky',HERE.parent):
            if str(folder) not in sys.path:sys.path.append(str(folder))
        import safety
        from runtime_paths import resolve_state_dir
        home=Path(home or Path.home())
        # A larger `keep` so routine automatic copies do not push out manual ones at once.
        record=safety.snapshot_saves(state or resolve_state_dir(home),appid,home,label='auto: '+reason,keep=10)
    except Exception as error:
        message='ВНИМАНИЕ: резервную копию сохранений игры %s сделать не удалось: %s'%(appid,str(error)[:200])
        print(message,file=sys.stderr)
        return {'ok':False,'backup':None,'message':message}
    if not record:
        return {'ok':True,'backup':None,'message':'Копия не сделана: в префиксе Proton и userdata нет папок сохранений (сохранения Linux-игр не ищутся).'}
    message='Сохранения скопированы: '+record['id']
    if record.get('skippedCount'):message+='. Пропущено объектов: %d.'%record['skippedCount']
    return {'ok':True,'backup':record['id'],'message':message}


def installed_plugins(home):
    names=set()
    for manifest in Path(home,'homebrew/plugins').glob('*/plugin.json'):
        try:names.add(json.loads(manifest.read_text()).get('name'))
        except (OSError,ValueError):pass
    return names


def store_versions(opener=urllib.request.urlopen):
    request=urllib.request.Request(STORE,headers={'User-Agent':'deck-ai'})
    with opener(request,timeout=30) as response:listing=json.loads(response.read(20_000_000))
    found={}
    for plugin in listing:
        if plugin.get('name') in PLUGINS and plugin.get('versions'):
            latest=plugin['versions'][0]
            if not re.fullmatch('[0-9a-f]{64}',str(latest.get('hash',''))):raise ValueError('The Decky store returned an invalid checksum.')
            found[plugin['name']]=latest
    return found


INSTALL_JS='''(async()=>await new Promise((resolve,reject)=>{
 const [url,name,version,hash]=ARGS;let timer;
 const cleanup=()=>{clearTimeout(timer);DeckyBackend.removeEventListener('loader/add_plugin_install_prompt',handler);};
 const handler=(n,v,id,h)=>{if(n!==name||v!==version||h!==hash)return;cleanup();
  DeckyBackend.call('utilities/confirm_plugin_install',id).then(()=>resolve(true)).catch(reject);};
 DeckyBackend.addEventListener('loader/add_plugin_install_prompt',handler);
 timer=setTimeout(()=>{cleanup();reject(Error('Decky did not ask to confirm the installation'));},60000);
 DeckyBackend.call('utilities/install_plugin',url,name,version,hash,0).catch(e=>{cleanup();reject(e);});
}))()'''


def ensure_plugins(home=None,adapter=None,versions=None,sleep=time.sleep):
    home=Path(home or Path.home())
    if not (home/'homebrew/services/PluginLoader').is_file():
        raise RuntimeError('Decky Loader is not installed. Install it with the official Decky installer (the user types the administrator password), then run this again.')
    report={};present=installed_plugins(home)
    missing=[name for name in PLUGINS if name not in present]
    for name in PLUGINS:
        if name in present:report[name]='already installed'
    if missing:
        adapter=adapter or _adapter()
        versions=versions if versions is not None else store_versions()
    for name in missing:
        latest=versions.get(name)
        if not latest:report[name]='failed: not found in the Decky store';continue
        args=[latest.get('artifact') or ARTIFACT.format(latest['hash']),name,latest['name'],latest['hash']]
        try:
            adapter.evaluate(INSTALL_JS.replace('ARGS',json.dumps(args)),timeout=240)
            # Decky only logs a failed download or checksum, so look for the files.
            if name not in installed_plugins(home):raise RuntimeError('Decky did not write the plugin files; check the network and try again')
            report[name]='installed '+latest['name']
        except Exception as error:
            report[name]='failed: '+str(error)[:200]
        try:adapter.dismiss(latest['name'],latest['hash'],name)  # Decky's own question is already answered
        except Exception:pass
    if 'Decky LSFG-VK' in present or report.get('Decky LSFG-VK','').startswith('installed'):
        adapter=adapter or _adapter()
        report['lsfg-vk']=_install_layer(adapter,sleep)
    return report


def _install_layer(adapter,sleep):
    reason=''
    for attempt in range(3):
        if attempt:sleep(3)  # a freshly installed plugin needs a moment to load
        try:result=adapter.evaluate("DeckyBackend.call('loader/call_plugin_method','Decky LSFG-VK','install_lsfg_vk')",timeout=180)
        except Exception as error:reason=str(error);continue
        if isinstance(result,dict) and result.get('success'):
            return 'layer installed; frame generation also needs Lossless Scaling owned on Steam'
        reason=str(result.get('error') if isinstance(result,dict) else result);break
    return 'failed: open Decky LSFG-VK and press Install LSFG-VK ('+reason[:160]+')'


ADD_JS='''(async()=>{
 const p=PAYLOAD,apps=SteamClient.Apps;
 const same=appStore.allApps.find(a=>a.app_type===1073741824&&String(a.display_name||'').toLowerCase()===p.name.toLowerCase());
 if(same){  // reinstalled or moved: the old shortcut must launch the new file
  apps.SetShortcutExe(same.appid,p.exe);
  apps.SetShortcutStartDir(same.appid,p.directory);
  if(p.options)apps.SetShortcutLaunchOptions(same.appid,p.options);
  if(p.proton)apps.SpecifyCompatTool(same.appid,p.proton);
  return {appid:same.appid,created:false,updated:true};
 }
 const id=await apps.AddShortcut(p.name,p.exe,p.directory,p.options);
 if(!Number.isInteger(id)||id<=0)throw Error('Steam did not create the shortcut');
 apps.SetShortcutName(id,p.name);
 apps.SetShortcutStartDir(id,p.directory);
 if(p.options)apps.SetShortcutLaunchOptions(id,p.options);
 if(p.proton)apps.SpecifyCompatTool(id,p.proton);
 return {appid:id,created:true};
})()'''


def shortcut(path,name=None,options='',proton=None):
    path=Path(path).expanduser().absolute()
    if not path.is_file():raise ValueError('File not found: '+str(path))
    if '"' in str(path):raise ValueError('Steam cannot launch a path that contains a quote mark.')
    title=' '.join((name or clean_name(path)).split())
    for extension in EXTENSIONS:
        if title.lower().endswith(extension):title=clean_name(title)
    if proton is None and path.suffix.lower() in ('.exe','.bat','.msi','.lnk'):proton='proton_experimental'
    return {'name':title,'exe':'"'+str(path)+'"','directory':'"'+str(path.parent)+'"','options':options,'proton':proton or ''}


def _existing(title,home):
    """appids of shortcuts `add` would overwrite (same name, as in ADD_JS)."""
    import games
    return sorted({item['appid'] for item in games.shortcuts(home) if str(item['name']).lower()==title.lower()})


def add(path,name=None,options='',proton=None,adapter=None,home=None,state=None):
    data=shortcut(path,name,options,proton)
    # A reinstall or repair of a game already in Steam: keep a copy of its saves.
    try:backups=[backup_saves(appid,'before reinstall',home,state) for appid in _existing(data['name'],home)]
    except Exception as error:
        backups=[{'ok':False,'backup':None,'message':'ВНИМАНИЕ: не удалось проверить, есть ли игра в Steam; копия сохранений не сделана: '+str(error)[:200]}]
        print(backups[0]['message'],file=sys.stderr)
    result=(adapter or _adapter()).evaluate(ADD_JS.replace('PAYLOAD',json.dumps(data)))
    if not isinstance(result,dict) or not result.get('appid'):raise RuntimeError('Steam did not confirm the shortcut.')
    out={**data,**result}
    if backups:out['save_backup']=next((item for item in backups if not item['ok']),backups[0])
    return out


# --- Steam's own screens ------------------------------------------------------

# Routes taken from the Steam client's own UI bundle; DFL is Decky Loader's global.
OPEN_JS='''(()=>{
 const path=ROUTE,nav=window.DFL&&window.DFL.Navigation;
 if(!nav)return {ok:false};
 nav.Navigate(path);
 nav.CloseSideMenus();
 return {ok:true};
})()'''


def _open(route,adapter):
    try:result=(adapter or _adapter()).evaluate(OPEN_JS.replace('ROUTE',json.dumps(route)))
    except Exception as error:
        raise RuntimeError('Steam не открыл экран. Steam и Decky должны быть запущены. ('+str(error)[:200]+')')
    if not isinstance(result,dict) or not result.get('ok'):raise RuntimeError('Decky не дал открыть экран Steam. Обновите Decky Loader.')
    return {'opened':route}


def open_storage(adapter=None):
    """Settings > Storage, where the user picks games and moves them between drives."""
    return _open('/settings/storage',adapter)


def open_community_layouts(appid,adapter=None):
    text=str(appid).strip()
    if not re.fullmatch(r'[0-9]{1,10}',text) or not 0<int(text)<2**32:raise ValueError('Неверный appid: '+text[:40])
    return _open('/app/%d/controllerconfigurator/chooseconfiguration/community'%int(text),adapter)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('ensure-plugins')
    adding=sub.add_parser('add');adding.add_argument('path');adding.add_argument('--name')
    adding.add_argument('--options',default='');adding.add_argument('--proton')
    sub.add_parser('clean-name').add_argument('path')
    sub.add_parser('open-storage');sub.add_parser('open-layouts').add_argument('appid')
    argv=list(sys.argv[1:] if argv is None else argv)
    if '--options' in argv[:-1]:  # launch options often start with a dash
        at=argv.index('--options');argv[at:at+2]=['--options='+argv[at+1]]
    args=parser.parse_args(argv)
    try:
        if args.command=='ensure-plugins':result=ensure_plugins()
        elif args.command=='add':result=add(args.path,args.name,args.options,args.proton)
        elif args.command=='open-storage':result=open_storage()
        elif args.command=='open-layouts':result=open_community_layouts(args.appid)
        else:result={'name':clean_name(args.path)}
    except Exception as error:
        print('Error: '+str(error),file=sys.stderr);return 1
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 1 if any(str(value).startswith('failed') for value in result.values()) else 0


if __name__=='__main__':sys.exit(main())
