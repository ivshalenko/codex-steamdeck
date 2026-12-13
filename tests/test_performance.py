import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import performance as perf


class FakeSteam:
    def __init__(self, options='', shortcut=False, fail=False):
        self.options, self.shortcut, self.fail, self.writes = options, shortcut, fail, []

    def read(self, appid):
        return {'options': self.options, 'shortcut': self.shortcut, 'title': 'Test game'}

    def write(self, appid, expected, options, shortcut):
        if self.fail:
            raise RuntimeError('boom')
        assert expected == self.options
        self.options = options
        self.writes.append(options)


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / 'home dir'
        self.home.mkdir()

    def apply(self, steam, profile='battery', **more):
        return perf.apply_profile(42, profile, home=self.home, steam=steam, which=lambda _: '/usr/bin/mangohud', **more)


class ProfileTests(Case):
    def test_apply_switch_and_undo_restore_original(self):
        steam = FakeSteam('PROTON_LOG=1 ~/lsfg %command% -novid')
        first = self.apply(steam)
        conf = perf.config_path(42, self.home)
        self.assertIn('fps_limit=30\n', conf.read_text())
        self.assertIn("MANGOHUD_CONFIGFILE='%s' PROTON_LOG=1 ~/lsfg mangohud %%command%% -novid" % conf, steam.options)
        second = self.apply(steam, 'smooth')
        self.assertEqual(len(steam.writes), 1)
        self.assertIn('fps_limit=60\n', conf.read_text())
        self.assertEqual(second['previous_launch_options'], first['previous_launch_options'])
        result = perf.undo(42, home=self.home, steam=steam)
        self.assertEqual(steam.options, 'PROTON_LOG=1 ~/lsfg %command% -novid')
        self.assertTrue(result['launch_options_written'])
        self.assertFalse(conf.exists())
        with self.assertRaises(ValueError):
            perf.undo(42, home=self.home, steam=steam)

    def test_failed_write_leaves_nothing(self):
        with self.assertRaises(RuntimeError):
            self.apply(FakeSteam(fail=True))
        self.assertFalse(perf.config_path(42, self.home).exists())
        self.assertIsNone(perf.status(42, self.home)['games'].get('42'))

    def test_undo_respects_later_user_edits(self):
        steam = FakeSteam('-novid')
        self.apply(steam)
        ours = steam.options
        steam.options = ours + ' -windowed'
        with self.assertRaises(RuntimeError):
            perf.undo(42, home=self.home, steam=steam)
        self.assertEqual(steam.options, ours + ' -windowed')
        steam.options = '-mine'  # the user removed our part entirely
        perf.undo(42, home=self.home, steam=steam)
        self.assertEqual(steam.options, '-mine')

    def test_launch_option_composition(self):
        build = lambda text: perf.build_launch_options(text, '/c/1.conf')
        self.assertEqual(build(''), 'MANGOHUD_CONFIGFILE=/c/1.conf mangohud %command%')
        self.assertEqual(build('-novid'), 'MANGOHUD_CONFIGFILE=/c/1.conf mangohud %command% -novid')
        self.assertEqual(build('mangohud %command%').count('mangohud '), 1)
        self.assertEqual(build(build('-x')), build('-x'))
        for bad in ('gamescope -f -- %command%', 'MANGOHUD_CONFIG=fps %command%', 'a; %command%',
                    '%command% %command%', 'x\ny'):
            with self.assertRaises(ValueError):
                build(bad)

    def test_manual_mode_does_not_touch_steam(self):
        with mock.patch.object(perf.Steam, '_evaluate', side_effect=AssertionError):
            result = perf.apply_profile(42, 'balance', home=self.home, current='-a')
            self.assertFalse(result['launch_options_written'])
            self.assertEqual(perf.undo(42, home=self.home)['restored_launch_options'], '-a')

    def test_steam_passes_values_as_json_and_verifies(self):
        hostile = '"); SteamClient.quit(); (" '

        class Adapter:
            options = hostile
            scripts = []

            def evaluate(self, script, timeout=0):
                self.scripts.append(script)
                if 'RegisterForAppDetails' in script:
                    return {'options': self.options, 'shortcut': True}
                self.options = 'new'
                return True

        adapter = Adapter()
        perf.Steam(adapter, sleep=lambda _: None).write(42, hostile, 'new', True)
        written = next(s for s in adapter.scripts if 'SetShortcutLaunchOptions' in s)
        self.assertIn(json.dumps({'appid': 42, 'options': 'new', 'shortcut': True}), written)
        with self.assertRaises(RuntimeError):
            perf.Steam(adapter).write(42, 'stale', 'other', False)


HEADER = 'os,cpu,gpu,ram,kernel,driver,cpuscheduler\nSteamOS,APU,VanGogh,16,6.5,mesa,schedutil\n'
COLUMNS = 'fps,frametime,cpu_load,cpu_power,gpu_load,gpu_power,elapsed\n'


def log(path, times, scale=1, step=None, power=10):
    elapsed, lines = 0, []
    for ms in times:
        elapsed += int((step or ms) * 1e6)
        lines.append('%f,%f,50,0,90,%s,%d' % (1000 / ms, ms * scale, power, elapsed))
    path.write_text(HEADER + COLUMNS + '\n'.join(lines) + '\n5,')  # truncated last row
    return path


class LogTests(Case):
    def test_statistics_and_generated_frames(self):
        path = log(self.home / 'a.csv', [20] * 990 + [100] * 10)
        stats = perf.analyze(path)
        self.assertEqual((stats['frames'], stats['per_frame']), (1000, True))
        self.assertEqual(stats['logged_fps'], round(1000 / 20.8, 2))
        self.assertEqual(stats['low_1_percent_fps'], 10)
        self.assertEqual(stats['power'], {'battery_power_w': None, 'cpu_power_w': None, 'gpu_power_w': 10})
        self.assertIsNone(stats['frame_generation']['real_fps'])
        self.assertFalse(stats['frame_generation']['distinguishable'])
        off = perf.analyze(path, 'off')['frame_generation']
        self.assertEqual((off['real_fps'], off['generated_fps']), (stats['logged_fps'], 0))

    def test_microseconds_samples_and_comparison(self):
        old = self.home / 'before'
        old.mkdir()
        log(old / 'game_1.csv', [40] * 50, scale=1000, step=500, power=12)
        (old / 'game_1_summary.csv').write_text('ignored')
        new = log(self.home / 'b.csv', [20] * 50, power=9)
        result = perf.compare(old, new)
        self.assertFalse(result['before']['per_frame'])
        self.assertEqual(result['before']['frametime_ms'], 40)
        self.assertEqual(result['change']['logged_fps']['percent'], 100)
        self.assertEqual(result['change']['gpu_power_w']['delta'], -3)
        self.assertTrue(any('interval' in w for w in result['warnings']))

    def test_rejects_non_logs(self):
        path = self.home / 'x.csv'
        path.write_text('a,b\n1,2\n')
        with self.assertRaises(ValueError):
            perf.analyze(path)


class BatteryTests(Case):
    def supply(self, name, **files):
        folder = self.home / name
        folder.mkdir()
        for key, value in files.items():
            (folder / key).write_text(str(value) + '\n')

    def test_charge_based_estimate_ignores_controller_battery(self):
        self.supply('AAA', type='Battery', scope='Device', capacity=5)
        self.supply('BAT1', type='Battery', status='Discharging', capacity=50,
                    charge_now=2000000, voltage_now=8000000, current_now=-1000000)
        result = perf.battery(self.home)
        self.assertEqual((result['power_w'], result['energy_wh'], result['minutes_left']), (8, 16, 120))

    def test_energy_based_charging_and_missing(self):
        self.assertFalse(perf.battery(self.home)['available'])
        self.supply('BAT0', type='Battery', status='Charging', energy_now=10000000,
                    energy_full=40000000, power_now=15000000)
        result = perf.battery(self.home, samples=2, sleep=lambda _: None)
        self.assertEqual((result['minutes_left'], result['minutes_to_full']), (None, 120))


class SharingTests(Case):
    def test_round_trip_contains_no_commands(self):
        self.apply(FakeSteam('SECRET=1 %command%'), fps=45)
        shared = self.home / 'share.json'
        self.assertEqual(perf.export_profiles(shared, self.home)['profiles'], 1)
        for secret in ('SECRET', 'MANGOHUD', str(self.home)):
            self.assertNotIn(secret, shared.read_text())
        other = self.home / 'other'
        result = perf.import_profiles(shared, other, {'42': '77'})
        self.assertFalse(result['applied'])
        applied = perf.apply_profile(77, 'battery', home=other, current='')
        self.assertEqual(applied['settings']['fps_limit'], 45)

    def test_strict_import(self):
        good = {'appid': 1, 'game': 'g', 'profile': 'battery',
                'settings': {'fps_limit': 30, 'fps_limit_method': 'early', 'hud': True}}
        document = lambda *entries: json.dumps({'format': perf.FORMAT, 'version': 1, 'profiles': list(entries)})
        settings = lambda **change: dict(good, settings=dict(good['settings'], **change))
        bad = [
            document(dict(good, launch_options='rm -rf ~ %command%')),
            document(settings(exec='x')),
            document(settings(fps_limit='30; reboot')),
            document(settings(fps_limit=True)),
            document(settings(fps_limit_method='early\nexec=sh')),
            document(dict(good, profile='../x')),
            document(dict(good, appid='1')),
            document(dict(good, game='a\nb')),
            document(good, good),
            document(good).replace('"hud": true', '"hud": true, "hud": true'),
            '[' * 100000,
            'x' * (perf.MAX_IMPORT + 1),
        ]
        path = self.home / 'in.json'
        for text in bad:
            path.write_text(text)
            with self.assertRaises(ValueError, msg=text[:120]):
                perf.import_profiles(path, self.home)
        self.assertEqual(perf.status(home=self.home), {'games': {}})
        path.write_text(document(good))
        self.assertEqual(len(perf.import_profiles(path, self.home)['imported']), 1)


class CliTests(Case):
    def run_cli(self, *argv):
        output = io.StringIO()
        with mock.patch.object(Path, 'home', return_value=self.home), contextlib.redirect_stdout(output):
            code = perf.main(list(argv))
        return code, json.loads(output.getvalue())

    def test_json_output(self):
        code, result = self.run_cli('apply', '42', '--profile', 'battery', '--manual', '--current', '-novid')
        self.assertEqual(code, 0)
        self.assertTrue(result['launch_options'].endswith('mangohud %command% -novid'))
        self.assertEqual(self.run_cli('logs', '42')[1]['logs'], [])
        self.assertEqual(self.run_cli('undo', '42')[0], 0)
        code, result = self.run_cli('undo', '42')
        self.assertEqual(code, 1)
        self.assertIn('error', result)


if __name__ == '__main__':
    unittest.main()
