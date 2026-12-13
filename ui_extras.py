"""App-local multilingual input; never injects keys into other applications."""
import json
import weakref
import ast
import re
import threading
from decky.runtime_paths import resolve_state_dir
from pathlib import Path
from gi.repository import Gtk, Gdk, GLib

STATE=resolve_state_dir()/'language'
EN={
'Физическая клавиатура в Gaming Mode':'Physical keyboard in Gaming Mode',
'Проверка настроек клавиатуры…':'Checking keyboard settings…',
'Сохранено. Для применения выйдите в Desktop Mode и вернитесь в Gaming Mode. Сначала сохраните игру.':'Saved. Switch to Desktop Mode, then return to Gaming Mode to apply. Save your game first.',
'EN/RU работают. Переключение: Alt+Shift.':'EN/RU are active. Switch with Alt+Shift.',
'EN/RU включатся при следующем входе в Gaming Mode.':'EN/RU will apply the next time you enter Gaming Mode.',
'Раскладка SteamOS':'SteamOS keyboard layout',
'Вернуть раскладку SteamOS':'Restore SteamOS layout',
'Включить EN/RU':'Enable EN/RU',
'Без рассуждений':'No reasoning','Минимальная':'Minimal','Низкая · быстрее':'Low · faster','Средняя · баланс':'Medium · balanced','Очень высокая':'Very high','Максимальная':'Maximum',
'Модель':'Model','Чаты':'Chats','В работе':'Working','Готов':'Ready','Не удалось сохранить черновик на диск.':'Could not save your draft.',
'Личный помощник':'Personal assistant','Готов к работе':'Ready','Светлая':'Light','Тёмная':'Dark','Клавиатура':'Keyboard',
'Новый чат':'New chat','Найти чат':'Search chats','СОХРАНЁННЫЕ ЧАТЫ':'SAVED CHATS','Ещё чаты':'More chats','Модель для новых сообщений':'Model for new messages',
'Глубина обработки':'Reasoning effort','Скорость':'Speed','Текущий разговор':'Current conversation','Подключаюсь к вашему диалогу…':'Connecting to your conversation…',
'Остановить':'Stop','Подключиться':'Connect','Что сделаем сегодня? Напишите или продиктуйте…':'What shall we do? Type or dictate…','Говорить':'Dictate','Закончить':'Finish',
'Отправить':'Send','Распознавание на устройстве':'On-device speech recognition','Проверьте текст перед отправкой':'Review your text before sending','Очистить':'Clear',
'Загружаю историю разговора…':'Loading conversation history…','Открываю чат…':'Opening chat…','Deck AI работает…':'Deck AI is working…',
'Продолжите разговор голосом или текстом':'Continue by voice or text','Выполняю действие на устройстве…':'Working on your device…','Сохраняю изменения…':'Saving changes…',
'Не удалось подключиться. Нажмите «Подключиться».':'Could not connect. Press Connect.','Черновик сохранён. Нажмите «Подключиться».':'Draft saved. Press Connect.',
'Распознаю…':'Transcribing…','Подготовка микрофона…':'Preparing microphone…','● Слушаю · нажмите «Закончить»':'● Listening · press Finish',
'Проверьте текст и нажмите «Отправить»':'Review your text and press Send','Речь не распознана. Попробуйте ещё раз.':'No speech recognized. Try again.',
'Сообщение уже отправляется…':'Message is already being sent…','Сначала закончите запись.':'Finish recording first.',
'Сначала подключитесь к Codex. Черновик сохранён.':'Connect to Codex first. Your draft is saved.','Отправляю…':'Sending…',
'Обычная':'Standard','Низкая':'Low','Средняя':'Medium','Высокая':'High','Повторить':'Retry','Вставить':'Paste','Пробел':'Space','Скрыть':'Hide',
'Скрыть окно':'Hide window','Свернуть':'Minimize','Завершить приложение':'Quit application',
'Аккаунт':'Account','Аккаунт: проверка…':'Account: checking…','Вход не выполнен':'Not signed in','Войти или сменить аккаунт':'Sign in or switch account','Выйти из аккаунта':'Sign out','Войти через ChatGPT':'Sign in with ChatGPT','Страница входа открыта в браузере.':'The sign-in page opened in your browser.','Вы вышли из аккаунта Codex.':'You signed out of Codex.','Не удалось открыть браузер.':'Could not open the browser.',
'Подключить ИИ-провайдера или устройство':'Connect an AI provider or device','Подключить Codex на другом компьютере':'Connect Codex on another computer','Подключить Claude Pro / Max':'Connect Claude Pro / Max','Подключить DeepSeek через OpenRouter':'Connect DeepSeek via OpenRouter',
'Подключить DeepSeek через TokenHarbor':'Connect DeepSeek via TokenHarbor','DeepSeek · TokenHarbor':'DeepSeek · TokenHarbor','Настроить TokenHarbor':'Set up TokenHarbor',
'Источник моделей':'Model provider','Выбрать ИИ-провайдера':'Choose AI provider','Codex · ChatGPT':'Codex · ChatGPT','Claude · Pro / Max':'Claude · Pro / Max','DeepSeek · OpenRouter':'DeepSeek · OpenRouter','Настроить DeepSeek / OpenRouter':'Set up DeepSeek / OpenRouter','Войти в Claude Code':'Sign in to Claude Code','Отправляю запрос…':'Sending request…','Ответ Claude готов':'Claude replied','Ответ DeepSeek готов':'DeepSeek replied',
'УСТРОЙСТВО CODEX':'CODEX DEVICE','Этот Steam Deck · локальные чаты':'This Steam Deck · local chats','Подключить компьютер':'Connect a computer','Список Mac и Windows берётся из SSH-конфигурации Steam Deck.':'Mac and Windows devices are listed from the Steam Deck SSH configuration.','Выберите компьютер из SSH-конфигурации. На нём нужен Codex с активным входом.':'Choose a computer from SSH configuration. Codex must be installed and signed in there.','Других устройств пока нет. Добавьте SSH-хост кнопкой «Подключить компьютер».':'No other devices yet. Add an SSH host with “Connect a computer”.','Подключить удалённый Codex':'Connect remote Codex','Добавьте устройство или выберите готовый SSH-алиас.':'Add a device or choose an existing SSH alias.','Имя в Codex':'Codex device name','например, macbook':'for example, macbook','Адрес компьютера':'Computer address','IP или имя в сети':'IP address or network name','Пользователь SSH':'SSH user','учётная запись Mac/Windows':'Mac/Windows account','Путь к SSH-ключу':'SSH key path','Для нового подключения укажите адрес и пользователя. На втором компьютере включите SSH и разрешите вход по вашему публичному ключу; Codex CLI должен быть установлен и авторизован.':'For a new connection, enter the address and user. Enable SSH on the other computer and authorize your public key; Codex CLI must be installed and signed in.','Отмена':'Cancel','Подключить':'Connect','Проверьте адрес и имя пользователя SSH.':'Check the SSH address and username.','Укажите короткое имя устройства латиницей.':'Enter a short device name using Latin characters.','Проверьте путь к SSH-ключу.':'Check the SSH key path.','Обновить список SSH-устройств из ~/.ssh/config':'Refresh SSH devices from ~/.ssh/config',
}
EN.update({'Цветовая тема':'Colour theme','Графит':'Graphite','Фиалка':'Violet','Лес':'Forest','Янтарь':'Amber','Роза':'Rose','Свой облачный ИИ':'Your own cloud AI'})
EN.update({'Язык и голос': 'Language and voice', 'Язык программы и диктовки': 'Application and dictation language', 'Голос для чтения ответов': 'Voice for reading replies', 'Модель распознавания': 'Speech recognition model', 'Подготовить и применить': 'Prepare and apply', 'Закрыть': 'Close', 'Без озвучки': 'No read-aloud', 'Обновить каталог нейроголосов': 'Refresh neural voice catalog', 'Читать новые ответы вслух': 'Read new replies aloud', 'Проверить голос': 'Test voice', 'Остановить озвучку': 'Stop read-aloud', 'Готово к выбору языка': 'Ready to choose a language', 'Установлена': 'Installed', 'Требуется загрузка': 'Download required', 'Язык выбран. Нажмите «Подготовить и применить».': 'Language selected. Click Prepare and apply.', 'Каталог недоступен. Системные и ранее загруженные голоса остаются доступны.': 'Catalog unavailable. System and previously downloaded voices remain available.', 'Выберите поддерживаемый язык из списка': 'Choose a supported language from the list', 'Подготовка отменена': 'Preparation cancelled', 'Язык и голос готовы': 'Language and voice are ready', 'Терминал': 'Terminal', 'Войти через терминал': 'Sign in using terminal', 'Быстрая пунктуация': 'Fast punctuation', 'Автоодобрять разрешения': 'Approve permission requests automatically', 'Точное распознавание речи (медленнее)': 'Accurate speech recognition (slower)', 'Вниз ↓': 'Down ↓', 'Разрешить': 'Allow', 'Отклонить': 'Decline', 'Ответить': 'Answer', 'Изменить': 'Edit', 'Отменить': 'Cancel', 'Отправить сейчас': 'Send now', 'Продолжить вход': 'Continue sign-in', 'Русский и английский встроены. Другие переводы готовятся выбранной моделью один раз и сохраняются на устройстве. Для перевода передаются статические надписи интерфейса.': 'Russian and English are built in. Other translations are prepared once by the selected model and saved on this device. Only static interface labels are provided for translation.', 'При подготовке загрузится только выбранный голос и недостающая модель распознавания. Общая модель Whisper используется для 99 языков. Нейроголоса доступны не для всех языков.': 'Preparation downloads the selected voice and any missing recognition model. A shared Whisper model supports 99 languages. Neural voices are not available for every language.', 'Выберите язык или введите его код: ru, en, de, fr, ja…': 'Choose a language or enter its code: ru, en, de, fr, ja…'})

EN.update({'Копировать': 'Copy', 'Копировать ответ': 'Copy reply', 'Текст скопирован': 'Text copied', 'Не удалось скопировать текст': 'Could not copy text', 'Код': 'Code', 'Команда': 'Command', 'Готовый текст': 'Ready-to-copy text', 'Текст': 'Text', 'Язык интерфейса': 'Interface language', 'Язык распознавания речи': 'Speech recognition language'})

EN.update({'Поиск по названию или коду': 'Search by name or code', 'В начало списка': 'Start of list', 'На страницу вверх': 'Page up', 'На страницу вниз': 'Page down', 'В конец списка': 'End of list', 'Ничего не найдено': 'No matches', 'Нажмите один раз, затем листайте список или используйте поиск': 'Click once, then scroll the list or use search'})

EN.update({'Claude Code · свой доступ':'Claude Code · your access','Настроить Claude Code':'Set up Claude Code','Подключить Claude Code':'Connect Claude Code','Войти через Anthropic Console (API)':'Sign in with Anthropic Console (API)'})

EN.update({'ВЫ':'YOU','ИИ-помощник':'AI assistant','Модель и режим':'Model and mode','обычная':'standard','авто':'auto','Очередь':'Queue','Fast · приоритет':'Fast · priority'})
EN['Нет ожидающих сообщений']='No pending messages'

EN['Только что']='Just now'

EN.update({'Обновления Deck AI':'Deck AI updates','Проверка обновлений недоступна':'Update checks are unavailable','Доступно обновление Deck AI':'Deck AI update available','Deck AI обновляется. Черновик сохранён.':'Deck AI is updating. Your draft is saved.'})

EN.update({
'Добро пожаловать в Deck AI':'Welcome to Deck AI','Вход в ИИ-сервис':'Sign in to an AI service','Выберите сервис. Вход откроется в браузере.':'Choose a service. Sign-in opens in your browser.',
'Другой облачный ИИ (по ключу)':'Another cloud AI (API key)','Пропустить':'Skip','Готово':'Done','Сменить аккаунт':'Switch account','Ввести ключ':'Enter a key','Отменить вход':'Cancel sign-in',
'Код со страницы входа':'Code from the sign-in page','Отправить код':'Send code','Открыть страницу входа':'Open the sign-in page','Копировать ссылку':'Copy link','Код входа':'Sign-in code',
'Проверяю вход…':'Checking your sign-in…','Открываю вход…':'Opening sign-in…','Не удалось проверить вход.':'Could not check sign-in.','Войти через браузер':'Sign in with the browser',
'Codex на другом компьютере: вход выполняется для него.':'Codex on another computer: the sign-in applies to that computer.','Войти в аккаунт':'Sign in',
'Войти в ИИ-сервис через браузер…':'Sign in to an AI service in the browser…','Обновить список устройств из SSH-конфигурации':'Refresh devices from SSH configuration','Обновить список моделей':'Refresh model list',
'Claude Code не установлен. Нажмите «Настроить Claude Code».':'Claude Code is not installed. Press “Set up Claude Code”.',
'Подтверждать всё, включая удаление и форматирование':'Approve everything, including deleting and formatting','Режим только чтения: отправка, подтверждения и правки отключены.':'Read-only mode: sending, approvals and edits are disabled.','Подтверждение всего включено':'Approve everything is on','«Подтверждать всё» включено по умолчанию: агент без вопросов может удалять игры, файлы и сохранения и форматировать накопители. Вернуть удалённое нельзя. Выключить можно в меню.':'“Approve everything” is on by default: the agent can delete games, files and saves and format drives without asking. What is deleted cannot be recovered. You can turn it off in the menu.','Подтверждать всё без вопросов?':'Approve everything without asking?',
'Агент сможет удалять игры и файлы и форматировать накопители без вопросов. Сохранения можно потерять безвозвратно.':'The agent will be able to delete games and files and format drives without asking. Saves can be lost for good.',
'Срок автоодобрения':'Auto-approve time limit','Без ограничения':'No limit','30 минут':'30 minutes','1 час':'1 hour','4 часа':'4 hours'})

class Translator:
    def __init__(self):
        self.language=STATE.read_text().strip() if STATE.exists() else 'en'
        self.widgets=weakref.WeakSet()
        self.bindings=weakref.WeakKeyDictionary()
        self.catalog={}
        self._sources=None
        self.load_catalog()

    def load_catalog(self):
        self.catalog={}
        if self.language not in ('ru','en') and re.fullmatch(r'[a-z]{2,3}',self.language):
            try:
                data=json.loads((STATE.parent/'translations'/(self.language+'.json')).read_text())
                if isinstance(data,dict):self.catalog={k:v for k,v in data.items() if isinstance(k,str) and isinstance(v,str)}
            except (OSError,ValueError):pass

    def source_strings(self):
        if self._sources is None:
            values=set(EN)
            for name in ('app.py','ui_extras.py','language_settings.py'):
                path=Path(__file__).parent/name
                if not path.exists():continue
                tree=ast.parse(path.read_text())
                values.update(node.value for node in ast.walk(tree) if isinstance(node,ast.Constant) and isinstance(node.value,str) and re.search('[А-Яа-яЁё]',node.value) and 1<len(node.value)<1400)
            self._sources=sorted(values)
        return self._sources

    def text(self,value):
        if self.language=='ru':return value
        return self.catalog.get(value,EN.get(value,value))

    def bind_tree(self,widget):
        reverse={value:key for key,value in EN.items()}
        reverse.update({value:key for key,value in self.catalog.items()})
        sources=set(self.source_strings())
        def bind(item):
            if item not in self.widgets:
                candidates=[]
                if isinstance(item,Gtk.Window) and item.get_title():candidates.append(('title',item.get_title()))
                if isinstance(item,Gtk.Entry) and item.get_placeholder_text():candidates.append(('placeholder-text',item.get_placeholder_text()))
                if isinstance(item,Gtk.Label) and not item.get_selectable():
                    candidates.append(('label',item.get_text()))
                tooltip=item.get_tooltip_text()
                if tooltip:candidates.append(('tooltip-text',tooltip))
                stored=self.bindings.setdefault(item,{})
                for prop,value in candidates:
                    source=reverse.get(value,value)
                    if prop not in stored and source in sources:stored[prop]=source
                for prop,source in stored.items():item.set_property(prop,self.text(source))
            if isinstance(item,Gtk.Container):
                for child in item.get_children():bind(child)
        bind(widget)

    def watch_dialog(self,dialog):
        dialog.connect('map',lambda widget:self.bind_tree(widget))

    def set_language(self,code):
        if not re.fullmatch(r'[a-z]{2,3}',code):raise ValueError('Invalid language code')
        self.language=code
        self.load_catalog()
        STATE.parent.mkdir(parents=True,exist_ok=True)
        STATE.write_text(self.language)
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL if code in ('ar','he','fa','ur') else Gtk.TextDirection.LTR)
        for widget in list(self.widgets):widget.refresh_translation()
        for widget,properties in list(self.bindings.items()):
            for prop,source in properties.items():widget.set_property(prop,self.text(source))
translator=Translator()
class UILabel(Gtk.Label):
    def __init__(self,label=None,**kwargs):
        super().__init__(**kwargs)
        translator.widgets.add(self)
        self.source=label or ''
        self.refresh_translation()
    def set_text(self,text):
        self.source=text
        Gtk.Label.set_text(self,translator.text(text))
    def refresh_translation(self):Gtk.Label.set_text(self,translator.text(self.source))

LAYOUTS={
'RU':['ёйцукенгшщзхъ','фывапролджэ','ячсмитьбю'],
'EN':['qwertyuiop','asdfghjkl','zxcvbnm'],
'DE':['qwertzuiopü','asdfghjklöä','yxcvbnmß'],
'FR':['azertyuiop','qsdfghjklm','wxcvbnçéèà'],
'ES':['qwertyuiop','asdfghjklñ','zxcvbnmáéíóú'],
'UK':['йцукенгшщзхї','фівапролджє','ячсмитьбюґ'],
'IT':['qwertyuiopè','asdfghjklòà','zxcvbnmùì'],
}
class AppKeyboard(Gtk.Box):
    def __init__(self,editor,toggle,root):
        super().__init__(orientation=Gtk.Orientation.VERTICAL,spacing=4)
        self.editor=editor;self.toggle=toggle;self.shift=False;self.symbols=False
        self.path=STATE.parent/'keyboard-layout'
        self.layout=self.path.read_text().strip() if self.path.exists() else 'EN'
        if self.layout not in LAYOUTS:self.layout='EN'
        self.get_style_context().add_class('keyboard')
        self.refresh()
    def key(self,label,callback,expand=True):
        button=Gtk.Button(label=label);button.set_focus_on_click(False)
        button.connect('clicked',lambda *_:callback())
        button.set_hexpand(expand)
        return button
    def insert(self,value):
        buf=self.editor.get_buffer();buf.delete_selection(True,True)
        buf.insert_at_cursor(value)
        self.editor.grab_focus();self.editor.scroll_mark_onscreen(buf.get_insert())
    def backspace(self):
        buf=self.editor.get_buffer()
        if not buf.delete_selection(True,True):buf.backspace(buf.get_iter_at_mark(buf.get_insert()),True,True)
        self.editor.grab_focus()
    def paste(self):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).request_text(lambda _,text,*args:self.insert(text) if text else None)
    def select_layout(self,code):
        self.layout=code;self.path.write_text(code);self.refresh()
    def cycle(self):self.select_layout('EN' if self.layout=='RU' else 'RU')
    def flip(self,attribute):setattr(self,attribute,not getattr(self,attribute));self.refresh()
    def move_cursor(self, delta):
        buf=self.editor.get_buffer()
        cursor=buf.get_iter_at_mark(buf.get_insert())
        if delta<0:cursor.backward_cursor_position()
        else:cursor.forward_cursor_position()
        buf.place_cursor(cursor);self.editor.grab_focus()

    def language_menu(self, button):
        popover=Gtk.Popover.new(button)
        popover.get_style_context().add_class('selection-popover')
        options=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=3,margin=6)
        for code in LAYOUTS:
            key=self.key(code,lambda c=code:(popover.popdown(),self.select_layout(c)))
            options.pack_start(key,False,False,0)
        popover.add(options);popover.show_all();popover.popup()

    def refresh(self):
        for child in self.get_children():child.destroy()
        self.set_spacing(7)
        rows=['1234567890','@#$%&*()[]','.,?!:;/_+-='] if self.symbols else LAYOUTS[self.layout]
        columns=max(28,len(rows[0])*2+4,len(rows[1])*2+4,len(rows[2])*2+8)
        grid=Gtk.Grid(column_spacing=6,row_spacing=7,column_homogeneous=True)
        self.pack_start(grid,False,False,0)
        def add(label,callback,x,y,width=2,tool=False):
            key=self.key(label,callback)
            key.set_size_request(-1,60)
            if tool:key.get_style_context().add_class('key-tool')
            grid.attach(key,x,y,width,1)
            return key
        for row,chars in enumerate(rows):
            offset=0 if row==0 else (1 if row==1 else 4)
            for index,ch in enumerate(chars):
                value=ch.upper() if self.shift else ch
                add(value,lambda v=value:self.insert(v),offset+index*2,row)
            end=offset+len(chars)*2
            if row==0:add('⌫',self.backspace,end,row,columns-end,True)
            elif row==1:add('↵',lambda:self.insert('\n'),end,row,columns-end,True)
            else:
                shift=add('⇧',lambda:self.flip('shift'),0,row,4,True)
                if self.shift:shift.get_style_context().add_class('selected')
                add(',',lambda:self.insert(','),end,row,2)
                add('.',lambda:self.insert('.'),end+2,row,columns-end-2)
        add('ABC' if self.symbols else '?123',lambda:self.flip('symbols'),0,3,4,True)
        language=add('RU / EN' if self.layout in ('RU','EN') else self.layout,self.cycle,4,3,4,True)
        language.set_tooltip_text('RU ↔ EN · удерживайте для других языков' if translator.language=='ru' else 'RU ↔ EN · hold for other languages')
        gesture=Gtk.GestureLongPress.new(language)
        gesture.connect('pressed',lambda *_:self.language_menu(language))
        language._long_press=gesture
        add(translator.text('Вставить'),self.paste,8,3,4,True)
        add(self.layout+' · '+translator.text('Пробел'),lambda:self.insert(' '),12,3,columns-20,True)
        add('←',lambda:self.move_cursor(-1),columns-8,3,2,True)
        add('→',lambda:self.move_cursor(1),columns-6,3,2,True)
        add('⌄',self.toggle,columns-4,3,4,True)
        if self.get_visible():
            previous=self.get_no_show_all();self.set_no_show_all(False);self.show_all();self.set_no_show_all(previous)

_finger_scrollers=weakref.WeakSet()

def finger_scroll(scrolled,on_drag=None,threshold=12):
    """Drag anywhere inside to scroll, by finger or pointer.

    GTK only scrolls kinetically for real touch events, and selectable labels
    keep those for text selection. Gaming Mode also delivers a finger as a
    mouse. This gesture watches both, ahead of the children, and takes over
    once the movement is clearly a vertical drag; a tap stays a click."""
    scrolled.set_kinetic_scrolling(False)
    scrolled.add_events(Gdk.EventMask.BUTTON_PRESS_MASK|Gdk.EventMask.BUTTON_RELEASE_MASK|
                        Gdk.EventMask.BUTTON1_MOTION_MASK|Gdk.EventMask.TOUCH_MASK)
    gesture=Gtk.GestureDrag.new(scrolled)
    gesture.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    gesture.set_touch_only(False)
    state={'start':0.0,'claimed':False,'samples':[],'fling':0}
    def movable(widget):
        adjustment=widget.get_vadjustment()
        return adjustment.get_upper()-adjustment.get_page_size()>1
    def stop_fling():
        if state['fling']:GLib.source_remove(state['fling']);state['fling']=0
    def move(value):
        adjustment=scrolled.get_vadjustment()
        limit=max(0,adjustment.get_upper()-adjustment.get_page_size())
        adjustment.set_value(min(limit,max(0,value)))
        return 0<value<limit
    def begin(gesture,x,y):
        stop_fling()
        state.update(start=scrolled.get_vadjustment().get_value(),claimed=False,samples=[])
        bar=scrolled.get_vscrollbar()
        deny=not movable(scrolled) or (bar is not None and bar.get_visible() and x>=scrolled.get_allocated_width()-bar.get_allocated_width())
        for inner in list(_finger_scrollers):  # a list inside a list scrolls itself
            if deny or inner is scrolled or not inner.get_mapped() or not inner.is_ancestor(scrolled) or not movable(inner):continue
            point=scrolled.translate_coordinates(inner,int(x),int(y))
            if point and 0<=point[0]<inner.get_allocated_width() and 0<=point[1]<inner.get_allocated_height():deny=True
        if deny:gesture.set_state(Gtk.EventSequenceState.DENIED)
    def update(gesture,dx,dy):
        if not state['claimed']:
            if abs(dy)<threshold or abs(dy)<=abs(dx):return
            state['claimed']=True
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            if on_drag:on_drag()
        move(state['start']-dy)
        state['samples']=(state['samples']+[(GLib.get_monotonic_time(),dy)])[-4:]
    def end(gesture,dx,dy):
        samples=state['samples']
        if not state['claimed'] or len(samples)<2 or GLib.get_monotonic_time()-samples[-1][0]>100_000:return
        seconds=(samples[-1][0]-samples[0][0])/1_000_000
        if seconds<=0:return
        speed=[-(samples[-1][1]-samples[0][1])/seconds*0.016]  # pixels per frame
        def glide():
            speed[0]*=0.93
            if abs(speed[0])<0.7 or not move(scrolled.get_vadjustment().get_value()+speed[0]):
                state['fling']=0;return False
            return True
        state['fling']=GLib.timeout_add(16,glide)
    gesture.connect('drag-begin',begin)
    gesture.connect('drag-update',update)
    gesture.connect('drag-end',end)
    scrolled.connect('unmap',lambda *_:stop_fling())
    scrolled._finger_gesture=gesture  # GTK 3 does not keep the gesture alive itself
    _finger_scrollers.add(scrolled)
    return scrolled

class CompactPicker(Gtk.MenuButton):
    """Bounded selection popover, with the ComboBoxText interface used by Panel."""
    from gi.repository import GObject
    __gsignals__={'changed':(GObject.SignalFlags.RUN_FIRST,None,())}
    def __init__(self):
        super().__init__()
        from gi.repository import Pango
        self.items={};self.active_id=None
        self.get_style_context().add_class('compact-picker')
        content=Gtk.Box(spacing=8)
        self.value_label=Gtk.Label(xalign=0)
        self.value_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.value_label.set_width_chars(1)
        content.pack_start(self.value_label,True,True,0)
        content.pack_end(Gtk.Image.new_from_icon_name('pan-down-symbolic',Gtk.IconSize.MENU),False,False,0)
        self.add(content)
        self.popup=Gtk.Popover.new(self)
        self.popup.get_style_context().add_class('selection-popover')
        self.popup.set_position(Gtk.PositionType.RIGHT)
        self.scroller=Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        self.scroller.set_overlay_scrolling(False)
        self.scroller.set_min_content_width(254)
        self.scroller.set_max_content_height(288)
        self.scroller.set_propagate_natural_height(True)
        self.options=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=3,margin=6)
        self.scroller.add(self.options);self.popup.add(self.scroller)
        self.scroller.set_size_request(254,-1)
        finger_scroll(self.scroller)
        self.scroller.show_all()
        self.set_popover(self.popup)
    def get_cells(self):return []
    def append(self,ident,title):
        button=Gtk.Button();button.set_relief(Gtk.ReliefStyle.NONE)
        box=Gtk.Box(spacing=10)
        label=Gtk.Label(label=title,xalign=0)
        label.set_line_wrap(True);label.set_max_width_chars(29)
        check=Gtk.Label(label='✓' if ident==self.active_id else '')
        check.set_size_request(18,-1)
        box.pack_start(label,True,True,0);box.pack_end(check,False,False,0)
        button.add(box);button.connect('clicked',lambda *_:self.choose(ident))
        self.items[ident]=(title,button,check)
        self.options.pack_start(button,False,False,0);button.show_all()
    def remove_all(self):
        for child in self.options.get_children():child.destroy()
        self.items={};self.active_id=None;self.value_label.set_text('')
    def set_active_id(self,ident):
        if ident not in self.items:return False
        changed=self.active_id!=ident;self.active_id=ident
        self.value_label.set_text(self.items[ident][0])
        self.set_tooltip_text(self.items[ident][0])
        for key,(_,button,check) in self.items.items():
            check.set_text('✓' if key==ident else '')
            ctx=button.get_style_context()
            if key==ident:ctx.add_class('selected-option')
            else:ctx.remove_class('selected-option')
        if changed:self.emit('changed')
        return True
    def get_active_id(self):return self.active_id
    def choose(self,ident):
        self.set_active_id(ident);self.popup.popdown();self.set_active(False)


class ScrollablePicker(CompactPicker):
    """Click once, then search or page without holding a mouse/controller button."""
    def __init__(self):
        super().__init__()
        from gi.repository import GLib
        self.popup.set_position(Gtk.PositionType.BOTTOM)
        self.popup.remove(self.scroller)
        body=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6,margin=6)
        self.search=Gtk.Entry()
        self.search.set_size_request(254,40)
        self.search.set_placeholder_text(translator.text('Поиск по названию или коду'))
        self.search.connect('changed',lambda *_:self.filter_items())
        body.pack_start(self.search,False,False,0)
        self.scroller.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.ALWAYS)
        self.scroller.set_min_content_height(110)
        self.scroller.set_max_content_height(220)
        body.pack_start(self.scroller,True,True,0)
        navigation=Gtk.Box(spacing=5,homogeneous=True)
        self.navigation_buttons=[]
        for title,tooltip,action in [
            ('⇤','В начало списка',lambda:self.scroll_to_edge(False)),
            ('↑','На страницу вверх',lambda:self.scroll_page(-1)),
            ('↓','На страницу вниз',lambda:self.scroll_page(1)),
            ('⇥','В конец списка',lambda:self.scroll_to_edge(True))]:
            button=Gtk.Button(label=title)
            button.set_size_request(-1,40)
            button.set_tooltip_text(translator.text(tooltip))
            button.connect('clicked',lambda _,callback=action:callback())
            navigation.pack_start(button,True,True,0)
            self.navigation_buttons.append(button)
        body.pack_start(navigation,False,False,0)
        self.no_results=Gtk.Label(label=translator.text('Ничего не найдено'))
        self.no_results.set_no_show_all(True)
        body.pack_start(self.no_results,False,False,0)
        self.popup.add(body);body.show_all()
        self.popup.connect('map',lambda *_:GLib.idle_add(self.opened))

    def append(self,ident,title,search_terms=''):
        super().append(ident,title)
        self.items[ident][1].set_size_request(-1,44)
        self.items[ident][1].search_terms=(ident+' '+title+' '+search_terms).casefold()
        if hasattr(self,'search'):self.filter_items()

    def remove_all(self):
        super().remove_all()
        if hasattr(self,'search'):
            self.search.set_text('');self.filter_items()

    def filter_items(self):
        query=self.search.get_text().strip().casefold()
        found=False
        for ident,(title,button,_) in self.items.items():
            visible=query in getattr(button,'search_terms',(ident+' '+title).casefold())
            button.set_no_show_all(not visible);button.set_visible(visible)
            found=found or visible
        self.no_results.set_visible(not found)
        self.scroll_to_edge(False)

    def scroll_to_edge(self,bottom):
        adjustment=self.scroller.get_vadjustment()
        if adjustment is None:return
        lower=adjustment.get_lower()
        adjustment.set_value(max(lower,adjustment.get_upper()-adjustment.get_page_size()) if bottom else lower)

    def scroll_page(self,direction):
        adjustment=self.scroller.get_vadjustment()
        if adjustment is None:return
        value=adjustment.get_value()+direction*max(40,adjustment.get_page_size()*.85)
        adjustment.set_value(max(adjustment.get_lower(),min(adjustment.get_upper()-adjustment.get_page_size(),value)))

    def opened(self):
        if not self.popup.get_visible() or not self.scroller.get_realized():return False
        self.search.set_text('');self.filter_items()
        if self.active_id in self.items:
            button=self.items[self.active_id][1]
            adjustment=self.scroller.get_vadjustment()
            value=button.get_allocation().y-adjustment.get_page_size()/2
            adjustment.set_value(max(adjustment.get_lower(),min(adjustment.get_upper()-adjustment.get_page_size(),value)))
        return False


SIGNIN_SERVICES=[('codex','Codex · ChatGPT'),('claude','Claude Code'),('openrouter','DeepSeek · OpenRouter'),
                 ('tokenharbor','DeepSeek · TokenHarbor'),('custom','Другой облачный ИИ (по ключу)')]
BROWSER_SERVICES=('codex','claude','openrouter')
# Any of these means Deck AI has been used here before.
FIRST_RUN_TRACES=('first-run-done','thread-id','provider-chats.json','empty-chats.json','remote-host','draft.txt')


def first_run_needed(state_dir):
    return not any((Path(state_dir)/name).exists() for name in FIRST_RUN_TRACES)


def mark_first_run(state_dir):
    Path(state_dir).mkdir(parents=True,exist_ok=True,mode=0o700)
    (Path(state_dir)/'first-run-done').touch(mode=0o600)


def signin_view(entry,language='en'):
    """What the sign-in window offers for one SignIn status entry.

    primary/secondary: None, 'start', 'switch', 'key', 'refresh' or 'done'."""
    code='ru' if language=='ru' else 'en'
    action=entry.get('action') or {}
    ident=entry.get('id','')
    pending=entry.get('state','idle')!='idle'
    signed=entry.get('signedIn') is True and not pending
    view={'status':(entry.get('message') or {}).get(code,''),'primary':None,'label':'','secondary':None,
          'pending':pending,'signed':signed,'code':pending and bool(entry.get('acceptsCode')),
          'url':entry.get('url','') if pending else '','userCode':entry.get('userCode','') if pending else ''}
    if signed:
        view.update(primary='done',secondary='switch' if ident in BROWSER_SERVICES else 'key')
    elif not pending:
        kind=action.get('id','')
        view['primary']={'install':'start','sign_in':'start','add_key':'key','add_connection':'key','':None}.get(kind,'refresh')
        view['label']=action.get(code,'')
        if ident=='openrouter' and view['primary']=='start':view['secondary']='key'
    return view


class SignInWindow:
    """Choose a service, press one button, sign in in the browser.

    SignIn calls can take seconds, so they all run off the GTK thread."""
    def __init__(self,dialog,content,signer,on_signed_in,on_key,on_remote,on_closed,
                 service='codex',console=False,first_run=False,remote_host=''):
        self.dialog,self.signer=dialog,signer
        self.on_signed_in,self.on_key,self.on_remote,self.on_closed=on_signed_in,on_key,on_remote,on_closed
        self.console,self.remote_host=console,remote_host
        self.closed=False;self.timer=None;self.generation=0;self.view={};self.notified=set();self.flows=set();self.url=''
        if service not in dict(SIGNIN_SERVICES):service='custom' if service.startswith('custom') else 'codex'
        self.service=service
        def label(text='',style=None):
            widget=Gtk.Label(label=translator.text(text) if text else '',xalign=0)
            widget.set_line_wrap(True);widget.set_max_width_chars(60);widget.set_width_chars(1)
            if style:widget.get_style_context().add_class(style)
            content.pack_start(widget,False,False,0);return widget
        def button(callback,parent=content,text='',style=None):
            widget=Gtk.Button(label=translator.text(text) if text else '')
            if style:widget.get_style_context().add_class(style)
            widget.connect('clicked',callback);parent.pack_start(widget,False,False,0);return widget
        label('Выберите сервис. Вход откроется в браузере.')
        self.choices=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=2)
        content.pack_start(self.choices,False,False,0);group=None
        for ident,title in SIGNIN_SERVICES:
            choice=Gtk.RadioButton.new_with_label_from_widget(group,translator.text(title));group=group or choice
            choice.get_style_context().add_class('signin-choice')
            if ident==service:choice.set_active(True)
            choice.connect('toggled',self.choose,ident);self.choices.pack_start(choice,False,False,0)
        row=Gtk.Box(spacing=8);content.pack_start(row,False,False,0)
        self.spinner=Gtk.Spinner();row.pack_start(self.spinner,False,False,0)
        self.status=Gtk.Label(xalign=0);self.status.set_line_wrap(True);self.status.set_max_width_chars(55);self.status.set_width_chars(1)
        row.pack_start(self.status,True,True,0)
        self.user_code=label(style='signin-code');self.user_code.set_selectable(True)
        self.primary=button(lambda *_:self.act(self.view.get('primary')),style='signin-primary')
        self.secondary=button(lambda *_:self.act(self.view.get('secondary')))
        self.code_row=Gtk.Box(spacing=6);content.pack_start(self.code_row,False,False,0)
        self.code=Gtk.Entry();self.code.set_placeholder_text(translator.text('Код со страницы входа'))
        self.code.connect('activate',self.send_code);self.code_row.pack_start(self.code,True,True,0)
        button(self.send_code,self.code_row,'Отправить код')
        self.link_row=Gtk.Box(spacing=6);content.pack_start(self.link_row,False,False,0)
        button(self.open_link,self.link_row,'Открыть страницу входа')
        button(self.copy_link,self.link_row,'Копировать ссылку')
        self.cancel=button(self.cancel_flow,text='Отменить вход')
        dialog.add_button(translator.text('Пропустить' if first_run else 'Закрыть'),Gtk.ResponseType.CLOSE)
        dialog.connect('response',lambda *_:self.close())
        dialog.connect('destroy',lambda *_:self.close())
        dialog.show_all()
        self.clear();self.refresh()

    def clear(self):
        self.view={};self.status.set_text(translator.text('Проверяю вход…'));self.choices.set_sensitive(True)
        for widget in (self.primary,self.secondary,self.user_code,self.code_row,self.link_row,self.cancel):widget.hide()

    def choose(self,choice,ident):
        if not choice.get_active() or ident==self.service:return
        self.service=ident;self.console=False;self.generation+=1;self.clear();self.refresh()

    def run(self,call):
        ident,generation=self.service,self.generation
        def worker():
            entry,error=None,''
            try:entry=call(ident)
            except Exception as exc:
                error=str(exc) if type(exc).__name__=='SignInError' else 'Не удалось проверить вход.'
            # Closing may have overtaken a slow start: never leave a flow behind.
            if self.closed and entry and entry.get('state','idle')!='idle':self.signer.cancel(ident)
            GLib.idle_add(self.apply,generation,ident,entry,error)
        threading.Thread(target=worker,daemon=True).start()

    def refresh(self):
        self.timer=None
        if self.closed:return False
        if self.service=='codex' and self.remote_host:
            self.apply(self.generation,'codex',{'id':'codex','signedIn':False,'state':'idle',
                'action':{'id':'sign_in','ru':'Войти через браузер','en':'Sign in with the browser'},
                'message':{'ru':'Codex на другом компьютере: вход выполняется для него.','en':'Codex on another computer: the sign-in applies to that computer.'}},'')
        else:self.run(self.signer.service)
        return False

    def stop_timer(self):
        if self.timer:GLib.source_remove(self.timer);self.timer=None

    def apply(self,generation,ident,entry,error):
        if self.closed or generation!=self.generation:return False
        self.stop_timer();self.spinner.stop();self.primary.set_sensitive(True)
        if entry is None:
            self.status.set_text(translator.text(error));self.choices.set_sensitive(True)
            self.view={'primary':'refresh'};self.primary.set_label(translator.text('Проверить снова'));self.primary.show()
            return False
        view=self.view=signin_view(entry,translator.language)
        self.status.set_text(view['status'])
        names={'done':'Готово','switch':'Сменить аккаунт','key':'Ввести ключ'}
        for widget,kind in ((self.primary,view['primary']),(self.secondary,view['secondary'])):
            if kind:widget.set_label(translator.text(names[kind]) if kind in names else view['label']);widget.show()
            else:widget.hide()
        self.user_code.set_text(translator.text('Код входа')+': '+view['userCode'] if view['userCode'] else '')
        self.user_code.set_visible(bool(view['userCode']))
        self.code_row.set_visible(view['code']);self.link_row.set_visible(bool(view['url']));self.cancel.set_visible(view['pending'])
        self.choices.set_sensitive(not view['pending'])
        if view['pending']:
            self.flows.add(ident);self.url=view['url'];self.spinner.start()
            self.timer=GLib.timeout_add(1000,self.refresh)
        elif view['signed'] and ident in self.flows:
            self.flows.discard(ident);self.notify(ident,True)
        return False

    def notify(self,ident,fresh):
        if ident not in self.notified:self.notified.add(ident);self.on_signed_in(ident,fresh)

    def act(self,kind):
        ident=self.service
        if kind=='done':
            self.notify(ident,False);self.close()
        elif kind=='key':
            self.close();self.on_key(ident)
        elif kind in ('start','switch'):
            if ident=='codex' and self.remote_host:self.close();self.on_remote();return
            self.stop_timer();self.generation+=1;self.notified.discard(ident);self.flows.add(ident)
            self.status.set_text(translator.text('Открываю вход…'));self.spinner.start()
            self.primary.set_sensitive(False);self.secondary.hide();self.choices.set_sensitive(False)
            console=self.console
            self.run(lambda service:self.signer.start(service,console=console,switch_account=kind=='switch'))
        elif kind=='refresh':
            self.generation+=1;self.clear();self.refresh()

    def send_code(self,*_):
        code=self.code.get_text();self.code.set_text('')
        self.stop_timer();self.generation+=1
        def submit(_):
            try:return self.signer.submit_code(code)
            except Exception as exc:
                if type(exc).__name__!='SignInError':raise
                entry=self.signer.service('claude');entry['message']={'ru':str(exc),'en':'Could not use that code. Copy it in full or start again.'}
                return entry
        self.run(submit)

    def open_link(self,*_):
        import signin
        signin.open_in_browser(self.url)

    def copy_link(self,*_):
        clipboard=Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD);clipboard.set_text(self.url,-1);clipboard.store()

    def cancel_flow(self,*_):
        self.stop_timer();self.generation+=1;self.flows.discard(self.service);self.cancel.hide()
        def cancel(ident):
            self.signer.cancel(ident);return self.signer.service(ident)
        self.run(cancel)

    def close(self):
        if self.closed:return
        self.closed=True;self.stop_timer()
        pending=self.service if self.view.get('pending') or self.service in self.flows else None
        def finish():
            try:
                if pending:self.signer.cancel(pending)
            finally:self.on_closed()
        threading.Thread(target=finish,daemon=True).start()
        self.dialog.destroy()
