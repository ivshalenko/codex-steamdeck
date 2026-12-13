#!/usr/bin/env python3
"""Build checked, deterministic release assets without publishing anything."""
import argparse,ast,base64,gzip,hashlib,importlib.util,json,os,shutil,subprocess,sys,tarfile,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def module(name,file):
    spec=importlib.util.spec_from_file_location(name,ROOT/'scripts'/file);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
package=module('release_package','check-package.py');manager=module('release_manager','manage-install.py');plugin_package=module('plugin_package','package-plugin.py')

def launcher_text(version,archive_digest=''):
    banner=base64.b64encode((ROOT/'docs/brand/installer.svg').read_bytes()).decode()
    source=(ROOT/'scripts/bootstrap.py').read_text().replace('@VERSION@',version).replace('@INSTALLER_BANNER@',banner).replace('@BUNDLED_ARCHIVE_SHA256@',archive_digest)
    # Embed the reviewed downloader: the downloaded .desktop file has no local
    # Python-module dependency, while installer/updater share the same behavior.
    downloader=(ROOT/'updates.py').read_text()
    function=next(n for n in ast.parse(downloader).body if isinstance(n,ast.FunctionDef) and n.name=='release_response')
    source=source.replace('from updates import release_response',ast.get_source_segment(downloader,function))
    encoded=base64.b64encode(source.encode()).decode()
    return '[Desktop Entry]\nType=Application\nName=Install Deck AI\nName[ru]=Установить Deck AI\nComment=Guided automatic or custom setup for Steam Deck\nExec=python3 -c "import base64;exec(base64.b64decode(\''+encoded+'\'))"'+(' %k' if archive_digest else '')+'\nIcon=system-software-install\nTerminal=false\nCategories=Utility;\n'

def installer_bundle(output,version,desktop,codex_files=()):
    """A browser-downloadable ZIP with executable permissions and bundled app."""
    target=Path(output)/f'Deck-AI-Setup-{version}.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_STORED) as archive:
        contents={
            'Install Deck AI.desktop':(launcher_text(version,hashlib.sha256(desktop.read_bytes()).hexdigest()).encode(),0o100755),
            desktop.name:(desktop.read_bytes(),0o100644),
            'README.txt':(('Deck AI '+version+'\n\nExtract this ZIP completely. Open Install Deck AI.desktop inside the extracted folder. Confirm the SteamOS launch prompt, choose your language and Automatic. The app and official Codex are included. Installing a missing Decky Loader and account sign-in still need internet.\n\nРаспакуйте ZIP целиком. В распакованной папке откройте Install Deck AI.desktop, подтвердите запуск, выберите Русский и Автоматически. Приложение и официальный Codex уже в архиве. Интернет нужен для отсутствующего Decky Loader и входа в аккаунт.\n').encode(),0o100644)}
        for name,(data,mode) in contents.items():
            info=zipfile.ZipInfo('Deck AI Setup/'+name,(2020,1,1,0,0,0));info.create_system=3;info.external_attr=mode<<16;archive.writestr(info,data)
        for path in codex_files:
            info=zipfile.ZipInfo('Deck AI Setup/codex/'+path.name,(2020,1,1,0,0,0));info.create_system=3;info.external_attr=0o100644<<16
            with path.open('rb') as source,archive.open(info,'w') as destination:shutil.copyfileobj(source,destination)
        for name in ('codex-LICENSE.md','codex-NOTICE.md','ripgrep-LICENSE-MIT.md'):
            info=zipfile.ZipInfo('Deck AI Setup/codex/'+name,(2020,1,1,0,0,0));info.create_system=3;info.external_attr=0o100644<<16;archive.writestr(info,(ROOT/'scripts/vendor'/name).read_bytes())
    return target

def build(output,codex_files=None):
    subprocess.run(['bash',str(ROOT/'scripts/check-release.sh')],cwd=ROOT,check=True,env={**os.environ,'DECK_AI_TEST_PYTHON':sys.executable})
    version,source=package.check();output=Path(output);output.mkdir(parents=True,exist_ok=True)
    desktop=output/f'deck-ai-{version}-steamdeck.tar.gz';plugin=output/f'deck-ai-{version}-decky.zip'
    # All archive metadata is fixed, independent of the machine/user building it.
    with desktop.open('wb') as raw,gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as gz,tarfile.open(fileobj=gz,mode='w') as tar:
        for rel in source:
            path=ROOT/rel;info=tar.gettarinfo(str(path),arcname=f'deck-ai-{version}/{rel}');info.uid=info.gid=0;info.uname=info.gname='';info.mtime=0
            info.mode=0o755 if os.access(path,os.X_OK) and path.suffix in ('.sh','') else 0o644
            with path.open('rb') as stream:tar.addfile(info,stream)
    runtime=plugin_package.files(ROOT)
    with zipfile.ZipFile(plugin,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        for rel,path in runtime.items():
            inner=Path('Deck AI')/rel;info=zipfile.ZipInfo(str(inner),(2020,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16;archive.writestr(info,path.read_bytes())
    remote=output/f'deck-ai-{version}-remote-control.zip'
    remote_files={'backend.py':ROOT/'backend.py','scripts/deck-remote.py':ROOT/'scripts/deck-remote.py','scripts/connect-deck.py':ROOT/'scripts/connect-deck.py','README.md':ROOT/'docs/REMOTE-CONTROL.md'}
    with zipfile.ZipFile(remote,'w',zipfile.ZIP_DEFLATED) as archive:
        for rel,path in remote_files.items():
            info=zipfile.ZipInfo('Deck-AI-Remote/'+rel,(2020,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16;archive.writestr(info,path.read_bytes())
        for name,content in {'Connect-Steam-Deck.command':'#!/bin/sh\ncd -- "$(dirname -- "$0")"\nexec python3 scripts/connect-deck.py\n','Connect-Steam-Deck.cmd':'@echo off\r\ncd /d "%~dp0"\r\nwhere py >nul 2>&1\r\nif %errorlevel%==0 (py -3 scripts\\connect-deck.py) else (python scripts\\connect-deck.py)\r\npause\r\n'}.items():
            info=zipfile.ZipInfo('Deck-AI-Remote/'+name,(2020,1,1,0,0,0));info.external_attr=(0o100755 if name.endswith('.command') else 0o100644)<<16;archive.writestr(info,content)
    setup=output/'Install-Deck-AI.desktop'
    setup.write_text(launcher_text(version));setup.chmod(0o755)
    if codex_files is None:
        codex=module('bundled_official_codex','install-codex.py')
        cache=Path(os.environ.get('DECK_AI_BUILD_CACHE',str(ROOT/'build/dependency-cache')))/'codex-0.166.0'
        codex_files=codex.prepare_bundle(cache)
    bundle=installer_bundle(output,version,desktop,codex_files)
    lgpl=module('lgpl_sources','build-lgpl-sources.py').build(ROOT,output,version,source)
    if codex_files:
        module('codex_corresponding_sources','build-codex-sources.py').append_sources(lgpl,Path(os.environ.get('DECK_AI_BUILD_CACHE',str(ROOT/'build/dependency-cache')))/'codex-sources')
    steam_artwork=output/f'deck-ai-{version}-steam-artwork.zip'
    with zipfile.ZipFile(steam_artwork,'w',zipfile.ZIP_DEFLATED) as archive:
        for name in ('capsule.png','header.png','hero.png','logo.png','icon.png'):
            info=zipfile.ZipInfo('Deck-AI-Steam/'+name,(2020,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16;archive.writestr(info,(ROOT/'decky/artwork'/name).read_bytes())
        info=zipfile.ZipInfo('Deck-AI-Steam/README.md',(2020,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16;archive.writestr(info,('# Deck AI Steam library artwork\n\nUse capsule.png for the vertical tile, header.png for the wide tile, hero.png for the details background, logo.png for the transparent title and icon.png for the shortcut icon.\n\nIn Deck AI, Settings > Deck AI in your Steam library > Add or refresh Deck AI in Steam applies the set and saves the previous artwork. Restore previous artwork returns the saved set.\n\nFull illustrated instructions: https://github.com/ivshalenko/codex-steamdeck/blob/main/docs/GAMING-ART.md\n').encode())
    update_manifest=output/'UPDATE-MANIFEST.json'
    app_files={str(rel):hashlib.sha256((ROOT/rel).read_bytes()).hexdigest() for rel in manager.source_files(ROOT)}
    update_manifest.write_text(json.dumps({'protocol':1,'version':version,'minimumPython':[3,9],'packages':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (desktop,plugin)},'appFiles':app_files,'pluginFiles':{str(rel):hashlib.sha256(path.read_bytes()).hexdigest() for rel,path in runtime.items()},'dependency':{'name':'websockets','path':'decky/vendor/'+plugin_package.WHEEL,'version':plugin_package.WHEEL.split('-')[1]}},indent=2)+'\n')
    checksums=output/'SHA256SUMS.txt';checksums.write_text(''.join(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.name+'\n' for path in (desktop,plugin,remote,setup,bundle,lgpl,update_manifest,steam_artwork)))
    report={'version':version,'sourceFiles':len(source),'pluginFiles':len(runtime),'licenseSelected':(ROOT/'LICENSE').is_file(),'published':False,'checks':'compile, shell syntax, TypeScript, frontend logic, Python regression tests, package allowlist','manualChecksRequired':['Second Steam Deck/SteamOS installation','SteamOS suspend/resume during a task','Live optional providers with owner accounts','Human microphone accuracy in a running game']}
    (output/'BUILD-REPORT.json').write_text(json.dumps(report,indent=2)+'\n');return output

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=ROOT/'build/releases');args=parser.parse_args()
    try:print(build(args.output))
    except (OSError,ValueError,subprocess.CalledProcessError) as exc:parser.exit(1,str(exc)+'\n')
