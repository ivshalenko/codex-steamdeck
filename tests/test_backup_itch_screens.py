import json,sqlite3,struct,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import games,maintenance,safety,steam_tools,toolbox


def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(data if isinstance(data,bytes) else data.encode())
    return path


def shortcut(appid,name,exe):
    def text(key,value):return b'\x01'+key.encode()+b'\0'+value.encode()+b'\0'
    return (b'\x00shortcuts\0\x000\0\x02appid\0'+struct.pack('<I',appid)+text('AppName',name)
            +text('Exe',exe)+b'\x08\x08\x08')


class Adapter:
    def __init__(self,result=None):self.calls=[];self.result=result or {'ok':True}
    def evaluate(self,expression,**_):self.calls.append(expression);return self.result


class Case(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.home=Path(folder.name).resolve();self.state=self.home/'.local/state/deck-ai'
        self.steam=self.home/'.local/share/Steam'
        write(self.steam/'steamapps/appmanifest_620.acf','"AppState" { "appid" "620" "name" "Portal 2" "StateFlags" "4" }')

    def save(self,appid):
        write(self.steam/('steamapps/compatdata/%d/pfx/drive_c/users/steamuser/save.dat'%appid),'progress')

    def backups(self,appid):return safety.list_backups(self.state,appid)


class Saves(Case):
    def test_proton_change_and_undo_copy_saves_first(self):
        self.save(620)
        result=games.set_proton(620,'proton_9',self.home,Adapter())
        self.assertEqual(result['save_backup']['backup'],self.backups(620)[0]['id'])
        self.assertTrue(games.undo_proton(620,self.home,Adapter(),force=True)['save_backup']['ok'])
        self.assertEqual({r['label'] for r in self.backups(620)},{'auto: before Proton change'})

    def test_failed_backup_is_reported_and_does_not_block(self):
        adapter=Adapter()
        with patch.object(safety,'snapshot_saves',side_effect=OSError('disk full')),patch('sys.stderr'):
            result=games.set_proton(620,'proton_9',self.home,adapter)
        self.assertTrue(result['changed']);self.assertEqual(len(adapter.calls),1)
        self.assertFalse(result['save_backup']['ok']);self.assertIn('disk full',result['save_backup']['message'])

    def test_reinstalling_a_shortcut_copies_its_saves(self):
        appid=2**31+5;self.save(appid)
        write(self.steam/'userdata/1/config/shortcuts.vdf',shortcut(appid,'My Game','"/old/game.exe"'))
        target=write(self.home/'Games/My Game/game.exe','x')
        result=steam_tools.add(target,'my game',adapter=Adapter({'appid':appid}),home=self.home)
        self.assertEqual(result['save_backup']['backup'],self.backups(appid)[0]['id'])
        fresh=steam_tools.add(target,'Other',adapter=Adapter({'appid':7}),home=self.home)
        self.assertNotIn('save_backup',fresh)

    def test_profile_from_the_panel(self):
        self.save(620)
        with patch.object(toolbox.performance,'apply_profile',return_value={'appid':620}):
            result=toolbox._apply_profile({'home':self.home,'state':self.state},{'appid':620,'profile':'battery'})
        self.assertEqual(result['save_backup']['backup'],self.backups(620)[0]['id'])


class Itch(Case):
    def database(self,rows):
        path=self.home/'.config/itch/db/butler.db';path.parent.mkdir(parents=True)
        db=sqlite3.connect(str(path))
        db.executescript('''create table games(id integer,title text);
            create table install_locations(id text,path text);
            create table caves(id text,game_id integer,install_location_id text,install_folder_name text,
                               custom_install_folder text,verdict text);''')
        db.execute('insert into install_locations values(?,?)',('appdata',str(self.home/'apps')))
        for number,(title,folder,candidates) in enumerate(rows):
            db.execute('insert into games values(?,?)',(number,title))
            db.execute('insert into caves values(?,?,?,?,?,?)',(str(number),number,'appdata',folder,'',
                json.dumps({'basePath':str(self.home/'apps'/folder),'candidates':candidates})))
            for item in candidates:write(self.home/'apps'/folder/item['path'],'x')
        db.commit();db.close()

    def test_lists_games_and_only_offers_an_unambiguous_program(self):
        def c(path,flavor,depth=1):return {'path':path,'flavor':flavor,'depth':depth}
        self.database([('One','one',[c('One.exe','windows'),c('run.sh','script'),c('lib/tool','linux',2)]),
                       ('Two','two',[c('a.exe','windows'),c('b.exe','windows')]),
                       ('Web','web',[c('index.html','html')]),
                       ('Bad','bad',[c('../one/run.sh','script')])])
        found={g['title']:g for g in games.itch_games(self.home)}
        self.assertEqual(found['One']['exe'],str(self.home/'apps/one/run.sh'))
        self.assertIn('steam_tools.py',found['One']['add_command'])
        self.assertIsNone(found['Two']['add_command']);self.assertEqual(len(found['Two']['candidates']),2)
        self.assertEqual(found['Web']['candidates'],[]);self.assertEqual(found['Bad']['candidates'],[])

    def test_absent_or_unreadable(self):
        self.assertEqual(games.itch_games(self.home),[])
        write(self.home/'.config/itch/db/butler.db','not a database'*100)
        with self.assertRaises(RuntimeError):games.itch_games(self.home)


class Screens(unittest.TestCase):
    def test_routes(self):
        adapter=Adapter()
        self.assertEqual(steam_tools.open_storage(adapter)['opened'],'/settings/storage')
        route=steam_tools.open_community_layouts(620,adapter)['opened']
        self.assertEqual(route,'/app/620/controllerconfigurator/chooseconfiguration/community')
        self.assertIn(json.dumps(route),adapter.calls[-1])
        with self.assertRaises(ValueError):steam_tools.open_community_layouts('1/../2',adapter)
        with self.assertRaises(RuntimeError):steam_tools.open_storage(Adapter({'ok':False}))


class SignIn(unittest.TestCase):
    def test_only_the_exit_code_is_used(self):
        for code,expected in ((0,True),(1,False),(2,None)):
            def run(args,**options):
                self.assertEqual((options['stdout'],options['stderr']),(subprocess.DEVNULL,)*2)
                return subprocess.CompletedProcess(args,code)
            self.assertIs(maintenance.signed_in('codex',('login','status'),'/h',run),expected)

    def test_self_check_statuses(self):
        with patch.object(maintenance,'_find_cli',return_value='/bin/x'),\
             patch.object(maintenance,'signed_in',side_effect=[True,False]):
            results=maintenance.check_agents('/h')
        self.assertEqual([r['status'] for r in results],['ok','warn'])


if __name__=='__main__':unittest.main()
