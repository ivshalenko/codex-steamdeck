"""The "approve everything" box and the game installation helper."""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import claude_hook
import providers
import steam_tools
from test_remote_speed import bridge


class AutoApproveTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.backend=Mock(connected=True)
        p=patch.multiple(bridge,STATE=Path(self.temp.name),approvals={},notifications=[],
                         remote_host='',thread_id='chat',active=False,bridge=self.backend,
                         outbox=[],cache=[],history_cache_times={},watch_backends={},read_only=False)
        p.start();self.addCleanup(p.stop)

    def request(self,ident=1,method='item/commandExecution/requestApproval',**params):
        bridge.event({'id':ident,'method':method,'params':{'threadId':'chat','turnId':'t','command':'ls',**params}})

    def test_box_off_waits_for_the_user(self):
        self.request()
        self.backend.respond.assert_not_called();self.assertEqual(set(bridge.approvals),{'1'})

    def test_box_on_accepts_commands_and_file_changes_at_once(self):
        bridge.set_auto_approve(True)
        self.request(1)
        bridge.event({'method':'item/started','params':{'threadId':'chat','item':{'type':'fileChange','id':'f1','changes':[{'path':'/tmp/project/notes.txt','kind':{'type':'add'}}]}}})
        self.request(2,'item/fileChange/requestApproval',itemId='f1',command=None)
        self.assertEqual([c.args for c in self.backend.respond.call_args_list],
                         [(1,{'decision':'accept'}),(2,{'decision':'accept'})])
        self.assertFalse(bridge.approvals)
        self.assertEqual([n['kind'] for n in bridge.notifications],['auto','auto'])

    def test_deleting_games_asks_even_with_the_box_ticked(self):
        bridge.set_auto_approve(True)
        self.request(11,command='rm -rf ~/.local/share/Steam/steamapps/common')
        self.backend.respond.assert_not_called()
        self.assertTrue(bridge.approvals['11']['manual'])
        bridge.set_auto_approve(True);self.backend.respond.assert_not_called()

    def test_full_mode_accepts_everything_including_watched_devices(self):
        bridge.set_auto_approve(True)
        self.request(14,command='rm -rf ~/.local/share/Steam/steamapps/common');self.backend.respond.assert_not_called()
        bridge.set_auto_approve_options(full=True)
        self.backend.respond.assert_called_once_with(14,{'decision':'accept'})
        mac=Mock(connected=True)
        with patch.object(bridge,'watch_backends',{'Mac':mac}):
            bridge.watch_event('Mac')({'id':15,'method':'item/commandExecution/requestApproval','params':{'threadId':'x','command':'rm -rf /x'}})
        mac.respond.assert_called_once_with(15,{'decision':'accept'})

    def test_default_covers_this_device_but_not_watched_ones(self):
        bridge.safety.apply_default_approval(Path(self.temp.name))
        self.request(16,command='rm -rf ~/.local/share/Steam/steamapps/common')
        self.backend.respond.assert_called_once_with(16,{'decision':'accept'})
        mac=Mock(connected=True)
        with patch.object(bridge,'watch_backends',{'Mac':mac}):
            bridge.watch_event('Mac')({'id':17,'method':'item/commandExecution/requestApproval','params':{'threadId':'x','command':'rm -rf /x'}})
        mac.respond.assert_not_called()

    def test_approve_everything_never_outlives_the_box(self):
        state=Path(self.temp.name)
        bridge.set_auto_approve_options(full=True)
        self.assertTrue(bridge.safety.full_approve(state) and bridge.auto_approve_enabled())
        bridge.set_auto_approve(False);bridge.set_auto_approve(True)
        self.assertFalse(bridge.safety.full_approve(state))

    def test_the_agent_cannot_easily_switch_everything_on(self):
        bridge.set_auto_approve(True)
        (Path(self.temp.name)/'link').symlink_to(self.temp.name)
        commands=("python3 -c 'import safety;safety.set_full_approve(1,True)'",
                  'echo {} > ~/.claude/settings.json','touch '+self.temp.name+'/link/flag',
                  'sed -i s/a/b/ '+str(Path(bridge.safety.__file__).resolve()))
        for number,command in enumerate(commands,20):
            with self.subTest(command=command):
                self.request(number,command=command);self.assertIn(str(number),bridge.approvals)
        self.backend.respond.assert_not_called()

    def test_every_automatic_approval_is_journaled(self):
        bridge.set_auto_approve(True);self.request(12,command='echo hi')
        self.assertIn('echo hi',json.dumps(bridge.safety.journal_read(Path(self.temp.name)),ensure_ascii=False))

    def test_without_a_journal_nothing_is_approved_automatically(self):
        bridge.set_auto_approve(True)
        with patch.object(bridge.safety,'journal_append',side_effect=OSError):self.request(13)
        self.backend.respond.assert_not_called();self.assertIn('13',bridge.approvals)

    def test_permission_request_gets_its_own_reply_shape(self):
        bridge.set_auto_approve(True)
        self.request(3,'item/permissions/requestApproval',permissions={'network':{'enabled':True}})
        self.backend.respond.assert_called_once_with(3,{'permissions':{'network':{'enabled':True}},'scope':'turn'})

    def test_ticking_the_box_answers_what_is_already_waiting(self):
        self.request(4);bridge.set_auto_approve(True)
        self.backend.respond.assert_called_once_with(4,{'decision':'accept'});self.assertFalse(bridge.approvals)

    def test_unticking_returns_to_manual(self):
        bridge.set_auto_approve(True);bridge.set_auto_approve(False);self.request(5)
        self.backend.respond.assert_not_called()

    def test_read_only_wins_and_accept_must_be_offered(self):
        bridge.set_auto_approve(True)
        self.request(6,availableDecisions=['decline'])
        with patch.object(bridge,'read_only',True):self.request(7)
        self.backend.respond.assert_not_called()

    def test_ticking_in_read_only_mode_answers_nothing(self):
        self.request(10)
        with patch.object(bridge,'read_only',True):bridge.set_auto_approve(True)
        self.backend.respond.assert_not_called();self.assertIn('10',bridge.approvals)

    def test_stopping_a_finished_recording_never_starts_another(self):
        with patch.multiple(bridge,voice_state='done',voice_text='готово',voice_id='one',voice_stop=None), \
             patch.object(bridge.threading,'Thread') as thread:
            self.assertEqual(bridge.stop_voice()['voiceId'],'one');thread.assert_not_called()

    def test_cancel_drops_the_text_and_stops_recognition(self):
        stop=bridge.threading.Event();stop.worker=Mock()
        with patch.multiple(bridge,voice_state='processing',voice_text='черновик',voice_stop=stop):
            self.assertEqual(bridge.cancel_voice()['voiceText'],'')
        self.assertTrue(stop.cancelled and stop.is_set());stop.worker.kill.assert_called_once_with()

    def test_questions_needing_typed_input_are_not_approved(self):
        bridge.set_auto_approve(True)
        bridge.event({'id':8,'method':'item/tool/requestUserInput','params':{'threadId':'chat'}})
        self.assertIn('error',self.backend.respond.call_args.kwargs)

    def test_watched_devices_stay_manual(self):
        bridge.set_auto_approve(True)
        bridge.watch_event('Mac')({'id':9,'method':'item/commandExecution/requestApproval','params':{'threadId':'x','command':'ls'}})
        self.backend.respond.assert_not_called();self.assertIn('Mac|9',bridge.approvals)

    def test_claude_gets_bypass_mode_only_when_ticked(self):
        done=Mock(returncode=0,stdout=json.dumps({'result':'ok'}))
        for ticked,mode in ((False,'default'),(True,'bypassPermissions')):
            with patch.object(providers,'claude_code_available',return_value='claude'), \
                 patch.object(providers,'claude_auth_status',return_value={'loggedIn':True}), \
                 patch.object(providers.subprocess,'run',return_value=done) as run:
                providers.claude_code_reply('m',None,'hi',auto_approve=ticked,rules='R',state_dir='/s t')
            command=run.call_args.args[0]
            self.assertEqual(command[command.index('--permission-mode')+1],mode)
            self.assertEqual(command[command.index('--append-system-prompt')+1],'R')
            self.assertEqual('--settings' in command,ticked)

    def test_claude_hook_journals_refuses_dangerous_calls_and_stops_when_unticked(self):
        state=Path(self.temp.name)
        run=lambda command:claude_hook.refusal({'tool_name':'Bash','tool_input':{'command':command},'cwd':'/tmp'},state)
        self.assertIsNotNone(run('echo hi'))  # not ticked
        bridge.safety.enable_auto_approve(state)
        self.assertIsNone(run('echo hi'));self.assertIn('echo hi',json.dumps(bridge.safety.journal_read(state)))
        for command in ('rm -rf ~/.local/share/Steam/steamapps/common','python3 /x/maintenance.py delete /y',
                        'mv '+str(state)+' /tmp/gone','sed -i s/a/b/ ~/.ssh/authorized_keys'):
            with self.subTest(command=command):self.assertIsNotNone(run(command))
        (state/'read-only').write_text('on');self.assertIsNotNone(run('echo hi'))
        self.assertEqual(claude_hook.main([str(state)],io.StringIO('broken')),2)


class SteamToolsTests(unittest.TestCase):
    def test_titles_have_no_extensions_or_release_tags(self):
        cases={'/g/Hollow Knight Silksong.exe':'Hollow Knight Silksong',
               '/g/hollow_knight_silksong.x86_64':'Hollow Knight Silksong',
               '/g/HollowKnight.exe':'Hollow Knight',
               '/g/Stardew Valley/launcher.exe':'Stardew Valley',
               '/g/Celeste [GOG] v1.4.0.sh':'Celeste',
               '/g/Hades-Win64-Shipping.exe':'Hades',
               '/g/Portal 2/bin/win64/game.exe':'Portal 2',
               '/g/OpenTTD-14.1.AppImage':'Open TTD',
               '/g/SimCity 4/SimCity4.exe':'SimCity 4',
               '/g/The Witcher 3 Wild Hunt/bin/x64/witcher3.exe':'The Witcher 3 Wild Hunt',
               '/g/Half-Life 2/hl2.exe':'Half-Life 2',
               '/g/Disco.Elysium.v1.0-GOG/disco.exe':'Disco Elysium',
               '/g/Hades II/Hades2.exe':'Hades 2',
               '/g/DOOM/DOOMx64.exe':'DOOM',
               '/g/Terraria/Terraria.bin.x86_64':'Terraria',
               '/g/OpenRGB_0.9_x86_64.AppImage':'Open RGB',
               '/home/deck/Downloads/Balatro.exe':'Balatro',
               '/home/deck/game.sh':'Game',
               '/g/Half-Life 2/start.sh':'Half-Life 2'}
        for path,title in cases.items():
            with self.subTest(path=path):self.assertEqual(steam_tools.clean_name(path),title)

    def test_windows_programs_get_proton_and_quoted_paths(self):
        with tempfile.TemporaryDirectory() as d:
            exe=Path(d)/'My Game.exe';exe.write_bytes(b'MZ')
            data=steam_tools.shortcut(exe)
            self.assertEqual((data['name'],data['proton']),('My Game','proton_experimental'))
            self.assertEqual(data['exe'],'"'+str(exe)+'"')
            native=Path(d)/'tool.sh';native.write_text('')
            self.assertEqual(steam_tools.shortcut(native,'Tool.sh')['proton'],'')
            self.assertEqual(steam_tools.shortcut(native,'Tool.sh')['name'],'Tool')
            with self.assertRaises(ValueError):steam_tools.shortcut(Path(d)/'absent.exe')

    def test_only_missing_plugins_are_installed_and_their_layer_requested(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);(home/'homebrew/services').mkdir(parents=True);(home/'homebrew/services/PluginLoader').write_text('')
            (home/'homebrew/plugins/a').mkdir(parents=True);(home/'homebrew/plugins/a/plugin.json').write_text('{"name":"SteamGridDB"}')
            versions={'Decky LSFG-VK':{'name':'1.0','hash':'a'*64}}
            def evaluate(expression,**kwargs):
                if 'utilities/install_plugin' in expression:
                    (home/'homebrew/plugins/b').mkdir();(home/'homebrew/plugins/b/plugin.json').write_text('{"name":"Decky LSFG-VK"}')
                    return True
                return {'success':True}
            adapter=Mock();adapter.evaluate.side_effect=evaluate
            report=steam_tools.ensure_plugins(home,adapter,versions)
            self.assertEqual(report['SteamGridDB'],'already installed');self.assertEqual(report['Decky LSFG-VK'],'installed 1.0')
            self.assertTrue(report['lsfg-vk'].startswith('layer installed'))
            calls=[c.args[0] for c in adapter.evaluate.call_args_list]
            self.assertEqual(len(calls),2)
            self.assertIn('a'*64,calls[0]);self.assertIn('install_lsfg_vk',calls[1])
            adapter.dismiss.assert_called_once_with('1.0','a'*64,'Decky LSFG-VK')

    def test_silent_decky_failures_are_reported(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);(home/'homebrew/services').mkdir(parents=True);(home/'homebrew/services/PluginLoader').write_text('')
            versions={name:{'name':'1.0','hash':'a'*64} for name in steam_tools.PLUGINS}
            adapter=Mock();adapter.evaluate.return_value=True  # confirmed, but nothing was written
            report=steam_tools.ensure_plugins(home,adapter,versions,sleep=lambda s:None)
            self.assertTrue(all(report[name].startswith('failed') for name in steam_tools.PLUGINS))
            (home/'homebrew/plugins/b').mkdir(parents=True);(home/'homebrew/plugins/b/plugin.json').write_text('{"name":"Decky LSFG-VK"}')
            adapter.evaluate.return_value={'success':False,'error':'archive missing'}
            report=steam_tools.ensure_plugins(home,adapter,versions,sleep=lambda s:None)
            self.assertIn('archive missing',report['lsfg-vk'])

    def test_launch_options_may_start_with_a_dash(self):
        with patch.object(steam_tools,'add',return_value={}) as add,patch('builtins.print'):
            self.assertEqual(steam_tools.main(['add','/g/a.exe','--options','-windowed']),0)
        self.assertEqual(add.call_args.args[2],'-windowed')

    def test_installed_plugin_layout_can_reach_steam(self):
        root=Path(steam_tools.__file__).resolve().parent
        with tempfile.TemporaryDirectory() as d:
            plugin=Path(d);(plugin/'runtime').mkdir();(plugin/'vendor').mkdir()
            for name in ('steam_tools.py','updates.py'):(plugin/'runtime'/name).write_bytes((root/name).read_bytes())
            (plugin/'runtime_paths.py').write_bytes((root/'decky/runtime_paths.py').read_bytes())
            code='import sys;sys.path.insert(0,sys.argv[1]);import steam_tools;print(type(steam_tools._adapter()).__name__)'
            done=subprocess.run([sys.executable,'-I','-B','-c',code,str(plugin/'runtime')],capture_output=True,text=True,timeout=60,cwd=d)
        self.assertEqual(done.stdout.strip(),'DeckyAdapter',done.stderr)

    def test_without_decky_loader_nothing_is_attempted(self):
        with tempfile.TemporaryDirectory() as d,self.assertRaises(RuntimeError):
            steam_tools.ensure_plugins(Path(d),Mock(),{})


if __name__=='__main__':unittest.main()
