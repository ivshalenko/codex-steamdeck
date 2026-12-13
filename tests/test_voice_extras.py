import importlib.util
from pathlib import Path
from types import SimpleNamespace
import tempfile,unittest
spec=importlib.util.spec_from_file_location('voice_extras_tested',Path(__file__).resolve().parents[1]/'voice_extras.py')
extras=importlib.util.module_from_spec(spec);spec.loader.exec_module(extras)

TITLES=['Hollow Knight: Silksong','ELDEN RING','Portal 2','Portal','Control','Stardew Valley','Cyberpunk 2077',
 'Vampire Survivors','The Witcher 3: Wild Hunt - Complete Edition',"Baldur's Gate 3",'Half-Life 2','Balatro',
 'Factorio','Subnautica','Hades','Inside','Doom','It Takes Two','Terraria','Transistor','Bastion','Rust','Prey']

class GameNameTests(unittest.TestCase):
 def test_russian_spoken_forms(self):
  for said,written in {
   'силксонг':'Silksong','запусти элден ринг':'запусти ELDEN RING','Элден Ринг, пожалуйста.':'ELDEN RING, пожалуйста.',
   'элденринг':'ELDEN RING','и элден ринг':'и ELDEN RING','холлоу найт силксонг':'Hollow Knight: Silksong',
   'холлоу найт':'Hollow Knight','стардью вэлли':'Stardew Valley','сайберпанк 2077':'Cyberpunk 2077',
   'вампайр сурвайворс':'Vampire Survivors','витчер три':'Witcher 3','балдурс гейт три':"Baldur's Gate 3",
   'халф лайф два':'Half-Life 2','балатро':'Balatro','сабнавтика':'Subnautica','сабнафтика':'Subnautica','террария':'Terraria',
   'портал 2':'Portal 2','открой силк сонг':'открой Silksong'}.items():
   with self.subTest(said=said):self.assertEqual(extras.correct_game_names(said,TITLES),written)
 def test_ordinary_russian_is_never_rewritten(self):
  for text in ('открой портал в другой мир','всё под контролем и контроль версий','портала порталы порталом',
    'портал два раза мигнул','много дум и мыслей','транзистор перегрелся, а бастион пал','старая фактория',
    'звонок в ринг и холодная ночь','проверь раст и прей','инсайд про игру','это займёт два часа',
    'сделай резервную копию файлов, потом покажи результат','элден, ринг','три мушкетёра и пять вещей'):
   with self.subTest(text=text):self.assertEqual(extras.correct_game_names(text,TITLES),text)
 def test_english_is_conservative(self):
  for text in ('I lost control of the portal inside the doom','it takes two hours to get there','rust never sleeps'):
   self.assertEqual(extras.correct_game_names(text,TITLES),text)
  self.assertEqual(extras.correct_game_names('start elden ring and silk song',TITLES),'start ELDEN RING and Silksong')
 def test_empty(self):
  self.assertEqual(extras.correct_game_names('',TITLES),'')
  self.assertEqual(extras.correct_game_names('силксонг',[]),'силксонг')

class LibraryTests(unittest.TestCase):
 def test_manifests_extra_library_and_shortcuts(self):
  with tempfile.TemporaryDirectory() as directory:
   home=Path(directory);apps=home/'.local/share/Steam/steamapps';apps.mkdir(parents=True);card=home/'card'
   (card/'steamapps').mkdir(parents=True)
   (apps/'libraryfolders.vdf').write_text('"libraryfolders"\n{\n "1"\n {\n  "path"  "%s"\n }\n}\n'%card)
   manifest=lambda folder,number,name,played:(folder/f'appmanifest_{number}.acf').write_text(f'"AppState"\n{{\n "name" "{name}"\n "LastPlayed" "{played}"\n}}\n')
   manifest(apps,1,'ELDEN RING™',5);manifest(apps,2,'Proton 9.0',99);manifest(card/'steamapps',3,'Balatro',10)
   config=home/'.local/share/Steam/userdata/7/config';config.mkdir(parents=True)
   (config/'shortcuts.vdf').write_bytes(b'\x00shortcuts\x00\x000\x00\x01AppName\x00Celeste\x00\x08\x00\x001\x00\x01appname\x00Deck AI\x00\x08\x08\x08')
   self.assertEqual(extras.game_titles(home),['Balatro','ELDEN RING','Celeste'])
   self.assertEqual(extras.game_titles(home/'absent'),[])
 def test_prompt_keeps_base_and_whole_names_within_limit(self):
  prompt=extras.whisper_prompt(TITLES,'Steam Deck, Codex.',80)
  self.assertTrue(prompt.startswith('Steam Deck, Codex, Hollow Knight: Silksong'))
  self.assertLessEqual(len(prompt),80);self.assertTrue(prompt.endswith('.'))

class CommandTests(unittest.TestCase):
 def test_whole_dictation(self):
  for text,command in {'отправь':'send','Отправь.':'send','Сотри!':'clear','повтори':'repeat','Send.':'send','clear':'clear','repeat':'repeat'}.items():
   self.assertEqual(extras.interpret(text),('',command))
  for text in ('повтори вопрос','сотри файл','отправь ему письмо','clear the cache',''):
   self.assertEqual(extras.interpret(text),(text,None))
 def test_trailing_send(self):
  self.assertEqual(extras.interpret('привет как дела отправь'),('привет как дела','send'))
  self.assertEqual(extras.interpret('Готово, отправь.'),('Готово','send'))
  self.assertEqual(extras.interpret('Looks good. Send.'),('Looks good.','send'))
  self.assertEqual(extras.interpret('looks good send message'),('looks good','send'))
  for text in ('собери отчёт и отправь','пока не отправь','what does this function send','please send'):
   self.assertEqual(extras.interpret(text),(text,None))

class NoiseAndErrorRateTests(unittest.TestCase):
 def test_filter_off_by_default_and_checked(self):
  listing=' TSC highpass          A->A       High-pass.\n TS afftdn            A->A       Denoise.\n'
  run=lambda *a,**k:SimpleNamespace(returncode=0,stdout=listing)
  self.assertEqual(extras.noise_filter_args(run=run),[])
  self.assertEqual(extras.noise_filter_args(True,run=run),['-af',extras.NOISE_FILTER])
  self.assertEqual(extras.noise_filter_args(True,run=lambda *a,**k:SimpleNamespace(returncode=0,stdout='')),[])
  self.assertEqual(extras.noise_filter_args(True,ffmpeg='/nonexistent/ffmpeg'),[])
 def test_word_errors(self):
  self.assertEqual(extras.word_errors('Всё хорошо, спасибо!','все хорошо спасибо'),(0,3))
  self.assertEqual(extras.word_errors('a b c','a x c d'),(2,3))

if __name__=='__main__':unittest.main()
