import contextlib,io,json,os,shlex,struct,sys,tempfile,unittest,urllib.error
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import games


def write(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(text if isinstance(text,bytes) else text.encode())


def shortcut(index,appid,name,exe,options=''):
    def text(key,value):return b'\x01'+key.encode()+b'\0'+value.encode()+b'\0'
    return (b'\x00'+str(index).encode()+b'\0\x02appid\0'+struct.pack('<i',appid)+text('AppName',name)
            +text('Exe',exe)+text('StartDir','"/tmp"')+text('LaunchOptions',options)+b'\x00tags\0\x08\x08')


class FakeAdapter:
    def __init__(self,result=None,error=None):self.calls=[];self.result=result or {'ok':True};self.error=error
    def evaluate(self,expression,**_):
        self.calls.append(expression)
        if self.error:raise self.error
        return self.result


class GamesTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.home=Path(self.temp.name).resolve()
        self.root=self.home/'.local/share/Steam';self.card=self.home/'card'
        write(self.root/'steamapps/libraryfolders.vdf','"libraryfolders"\n{\n "0" { "path" "%s" }\n "1" { "path" "%s" }\n}'%(self.root,self.card))
        self.manifest(self.root,620,'Portal 2','4');self.manifest(self.card,400,'Portal','1026')
        self.manifest(self.root,1493710,'Proton Experimental','4')
        for name in ('Proton - Experimental','Proton 9.0 (Beta)','Proton 8.0'):write(self.root/'steamapps/common'/name/'proton','')
        write(self.root/'compatibilitytools.d/GE-Proton9-20/compatibilitytool.vdf',
              '"compatibilitytools"\n{\n "compat_tools"\n {\n  "GE-Proton9-20" // id\n  {\n "display_name" "GE-Proton9-20"\n  }\n }\n}')
        write(self.root/'userdata/1/config/shortcuts.vdf',b'\x00shortcuts\0'+shortcut(0,-100,'Heroic Game','"/usr/bin/flatpak"',
              'run x "heroic://launch?appName=Abc&runner=legendary"')+shortcut(1,-200,'Old','"/nowhere/old.exe"')+b'\x08\x08')

    def tearDown(self):self.temp.cleanup()

    def manifest(self,library,appid,name,flags):
        write(library/('steamapps/appmanifest_%d.acf'%appid),
              '"AppState"\n{\n "appid" "%d"\n "name" "%s"\n "StateFlags" "%s"\n "installdir" "%s"\n}'%(appid,name,flags,name))

    def test_list(self):
        found={g['appid']:g for g in games.list_games(self.home)}
        self.assertEqual(set(found),{620,400,2**32-100,2**32-200})
        self.assertTrue(found[620]['installed']);self.assertFalse(found[400]['installed'])
        self.assertEqual(found[2**32-200]['exe'],'"/nowhere/old.exe"')
        self.assertIn(1493710,[g['appid'] for g in games.list_games(self.home,True)])

    def test_damaged_files(self):
        with self.assertRaises(ValueError):games.parse_binary_vdf(b'\x00a\0\x02b\0\x01')
        write(self.root/'userdata/1/config/shortcuts.vdf',b'\x09junk')
        write(self.root/'steamapps/appmanifest_9.acf','"AppState" { "appid" "x"')
        self.assertEqual(len(games.list_games(self.home)),2)

    def test_protons_and_suggestion(self):
        protons=games.installed_protons(self.home)
        self.assertEqual({p['tool'] for p in protons},{'proton_experimental','proton_9','proton_8','GE-Proton9-20'})
        self.assertEqual(games.suggest_proton({'tier':'platinum'},protons)['tool'],'proton_9')
        self.assertEqual(games.suggest_proton({'tier':'bronze'},protons)['tool'],'GE-Proton9-20')
        self.assertIsNone(games.suggest_proton(None,[])['tool'])
        self.assertEqual(games._official_id('Proton 6.3'),'proton_63')

    def test_protondb(self):
        seen=[]
        def opener(request,timeout):
            seen.append(request.full_url)
            return io.BytesIO(b'{"tier":"gold","confidence":"strong","total":5}')
        self.assertEqual(games.protondb(620,opener)['tier'],'gold')
        self.assertEqual(seen,['https://www.protondb.com/api/v1/reports/summaries/620.json'])
        def missing(request,timeout):raise urllib.error.HTTPError(request.full_url,404,'no',{},None)
        self.assertFalse(games.protondb(1,missing)['found'])
        def offline(request,timeout):raise OSError('down')
        self.assertFalse(games.proton_report(620,self.home,opener=offline)['protondb']['found'])
        with self.assertRaises(ValueError):games.protondb('1/../2',opener)

    def test_diagnose(self):
        write(self.home/'steam-620.log','\n'.join([
            'trace:loaddll Loaded mscoree.dll',
            '0024:err:module:import_dll Library VCRUNTIME140_1.dll (which is needed by game.exe) not found',
            'EasyAntiCheat failed to initialize -AUTH_PASSWORD=abc123secret']))
        write(self.root/'logs/console_log.txt','AppID 400 Permission denied\nGameAction [AppID 620] launch\nvkCreateInstance failed VK_ERROR_INCOMPATIBLE_DRIVER\nAppID 400 No space left on device\n')
        report=games.diagnose(620,self.home)
        self.assertEqual({p['id'] for p in report['problems']},{'vcrun','anticheat','vulkan'})
        self.assertNotIn('abc123secret',json.dumps(report))
        self.assertIn('protontricks 620',report['problems'][0]['fix'])
        self.assertEqual(len(report['logs']),2)
        quiet=games.diagnose(2**32-200,self.home)
        self.assertEqual(quiet['problems'],[])
        self.assertTrue(any('old.exe' in n for n in quiet['notes']))

    def config(self,tool,mtime=1000):
        path=self.root/'config/config.vdf'
        write(path,'"InstallConfigStore" { "Software" { "Valve" { "Steam" { "CompatToolMapping" { "620" { "name" "%s" } } } } } }'%tool)
        os.utime(path,(mtime,mtime))

    def test_set_and_undo(self):
        self.config('proton_8');adapter=FakeAdapter()
        first=games.set_proton(620,'proton_9',self.home,adapter)
        self.assertEqual(first['previous'],'proton_8')
        self.assertIn('SpecifyCompatTool',adapter.calls[0])
        games.set_proton(620,'GE-Proton9-20',self.home,adapter)
        self.assertEqual(games.undo_proton(620,self.home,adapter)['tool'],'proton_9')
        self.assertEqual(games.undo_proton(620,self.home,adapter)['tool'],'proton_8')
        with self.assertRaises(ValueError):games.undo_proton(620,self.home,adapter)

    def test_manual_change_blocks_undo(self):
        self.config('');adapter=FakeAdapter()
        games.set_proton(620,'proton_9',self.home,adapter)
        self.config('proton_8',mtime=4_000_000_000)
        with self.assertRaises(RuntimeError):games.undo_proton(620,self.home,adapter)
        self.assertEqual(games.undo_proton(620,self.home,adapter,force=True)['tool'],'')

    def test_refused_change_is_not_recorded(self):
        for adapter in (FakeAdapter({'ok':False,'available':['proton_9']}),FakeAdapter(error=OSError('closed'))):
            with self.assertRaises(RuntimeError):games.set_proton(620,'proton_7',self.home,adapter)
        self.assertFalse(games._journal(self.home).exists())
        adapter=FakeAdapter()
        for appid,tool in ((2**32-100,'proton_9'),(999,'proton_9'),(620,'a";alert(1)')):
            with self.assertRaises(ValueError):games.set_proton(appid,tool,self.home,adapter)
        self.assertEqual(adapter.calls,[])

    def test_heroic(self):
        config=self.home/'.var/app/com.heroicgameslauncher.hgl/config/heroic'
        write(config/'legendaryConfig/legendary/installed.json',json.dumps({
            'Abc':{'app_name':'Abc','title':"Alan's Game",'install_path':str(self.home)},
            'dlc':{'app_name':'dlc','title':'DLC','is_dlc':True},
            'bad id"':{'title':'Bad'}}))
        write(config/'gog_store/installed.json',json.dumps({'installed':[{'appName':'123','install_path':'/x/Witcher'},{'appName':'456','install_path':'/x/Unknown Folder'}]}))
        write(config/'store_cache/gog_library.json',json.dumps({'games':[{'app_name':'123','title':'The Witcher'}]}))
        found={g['app_name']:g for g in games.heroic_games(self.home)}
        self.assertEqual(set(found),{'Abc','123','456'})
        self.assertEqual(found['123']['title'],'The Witcher')
        self.assertEqual(found['456']['title_source'],'folder')
        self.assertTrue(found['Abc']['in_steam']);self.assertFalse(found['123']['in_steam'])
        parts=shlex.split(found['Abc']['add_command'])
        self.assertEqual(parts[parts.index('--name')+1],"Alan's Game")
        self.assertEqual(parts[-1],'run com.heroicgameslauncher.hgl --no-gui --no-sandbox "heroic://launch?appName=Abc&runner=legendary"')

    def test_cli_prints_json(self):
        for argv,code in ((['list'],0),(['proton','620','--offline'],0),(['diagnose','620'],0),(['heroic'],0),(['diagnose','abc'],1)):
            output=io.StringIO()
            with contextlib.redirect_stdout(output):self.assertEqual(games.main(argv,self.home),code)
            json.loads(output.getvalue())


if __name__=='__main__':unittest.main()
