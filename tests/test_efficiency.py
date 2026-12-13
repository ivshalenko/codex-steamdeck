"""The panel polls every few seconds: cheaper paths must give the same answers."""
import os,sys,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'decky')]
import bridge
import chat_media


class EfficiencyTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.home=Path(folder.name)
        for name,value in (('ROOT',self.home),('STEAM',self.home/'userdata'),('STATE',self.home/'state'),('remote_host',''),
                           ('outbox',[]),('history_caches',{}),('history_cache_times',{}),('ssh_file_cache',{})):
            patcher=patch.object(bridge,name,value);patcher.start();self.addCleanup(patcher.stop)

    def test_ssh_hosts_follow_edited_and_removed_config(self):
        config=self.home/'.ssh/config';config.parent.mkdir();config.write_text('Host one *.lan\n')
        self.assertEqual(bridge.ssh_hosts(),['one'])
        with patch.object(Path,'read_text',side_effect=AssertionError('unchanged file was read again')):
            self.assertEqual(bridge.ssh_hosts(),['one'])
        config.write_text('Host one two\n');self.assertEqual(bridge.ssh_hosts(),['one','two'])
        config.unlink();self.assertEqual(bridge.ssh_hosts(),[])

    def test_media_scans_keep_their_filters(self):
        def make(relative,size=200):
            path=self.home/'userdata'/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'x'*size);return path
        shot=make('1/760/remote/10/screenshots/a.JPG')
        make('1/760/remote/10/screenshots/thumbnails/a.jpg');make('1/760/remote/10/screenshots/note.txt')
        video=make('1/gamerecordings/clips/c/video/bg/session.mpd',1)
        make('1/gamerecordings/clips/c/video/bg/chunk-00001.m4s');make('1/gamerecordings/clips/short.mp4',1)
        os.symlink(video.parent,self.home/'userdata/1/gamerecordings/linked')
        self.assertEqual([(x['path'],x['name']) for x in bridge.list_screenshots()],[(str(shot),'a')])
        self.assertEqual(bridge.list_screenshots(shot.parent),bridge.list_screenshots())
        self.assertEqual(bridge.list_screenshots(self.home/'missing'),[])
        self.assertEqual([(x['path'],x['name']) for x in bridge.list_videos()],[(str(video),'video · bg')])

    def test_history_cache_keeps_only_recent_chats(self):
        for number in range(20):bridge.remember_history(('',str(number)),{'turns':[]},number)
        bridge.remember_history(('','14'),{'turns':[]},99)
        bridge.remember_history(('','new'),{'turns':[]},100)
        self.assertEqual(len(bridge.history_caches),bridge.HISTORY_CACHE_CHATS)
        self.assertIn(('','14'),bridge.history_caches);self.assertNotIn(('','15'),bridge.history_caches)

    def test_recovery_does_not_rewrite_an_unchanged_outbox(self):
        bridge.remote_host='box'
        with patch.object(bridge,'bridge',Mock(connected=True)):
            bridge.recover_outbox()
            path=bridge.STATE/'decky-outbox.json';first=path.stat().st_ino
            bridge.recover_outbox();self.assertEqual(path.stat().st_ino,first)
            bridge.outbox.append({'id':'j','host':'box','status':'recovering','threadId':'t'})
            bridge.bridge.request.side_effect=RuntimeError('offline')
            bridge.recover_outbox();self.assertIn('"status": "error"',path.read_text())

    def test_models_are_released_while_codex_is_unreachable(self):
        stop=threading.Event();release=Mock()
        def unreachable():stop.set();raise RuntimeError('offline')
        with patch.object(bridge,'stopping',stop),patch.object(bridge,'provider','codex'),patch.object(bridge,'retry_at',0.0),\
             patch.object(bridge,'connected',unreachable),patch.object(bridge,'release_idle_models',release):
            bridge.pump()
        release.assert_called_once_with()

    def test_image_links_are_classified_as_before(self):
        self.assertEqual(chat_media.display_text('a [p](https://x.test/i.PNG?s=1) [g](https://x.test/page) b'),
                         'a  [g](https://x.test/page) b')


if __name__=='__main__':unittest.main()
