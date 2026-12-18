"""Главное окно: тема, меню, страницы, игровой режим, Discord, горячие клавиши."""
import os, subprocess, time
from PySide6.QtCore import Qt, QSize, QPropertyAnimation, QTimer, Signal
from PySide6.QtGui import QColor, QShortcut, QKeySequence
from PySide6.QtWidgets import (QMainWindow, QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel,
                               QListWidget, QStackedWidget, QGraphicsOpacityEffect, QBoxLayout)
from core import SEASONS, current_season, fmt_long
from player import Player, PLAYING
from weather import WeatherService
from games import GameLib, GameWatcher
from drpc import DiscordRPC
from lyrics import LyricsService
from fullplayer import FullPlayer
from trackpop import TrackPopup
from updater import Updater
from tuya_light import LightSync
from hotkeys import Hotkeys
from widgets import PAL, tool
from mascot import Mascot
from db import DB
from waveform import PeakService
from finance import FinanceService
from activity import ActivityTracker
from saver import SaverManager
from desk_widgets import WidgetManager
from remote.server import RemoteServer
from winutil import save_geom, restore_geom
from player_ui import PlayerBar, MiniPlayer
from pages import HomePage, SeasonPage, MusicPage, GamesPage, SettingsPage

SEASON_PAL = {"winter": ("#0f1c30", "#17294a", "#0a1424", "#7cc7ff"),
              "autumn": ("#2a1b11", "#3b281a", "#1d130c", "#f0883a"),
              "spring": ("#0f2619", "#17402b", "#0a1a11", "#4ade80"),
              "summer": ("#2b230d", "#43391a", "#1d1809", "#facc15")}
LOGO = {"winter": "❄", "autumn": "🍂", "spring": "🌧", "summer": "🌻"}
DSTATUS = {"off": "Discord: выключен", "noid": "Discord: укажите Application ID",
           "nolib": "Discord: нет библиотеки pypresence", "wait": "Discord: ждём запуска клиента…",
           "ok": "Discord: подключено ✓"}


def palette(cfg):
    t = "discord" if cfg["theme"] == "dark" else cfg["theme"]
    dark = dict(text="#f2f3f5", muted="#a0a7b4", on="#ffffff", light=False,
                chip="rgba(255,255,255,20)", chip_h="rgba(255,255,255,38)")
    if t == "light":
        d = dict(bg="#f2f3f5", panel="#ffffff", side="#e3e5e8", text="#1e1f22", muted="#5c6068",
                 accent="#5865f2", on="#ffffff", light=True,
                 chip="rgba(0,0,0,14)", chip_h="rgba(0,0,0,28)")
    elif t == "spotify":
        d = dict(dark, bg="#121212", panel="#1d1d1d", side="#000000", text="#ffffff",
                 muted="#b3b3b3", accent="#1ed760", on="#000000")
    elif t == "discord":
        d = dict(dark, bg="#313338", panel="#2b2d31", side="#1e1f22", accent="#5865f2")
    else:
        bg, panel, side, acc = SEASON_PAL[current_season(cfg)]
        d = dict(dark, bg=bg, panel=panel, side=side, accent=acc, on="#101214")
    a = QColor(d["accent"])
    d["accent_a"] = f"rgba({a.red()},{a.green()},{a.blue()},48)"
    d["accent_h"] = a.lighter(112).name()
    return d


def qss(c):
    return f"""
QMainWindow,#root,QDialog,QMessageBox{{background:{c['bg']}}}
QWidget{{color:{c['text']};font-family:'Segoe UI';font-size:14px}}
QStackedWidget,QScrollArea,QScrollArea>QWidget,QScrollArea>QWidget>QWidget{{background:transparent}}
QLabel,QCheckBox{{background:transparent}}
QToolTip{{background:{c['panel']};color:{c['text']};border:1px solid {c['chip_h']};padding:5px 8px}}
#side{{background:{c['side']}}}
#bar{{background:{c['side']};border-top:1px solid {c['chip']}}}
#card{{background:{c['panel']};border-radius:20px}}
#sep{{background:{c['chip']};border:none}}
#logo{{font-size:22px;font-weight:700;padding:20px 20px 10px 20px}}
#h1{{font-size:28px;font-weight:700;padding-bottom:4px}}
#h2{{font-size:16px;font-weight:700}}
#hero{{font-size:34px;font-weight:800}}
#big{{font-size:24px;font-weight:700}}
#nt{{font-size:24px;font-weight:700}}
#na{{font-size:15px;font-weight:600}}
#bt{{font-weight:600}}
#mt{{font-weight:700;font-size:15px}}
#rt{{font-size:14px;font-weight:600}}
#rd{{color:{c['muted']};font-size:12px}}
#muted{{color:{c['muted']}}}
#empty{{color:{c['muted']};font-size:16px}}
#caps{{color:{c['muted']};font-size:11px;font-weight:700}}
#gicon{{font-size:34px}}
#pill{{background:{c['chip']};border-radius:13px;padding:6px 14px;font-weight:600}}
#wicon{{font-size:62px;color:white}}
#wcity{{color:rgba(255,255,255,200);font-size:12px;font-weight:700}}
#wtemp{{color:white;font-size:46px;font-weight:800}}
#wcond{{color:white;font-size:16px;font-weight:600}}
#wdet{{color:rgba(255,255,255,210);font-size:12px;padding-top:4px}}
#wday{{color:white;font-size:12px;font-weight:600;background:rgba(255,255,255,40);border-radius:14px;padding:8px 12px}}
QListWidget{{border:none;background:transparent;outline:0}}
QListWidget#nav{{padding:6px 0}}
QListWidget#nav::item{{padding:12px 16px;border-radius:10px;margin:2px 12px;color:{c['muted']}}}
QListWidget#nav::item:hover{{background:{c['chip']};color:{c['text']}}}
QListWidget#nav::item:selected{{background:{c['accent_a']};color:{c['accent']};font-weight:600}}
QPushButton{{background:{c['chip']};color:{c['text']};border:none;border-radius:10px;padding:9px 16px}}
QPushButton:hover{{background:{c['chip_h']}}}
QPushButton:checked{{background:{c['accent']};color:{c['on']}}}
QPushButton::menu-indicator{{image:none;width:0}}
QPushButton#chip{{border-radius:16px;padding:8px 16px}}
QPushButton#primary{{background:{c['accent']};color:{c['on']};border-radius:20px;padding:10px 24px;font-weight:700}}
QPushButton#primary:hover{{background:{c['accent_h']}}}
QPushButton#ghost{{background:{c['chip']};border-radius:20px;padding:10px 20px;font-weight:600}}
QPushButton#ghost:hover{{background:{c['chip_h']}}}
QPushButton#step{{background:{c['chip']};border-radius:15px;min-width:30px;max-width:30px;
  min-height:30px;max-height:30px;padding:0;font-size:17px;font-weight:700}}
QPushButton#step:hover{{background:{c['accent']};color:{c['on']}}}
QPushButton#step:disabled{{color:{c['muted']};background:transparent}}
#stepval{{font-weight:700;min-width:96px}}
#segbox{{background:{c['chip']};border-radius:14px}}
QPushButton#seg{{background:transparent;border-radius:11px;padding:7px 16px;color:{c['muted']};font-weight:600}}
QPushButton#seg:hover{{color:{c['text']}}}
QPushButton#seg:checked{{background:{c['accent']};color:{c['on']}}}
QSlider::groove:horizontal{{height:5px;background:{c['chip_h']};border-radius:2px}}
QSlider::sub-page:horizontal{{background:{c['accent']};border-radius:2px}}
QSlider::handle:horizontal{{background:{c['text']};width:12px;margin:-4px 0;border-radius:6px}}
QComboBox{{background:{c['chip']};border-radius:12px;padding:9px 14px;min-width:150px}}
QComboBox:hover{{background:{c['chip_h']}}}
QComboBox QAbstractItemView{{background:{c['panel']};color:{c['text']};border:none;outline:0;
  selection-background-color:{c['accent']};selection-color:{c['on']}}}
QLineEdit{{background:{c['chip']};border:1px solid transparent;border-radius:20px;padding:10px 18px;
  selection-background-color:{c['accent']};selection-color:{c['on']}}}
QLineEdit:focus{{border:1px solid {c['accent']}}}
QMenu{{background:{c['panel']};color:{c['text']};border:1px solid {c['chip_h']};border-radius:10px;padding:6px}}
QMenu::item{{padding:8px 22px;border-radius:6px}}
QMenu::item:selected{{background:{c['accent']};color:{c['on']}}}
QScrollBar:vertical{{background:transparent;width:10px;margin:2px}}
QScrollBar::handle:vertical{{background:rgba(128,128,128,90);border-radius:4px;min-height:30px}}
QScrollBar::handle:vertical:hover{{background:rgba(128,128,128,150)}}
QScrollBar::add-line,QScrollBar::sub-line{{height:0;width:0}}
QScrollBar::add-page,QScrollBar::sub-page{{background:transparent}}
QPushButton#keycap{{background:{c['chip']};border-radius:12px;min-width:190px;padding:8px 14px;font-weight:600}}
QPushButton#keycap:hover{{background:{c['chip_h']}}}
QPushButton#keycap:focus{{border:1px solid {c['accent']}}}
QListWidget#nav[compact="true"]{{padding:4px 0}}
QListWidget#nav[compact="true"]::item{{margin:2px;padding:4px}}
#mini{{background:transparent}}
"""


class MainWindow(QMainWindow):
    toast = Signal(str, str)
    NAV = ["🏠   Главная", "🌍   Сезоны", "🎵   Музыка", "🎮   Игры", "⚙   Настройки"]

    def __init__(self, cfg, progress=None):
        super().__init__()
        self._p = progress or (lambda text: None)           # шаги инициализации для заставки Modern UI
        self.modern, self.mfull, self.ui_mode = None, None, "classic"
        self.cfg, self.quitting, self.overlays, self._anim = cfg, False, [], None
        self.dstatus, self.paused_by_game = "off", False
        self.setWindowTitle("Seasons Desktop")
        self.resize(1180, 780)
        self.setMinimumSize(560, 640)
        self.setAcceptDrops(True)

        self._max = False
        self._p("Загрузка базы данных…")
        self.db = DB()
        self._p("Запуск музыкального плеера…")
        self.player = Player(cfg)
        self.light = LightSync(self)               # до страниц: вкладка «Свет» подписывается на его состояние
        self.mini = MiniPlayer(self.player, cfg)
        self.peaks = PeakService(self.db)
        self.mini.peaks_cb = self.peaks.request
        self.peaks.ready.connect(self.mini.set_peaks)
        self.mini.moved.connect(self.save_geometry)
        self._p("Погода и финансы…")
        self.weather = WeatherService(cfg)
        self.finance = FinanceService(cfg, self.db)
        self._p("Steam и игровая библиотека…")
        self.lib = GameLib(cfg)
        self.watcher = GameWatcher(cfg, self.lib)
        self._p("Discord и интеграции…")
        self.discord = DiscordRPC(cfg)
        self.discord.status.connect(self._dstatus)
        self.activity = ActivityTracker(self)
        self.remote = RemoteServer(self)                # пульт с телефона (по умолчанию выключен)
        pl0 = self.player
        self.hk = Hotkeys({"next": lambda: pl0.next(), "prev": lambda: pl0.prev(),
                           "toggle": lambda: pl0.toggle(), "vol_up": lambda: self.bump_volume(5),
                           "vol_down": lambda: self.bump_volume(-5), "mini": self.mini.toggle,
                           "tractor": self.call_tractor, "mute": lambda: self.bar.toggle_mute(),
                           "shuffle": lambda: pl0.set_shuffle(not cfg["shuffle"]),
                           "repeat": lambda: pl0.cycle_repeat(),
                           "stopwatch": lambda: self.widgets.stopwatch_toggle()}, cfg)
        self._paused_at, self._pp = None, (0, time.time())
        self._gt = QTimer(self)                           # обновляем «играю уже N мин» раз в минуту
        self._gt.timeout.connect(lambda: self.presence() if self.watcher.name else None)
        self._gt.start(60000)
        self._pt = QTimer(self)
        self._pt.setSingleShot(True)
        self._pt.timeout.connect(self.do_presence)

        self._p("Построение интерфейса…")
        root = QWidget()
        root.setObjectName("root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        top = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        top.setSpacing(0)
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(224)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 14)
        self.logo = QLabel()
        self.logo.setObjectName("logo")
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.nav.addItems(self.NAV)
        sv.addWidget(self.logo)
        sv.addWidget(self.nav, 1)
        mascot = Mascot(self)
        sv.addWidget(mascot)
        self.side, self.top, self.extras, self.portrait = side, top, (self.logo, mascot), None

        self.pages = QStackedWidget()
        self.home = HomePage(self)
        self.seasons = SeasonPage(self)
        self.music = MusicPage(self)
        self.games = GamesPage(self)
        self.settings = SettingsPage(self)
        for p in (self.home, self.seasons, self.music, self.games, self.settings):
            self.pages.addWidget(p)
        self.nav.currentRowChanged.connect(self.go)
        top.addWidget(side)
        top.addWidget(self.pages, 1)
        outer.addLayout(top, 1)
        self.bar = PlayerBar(self.player, cfg, self.mini.toggle)
        outer.addWidget(self.bar)
        self.classic_root = root
        self.ui_stack = QStackedWidget()               # Classic и Modern живут рядом; сервисы у них общие
        self.ui_stack.addWidget(root)
        self.setCentralWidget(self.ui_stack)
        self.lyrics = LyricsService(cfg)
        self.player.weather = lambda: self.weather.data
        self.player.attach_analysis(self.db)
        self.full = FullPlayer(self)
        self.bar.expand = self.full.open
        self.popup = TrackPopup(self)
        self.updater = Updater(self)
        QTimer.singleShot(20000, self.updater.auto_check)       # через 20 с после запуска, не чаще раза в сутки
        self.player.changed.connect(self.popup.on_track)
        if not cfg["discord_game"] and cfg["discord_mode"] == "both":      # старая настройка → новая
            cfg["discord_mode"] = "music"

        pl = self.player
        for key, fn in (("Space", pl.toggle), ("Ctrl+Right", pl.next), ("Ctrl+Left", pl.prev),
                        ("Ctrl+F", self.focus_search)):
            QShortcut(QKeySequence(key), self).activated.connect(fn)
        pl.queue_changed.connect(self.save_queue)
        pl.changed.connect(self.presence)
        pl.mp.positionChanged.connect(self._seek_watch)
        pl.mp.playbackStateChanged.connect(lambda _: self.presence())
        self.watcher.started.connect(self.game_started)
        self.watcher.ended.connect(self.game_ended)
        self.watcher.reminder.connect(lambda n, m: self.toast.emit(
            "Пора размяться 💪", f"Вы играете в {n} уже {m} мин. Сделайте перерыв!"))
        self.nav.setCurrentRow(0)
        self.widgets = WidgetManager(self)
        self.saver = SaverManager(self)
        self.restyle()
        self.hk.reload()
        self.start_music()
        self.restore_state()
        self._gt = QTimer(self)                         # периодическое сохранение позиций (переживает краш)
        self._gt.timeout.connect(self.save_geometry)
        self._gt.start(30000)
        QTimer.singleShot(400, self.widgets.apply)
        QTimer.singleShot(600, self.lib.load)
        QTimer.singleShot(1500, self.presence)
        QTimer.singleShot(1000, self.remote.autostart)   # стартует, только если включён в настройках
        self._p("Библиотека музыки…")
        if cfg["ui_mode"] == "modern":
            self.apply_ui_mode("modern")

    # ---------- музыка ----------
    def open_folder(self, d):
        self.cfg["music_dir"] = d
        self.cfg.save()
        self.player.load(d)
        self.save_queue()

    def save_queue(self):
        pl = self.player
        self.db.queue_save(pl.queue_paths() if self.cfg["restore_queue"] else [])

    def start_music(self):
        cfg, pl = self.cfg, self.player
        if cfg["music_dir"] and os.path.isdir(cfg["music_dir"]):
            pl.load(cfg["music_dir"])
            if cfg["restore_queue"]:
                pl.restore_queue(self.db.queue_load())
            idx = next((i for i, t in enumerate(pl.tracks) if t["path"] == cfg["last_track"]), -1)
            if cfg["autoplay"] and pl.tracks:
                pl.play_index(idx if idx >= 0 else 0)
            elif cfg["resume"] and idx >= 0:
                pl.prepare(idx)

    def focus_search(self):
        if self.ui_mode == "modern":
            return self.modern.focus_search()
        self.nav.setCurrentRow(2)
        self.music.search.setFocus()

    # ---------- переключение интерфейса: Classic <-> Modern ----------
    def apply_ui_mode(self, mode):
        """Переключает оформление без перезапуска сервисов: плеер, Discord, Steam, погода и виджеты остаются теми же."""
        mode = "modern" if mode == "modern" else "classic"
        self.cfg["ui_mode"] = mode
        self.cfg.save()
        if mode == self.ui_mode and (mode == "classic" or self.modern):
            return
        if mode == "modern":
            if self.modern is None:
                from ui_modern.shell import ModernShell
                self.modern = ModernShell(self)
                self.ui_stack.addWidget(self.modern)
            self.ui_stack.setCurrentWidget(self.modern)
            self.modern.attach()
        else:
            if self.modern:
                self.modern.detach()
            self.ui_stack.setCurrentWidget(self.classic_root)
        self.ui_mode = mode
        if self.settings and hasattr(self.settings, "sync"):
            self.settings.sync()

    def bump_volume(self, d):
        self.bar.vol.setValue(max(0, min(100, self.cfg["volume"] + d)))
        self.cfg.save()

    # ---------- игры ----------
    def launch(self, g):
        try:
            if g.get("src") == "steam":
                os.startfile(f"steam://rungameid/{g['appid']}")
            elif g.get("exe"):
                subprocess.Popen([g["exe"]], cwd=os.path.dirname(g["exe"]))
        except Exception as e:
            self.toast.emit("Не удалось запустить игру", str(e))

    def game_started(self, name):
        cfg, pl = self.cfg, self.player
        if cfg["game_mode"]:
            for o in self.overlays:
                o.game = True
            m = cfg["game_music"]
            if m == "duck":
                pl.set_duck(0.35)
            elif m == "pause" and pl.mp.playbackState() == PLAYING:
                pl.mp.pause()
                self.paused_by_game = True
            self.toast.emit("Игровой режим включён 🎮", f"{name} — удачной игры!")
        self.presence()

    def game_ended(self, name, sec):
        pl = self.player
        for o in self.overlays:
            o.game = False
        pl.set_duck(1.0)
        if self.paused_by_game:
            self.paused_by_game = False
            pl.mp.play()
        if self.cfg["game_mode"] and sec >= 60:
            self.toast.emit("Сессия завершена", f"{name}: {fmt_long(sec)}")
        self.presence()

    # ---------- Discord ----------
    def _dstatus(self, s):
        self.dstatus = s
        self.home.banner.refresh()

    def discord_text(self, long=False):
        s = DSTATUS.get(self.dstatus, "Discord")
        if not self.cfg["discord"]:
            s = DSTATUS["off"]
        if long and self.dstatus == "wait":
            s += " Откройте Discord."
        return s

    def presence(self, *_):
        self._pt.start(150)

    def do_presence(self):
        cfg, pl = self.cfg, self.player
        if not cfg["discord"]:
            if self.discord.thread:
                self.discord.push(None)
            return
        self.discord.start()
        t, playing, g = pl.cur, pl.mp.playbackState() == PLAYING, self.watcher.name
        pad = lambda x: (x if len(x) > 1 else x + " ")[:120]            # Discord не принимает строки короче 2 символов
        data = None
        if playing:
            self._paused_at = None
        elif self._paused_at is None:
            self._paused_at = time.time()
        mode = cfg["discord_mode"]
        if g and mode in ("both", "game"):
            mins = int((time.time() - self.watcher.t0) // 60)
            dur = f"{mins // 60} ч {mins % 60} мин" if mins >= 60 else f"{mins} мин" if mins else "меньше минуты"
            data = {"details": pad(f"Играет в {g}"), "start": int(self.watcher.t0),
                    "state": pad(f"Играю уже {dur}"), "large_text": g[:120]}
            if playing and t and mode == "both":
                data["state"] = pad(f"Играю уже {dur} · ♪ {t['title']}")
            if self.watcher.appid:                       # иконка игры из Steam
                data["large_image"] = f"https://cdn.cloudflare.steamstatic.com/steam/apps/{self.watcher.appid}/header.jpg"
        elif t and mode in ("both", "music") and (playing or cfg["discord_pause"]):
            artist = t["artist"] or "Неизвестный исполнитель"
            data = {"listen": True, "details": pad(t["title"]), "state": pad(artist),
                    "large_text": pad(t["album"] or f"Seasons Desktop · {SEASONS[current_season(cfg)]}")}
            if playing:
                now = time.time()
                data["start"] = int(now - pl.mp.position() / 1000)
                dur = pl.mp.duration() or t["dur"]
                if dur:
                    data["end"] = int(data["start"] + dur / 1000)
            else:                                                         # пауза: без таймера, через 5 минут статус убирается
                left = 300 - (time.time() - self._paused_at)
                if left <= 0:
                    data = None
                else:
                    data["state"] = pad(f"⏸ На паузе · {artist}")
                    QTimer.singleShot(int(left * 1000) + 500, self.presence)
            if data:
                if cfg["discord_cover"]:
                    data["cover"] = (t["artist"], t["title"])
                if cfg["discord_buttons"]:
                    data["buttons"] = f"{t['artist']} {t['title']}".strip()
        if data:
            data.setdefault("large_text", f"Seasons Desktop · {SEASONS[current_season(cfg)]}")
            if cfg["discord_image"] and "large_image" not in data:
                data["large_image"] = cfg["discord_image"]
        self.discord.push(data)

    def _seek_watch(self, pos):
        """Перемотка → обновить статус, чтобы полоса прогресса в Discord не врала."""
        now = time.time()
        exp = self._pp[0] + (now - self._pp[1]) * 1000
        self._pp = (pos, now)
        if self.cfg["discord"] and abs(pos - exp) > 2500 and self.player.mp.playbackState() == PLAYING:
            self.presence()

    # ---------- общее ----------
    def go(self, i):
        self.pages.setCurrentIndex(i)
        w = self.pages.currentWidget()
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
        a = QPropertyAnimation(eff, b"opacity", self)
        a.setDuration(260)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.finished.connect(lambda w=w: w.setGraphicsEffect(None))
        a.start()
        self._anim = a

    def restyle(self):
        c = palette(self.cfg)
        PAL.clear()
        PAL.update(c)
        css = qss(c)
        self.setStyleSheet(css)
        self.mini.setStyleSheet(css)
        self.logo.setText(f"{LOGO[current_season(self.cfg)]}  Seasons")
        self.home.refresh()
        for w in self.findChildren(QWidget):
            w.update()
        if self.modern:
            self.modern.restyle()

    def sync(self):
        for p in (self.home, self.seasons, self.settings):
            p.sync()
        if self.modern:
            self.modern.sync()

    # ---------- вертикальный экран ----------
    def resizeEvent(self, e):
        super().resizeEvent(e)
        for f in (getattr(self, "full", None), self.mfull if hasattr(self, "mfull") else None):
            if f is not None and f.isVisible():
                f.setGeometry(self.rect())
                f.set_portrait(self.width() < 960 or self.height() > self.width() * 1.15)
        if hasattr(self, "bar"):
            self.set_portrait(self.width() < 960 or self.height() > self.width() * 1.15)

    def set_portrait(self, on):
        if on != self.portrait:
            self.portrait = on
            D = QBoxLayout.Direction
            self.top.setDirection(D.TopToBottom if on else D.LeftToRight)
            for w in self.extras:
                w.setVisible(not on)
            self.side.setMinimumSize(0 if on else 224, 62 if on else 0)
            self.side.setMaximumSize(16777215 if on else 224, 62 if on else 16777215)
            self.side.layout().setContentsMargins(0, 0, 0, 0 if on else 14)
            self.nav.setFlow(QListWidget.Flow.LeftToRight if on else QListWidget.Flow.TopToBottom)
            self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.nav.setProperty("compact", on)
            self.nav.style().unpolish(self.nav)
            self.nav.style().polish(self.nav)
            self.bar.set_portrait(on)
        self.music.set_portrait(on)
        for p in (self.home, self.seasons, self.games, self.settings):
            p.set_portrait(on)
        if on:                                   # пункты меню делят ширину поровну
            w = max(60, self.width() // self.nav.count())
            for i, name in enumerate(self.NAV):
                self.nav.item(i).setText(name.split()[0] if w < 130 else " ".join(name.split()))
                self.nav.item(i).setSizeHint(QSize(w, 50))
                self.nav.item(i).setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            for i, name in enumerate(self.NAV):
                self.nav.item(i).setText(name)
                self.nav.item(i).setSizeHint(QSize())
                self.nav.item(i).setTextAlignment(Qt.AlignmentFlag.AlignVCenter)

    # ---------- позиции окон ----------
    def restore_state(self):
        cfg = self.cfg
        if restore_geom(self, cfg, "main", True):
            self._max = bool(cfg["geom"]["main"].get("max"))
        rec = cfg["geom"].get("mini")
        if rec and cfg["remember_geom"]:
            restore_geom(self.mini, cfg, "mini", size=False)
            self.mini._placed = True
            if rec.get("open"):
                QTimer.singleShot(300, self.mini.toggle)

    def present(self):
        if self._max and not self.isVisible():
            self.showMaximized()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def save_geometry(self):
        cfg = self.cfg
        if not cfg["remember_geom"] or not hasattr(self, "widgets"):
            return
        if self.isVisible() and not self.isMinimized():
            save_geom(self, cfg, "main")
            self._max = self.isMaximized()
        save_geom(self.mini, cfg, "mini", open=self.mini.isVisible())
        self.widgets.save_all()
        cfg.save()

    def call_tractor(self):
        for o in self.overlays:
            o.call_tractor()
        self.remote.hub.publish("tractor_called", {})

    def shutdown(self):
        self.light.stop()                     # ленту не трогаем: цвет остаётся как был
        self.remote.stop(wait=True)                      # сервер и WebSocket'ы закрываем первыми, порт освобождается
        self.save_geometry()
        self.saver.stop(fast=True)
        self.activity.flush()
        self.hk.cfg["hotkeys"], keep = False, self.cfg["hotkeys"]   # снять хоткеи, но сохранить настройку
        self.hk.reload()
        self.hk.cfg["hotkeys"] = keep
        self.cfg.save()
        self.widgets.shutdown()
        self.discord.stop()
        self.player.shutdown()
        self.lib.shutdown()
        self.weather.shutdown()
        self.finance.shutdown()
        self.peaks.shutdown()

    # ---------- события ----------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            if os.path.isdir(p) or os.path.isfile(p):
                self.open_folder(p if os.path.isdir(p) else os.path.dirname(p))
                if self.ui_mode == "modern":
                    self.modern.show_page("music")
                else:
                    self.nav.setCurrentRow(2)
                break

    def closeEvent(self, e):
        self.save_geometry()
        if self.quitting:
            e.accept()
        else:
            e.ignore()
            self.hide()                         # сворачиваем в трей
