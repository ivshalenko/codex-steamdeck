"""Self-check, post-update recovery, storage safety and report redaction, in temporary folders only."""
import json,os,struct,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import maintenance

SHORTCUT=3000000000


def shortcuts_vdf(appid,name,options=''):
    def text(key,value):return b'\x01'+key.encode()+b'\0'+value.encode()+b'\0'
    entry=b'\x02appid\0'+struct.pack('<I',appid)+text('AppName',name)+text('LaunchOptions',options)
    return b'\x00shortcuts\0\x000\0'+entry+b'\x08\x08\x08'


class Case(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve();self.home=self.root/'home';self.home.mkdir()
        self.proc=self.root/'proc';self.proc.mkdir()
        # Never ask a real Codex or Claude Code about a real account from tests.
        finder=patch.object(maintenance,'_find_cli',return_value=None);finder.start();self.addCleanup(finder.stop)

    def file(self,path,text=''):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(text) if isinstance(text,bytes) else path.write_text(text)
        return path

    def decky(self,*plugins):
        self.file(self.home/'homebrew/services/PluginLoader')
        for name in plugins:self.file(self.home/'homebrew/plugins'/name/'plugin.json',json.dumps({'name':name}))


class SelfCheck(Case):
    def test_microphone(self):
        def pactl(source,muted='Mute: no'):
            return lambda args,env=None:SimpleNamespace(returncode=0,stdout=source if 'get-default-source' in args else muted)
        with patch.object(maintenance.shutil,'which',return_value='/bin/pactl'):
            status=lambda run:maintenance.check_microphone(self.home,run)['status']
            self.assertEqual(status(pactl('mic\n')),'ok')
            self.assertEqual(status(pactl('mic\n','Mute: yes')),'warn')
            self.assertEqual(status(pactl('speaker.monitor\n')),'fail')

    def test_network_disk_steam_and_agents(self):
        def offline(*args,**kwargs):raise OSError
        self.assertEqual(maintenance.check_network(offline)['status'],'fail')
        usage=lambda free:lambda path:SimpleNamespace(free=free)
        self.assertEqual(maintenance.check_disk(self.home,usage(10))['status'],'fail')
        self.assertEqual(maintenance.check_disk(self.home,usage(50*maintenance.GB))['status'],'ok')
        self.assertEqual(maintenance.check_steam(self.proc)['status'],'warn')
        self.file(self.proc/'5/comm','steam\n');self.file(self.proc/'5/cmdline','steam')
        self.assertEqual(maintenance.check_steam(self.proc)['status'],'ok')
        with patch.object(maintenance,'_find_cli',return_value=None):
            self.assertEqual({x['status'] for x in maintenance.check_agents(self.home)},{'fail'})

    def test_every_result_is_complete_even_when_a_check_raises(self):
        with patch.object(maintenance,'check_network',side_effect=RuntimeError('boom')),\
             patch.object(maintenance,'check_microphone',return_value=maintenance._result('microphone','ok','m')):
            results=maintenance.self_check(self.home)
        self.assertEqual({'microphone','network','steam','decky','steamgriddb','lsfg_plugin','lsfg_layer','codex','claude','disk'},{x['id'] for x in results})
        for item in results:self.assertIn(item['status'],('ok','warn','fail'))


class AfterUpdate(Case):
    def release(self,build):return self.file(self.root/'os-release',f'BUILD_ID={build}\n')

    def check(self,build):return maintenance.after_update(self.home,self.root/'state',self.release(build))

    def test_missing_plugin_is_remembered_and_only_it_is_restored(self):
        self.decky('SteamGridDB')
        self.assertEqual(self.check(1)['missing'],[])
        (self.home/'homebrew/plugins/SteamGridDB/plugin.json').unlink()
        result=self.check(2)
        self.assertEqual((result['missing'],result['os_updated'],result['can_restore']),(['SteamGridDB'],True,True))
        self.assertTrue(self.check(2)['os_updated'])  # still reported until restored
        home=self.home
        class Adapter:
            calls=[]
            def evaluate(self,expression,timeout=90):
                self.calls.append(expression)
                (home/'homebrew/plugins/SteamGridDB/plugin.json').write_text('{"name":"SteamGridDB"}')
            def dismiss(self,*args):pass
        versions={name:{'name':'1.0','hash':'a'*64} for name in maintenance.steam_tools.PLUGINS}
        restored=maintenance.restore_plugins(self.home,self.root/'state',Adapter(),versions)
        self.assertTrue(restored['ok'],restored)
        self.assertEqual(list(restored['report']),['SteamGridDB']);self.assertEqual(len(Adapter.calls),1)
        self.assertEqual(self.check(2)['missing'],[])

    def test_missing_loader_needs_the_user(self):
        self.decky('SteamGridDB');self.check(1)
        (self.home/'homebrew/services/PluginLoader').unlink()
        self.assertTrue(self.check(2)['needs_decky'])
        self.assertTrue(maintenance.restore_plugins(self.home,self.root/'state')['needs_decky'])


class Storage(Case):
    def setUp(self):
        super().setUp()
        self.steam=self.home/'.local/share/Steam';self.card=self.root/'card'
        self.file(self.steam/'steamapps/libraryfolders.vdf',
                  '"libraryfolders"\n{\n "0" { "path" "%s" }\n "1" { "path" "%s" }\n}'%(self.steam,self.card))
        self.file(self.steam/'steamapps/appmanifest_10.acf','"AppState" { "appid" "10" "name" "Main Game" }')
        self.file(self.card/'steamapps/appmanifest_20.acf','"AppState" { "appid" "20" "name" "Card Game" }')
        self.file(self.steam/'userdata/1/config/shortcuts.vdf',
                  shortcuts_vdf(SHORTCUT,'My Port','STEAM_COMPAT_DATA_PATH=/x/steamapps/compatdata/40 %command%'))

    def entry(self,kind,appid,library=None):
        path=(library or self.steam)/'steamapps'/kind/str(appid)
        self.file(path/'data.bin','x'*5000)
        return str(path)

    def report(self):return maintenance.storage_report(self.home,self.proc)

    def delete(self,keys):return maintenance.delete_storage(keys,self.home,self.proc)

    def test_names_orphans_and_both_libraries(self):
        for args in (('compatdata',10),('shadercache',20,self.card),('compatdata',30),('compatdata',SHORTCUT)):self.entry(*args)
        items={(x['kind'],x['appid']):x for x in self.report()['items']}
        self.assertEqual(items['compatdata','10']['name'],'Main Game')
        self.assertEqual(items['shadercache','20']['name'],'Card Game')
        self.assertTrue(items['compatdata','30']['orphan']);self.assertGreater(items['compatdata','30']['size'],4000)
        port=items['compatdata',str(SHORTCUT)]
        self.assertEqual((port['name'],port['protected'],port['orphan']),('My Port',True,False))

    def test_only_listed_entries_are_deleted_and_non_steam_prefixes_never(self):
        kept=self.entry('compatdata',10);orphan=self.entry('compatdata',30)
        protected=[self.entry('compatdata',SHORTCUT),self.entry('compatdata',SHORTCUT+1),self.entry('compatdata',40)]
        cache=self.entry('shadercache',SHORTCUT)
        result=self.delete([orphan,cache,*protected,str(self.home),orphan+'/../10'])
        self.assertEqual(result['deleted'],[orphan,cache]);self.assertEqual(len(result['refused']),5)
        for path in (kept,*protected):self.assertTrue(os.path.isdir(path))
        with self.assertRaises(TypeError):self.delete(kept)

    def test_missing_card_blocks_orphan_prefix_deletion(self):
        orphan=self.entry('compatdata',30)
        os.rename(self.card,self.root/'ejected')
        report=self.report()
        self.assertEqual(report['missing_libraries'],[str(self.card)]);self.assertFalse(report['items'][0]['orphan'])
        self.assertEqual(self.delete([orphan])['deleted'],[])

    def test_damaged_shortcuts_block_prefix_deletion(self):
        self.file(self.steam/'userdata/1/config/shortcuts.vdf',b'\x00shortcuts\0\x01')
        orphan=self.entry('compatdata',30)
        self.assertEqual(self.delete([orphan])['deleted'],[])

    def test_running_game_is_not_touched(self):
        cache=self.entry('shadercache',10)
        self.file(self.proc/'7/comm','reaper');self.file(self.proc/'7/cmdline','reaper\0SteamLaunch\0AppId=10')
        self.file(self.proc/'7/cmdline','reaper SteamLaunch AppId=10 --')
        self.assertEqual(self.delete([cache])['deleted'],[])

    def test_symlinks_are_not_followed(self):
        outside=self.root/'outside';precious=self.file(outside/'precious','keep')
        inner=self.entry('shadercache',30);os.symlink(outside,Path(inner)/'link')
        linked=self.steam/'steamapps/shadercache/31';os.symlink(outside,linked)
        os.symlink(outside,self.card/'steamapps/compatdata');self.file(outside/'50/save','keep')
        report=self.report()
        self.assertEqual([x['appid'] for x in report['items']],['30'])
        result=self.delete([inner,str(linked),str(self.card/'steamapps/compatdata/50')])
        self.assertEqual(result['deleted'],[inner])
        self.assertTrue(precious.is_file());self.assertTrue((outside/'50/save').is_file())


class Report(Case):
    def test_personal_data_is_removed(self):
        home=self.root/'home/petrov';home.mkdir()
        secrets=['petrov','alice@example.com','192.168.1.44','fe80::1c2d:3e4f:5a6b:7c8d','sk-proj-abcdefgh12345678',
                 'hunter2','eyJhbGciOi.eyJzdWIi.c2lnbmF0','aa:bb:cc:dd:ee:ff','Passport scan','9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c','my-nas']
        self.file(home/'.ssh/config','Host my-nas\n  HostName 10.0.0.9\n')
        self.file(home/'homebrew/logs/Deck AI/plugin.log','\n'.join([
            f'12:30:45 ERROR open {home}/Documents/Passport scan.pdf',
            'ERROR /home/petrov/.local/share/deck-ai/app.py failed for alice@example.com from 192.168.1.44 and fe80::1c2d:3e4f:5a6b:7c8d',
            'error: Authorization: Bearer abc.def.ghi','error token=hunter2 key sk-proj-abcdefgh12345678',
            'error jwt eyJhbGciOi.eyJzdWIi.c2lnbmF0 mac aa:bb:cc:dd:ee:ff id 9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c',
            'error: ssh to my-nas failed','INFO private chat text']))
        text=maintenance.problem_report(home,self.root/'state',['Warning: {"password": "hunter2"}'],checks=[])
        for secret in secrets+['private chat text','abc.def.ghi']:self.assertNotIn(secret,text)
        self.assertIn('12:30:45 ERROR',text);self.assertIn('~/.local/share/deck-ai/app.py',text)

    def test_default_deck_user_keeps_product_name(self):
        self.assertEqual(maintenance.redact('Deck AI error in /home/deck/homebrew/x',Path('/home/deck')),'Deck AI error in ~/homebrew/x')


if __name__=='__main__':unittest.main()
