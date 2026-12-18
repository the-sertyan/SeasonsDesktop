"""Страницы: Главная, Сезоны, Музыка, Игры, Трактор, Настройки."""
import os
from datetime import date, datetime
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QAction, QPainter, QColor, QBrush, QPainterPath, QLinearGradient
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QHBoxLayout, QVBoxLayout, QGridLayout,
                               QScrollArea, QComboBox, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QFileDialog, QButtonGroup, QMessageBox, QInputDialog,
                               QStackedWidget, QSizePolicy, QCheckBox)
from PySide6.QtGui import QKeySequence
from core import SEASONS, THEMES, TRACTOR_COLORS, current_season, next_season, fmt_long, set_autostart
from controls import Switch, Stepper, Segmented, KeyCapture, make_row, sep
from widgets import Scene, SeasonCard, ColorDot, TractorPreview, TrackDelegate, Cover, DragList, PAL, tool
from player_ui import NowCard, QueueList
from hotkeys import DEFAULT_KEYS, ACTION_NAMES
from playlists import read_playlist, write_playlist
from cards import StatTile, WeatherCard, GameBanner, GameCard, GameGrid, fmt_hours

SEASON_TXT = {
    "winter": "Зима: пушистый снег, тёплый плейлист и мини-трактор на страже сугробов.",
    "autumn": "Осень: листопад, плед и любимые треки. Трактор сгребёт листву.",
    "spring": "Весна: дождь за окном, капли на экране и свежее настроение.",
    "summer": "Лето: пыльца в воздухе, бабочки и лёгкая музыка.",
}


class Page(QScrollArea):
    """Страница с прокруткой и помощниками для строк настроек."""
    def __init__(self, win):
        super().__init__()
        self.win, self.cfg, self.ctrl = win, win.cfg, {}
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        self.v = QVBoxLayout(body)
        self.v.setContentsMargins(28, 24, 28, 24)
        self.v.setSpacing(14)

    def set_portrait(self, on):
        self.v.setContentsMargins(*((14, 16, 14, 16) if on else (28, 24, 28, 24)))

    def head(self, text, sub=""):
        h = QLabel(text)
        h.setObjectName("h1")
        self.v.addWidget(h)
        if sub:
            s = QLabel(sub)
            s.setObjectName("muted")
            s.setWordWrap(True)
            self.v.addWidget(s)

    def card(self, title=""):
        f = QFrame()
        f.setObjectName("card")
        l = QVBoxLayout(f)
        l.setContentsMargins(22, 18, 22, 14)
        l.setSpacing(0)
        l.n = 0
        if title:
            t = QLabel(title)
            t.setObjectName("h2")
            l.addWidget(t)
            l.addSpacing(6)
        self.v.addWidget(f)
        return l

    def row(self, l, title, desc, widget):
        if l.n:
            l.addWidget(sep())
        l.n += 1
        w = make_row(title, desc, widget)
        self.__dict__.setdefault("_rows", []).append((w, title, desc, getattr(self, "_tab", -1)))   # для поиска в Modern UI
        l.addWidget(w)

    def switch(self, l, title, desc, key, on=None):
        sw = Switch(self.cfg[key])

        def tg(v):
            self.cfg[key] = v
            self.cfg.save()
            if on:
                on(v)
        sw.toggled.connect(tg)
        self.row(l, title, desc, sw)
        self.ctrl[key] = sw
        return sw

    def stepper(self, l, title, desc, key, lo, hi, step, fmt=None, on=None):
        st = Stepper(self.cfg, key, lo, hi, step, fmt, on)
        self.row(l, title, desc, st)
        self.ctrl[key] = st
        return st

    def seg(self, l, title, desc, key, options, on=None):
        sg = Segmented(options, self.cfg[key])

        def ch(v):
            self.cfg[key] = v
            self.cfg.save()
            if on:
                on(v)
        sg.changed.connect(ch)
        self.row(l, title, desc, sg)
        self.ctrl[key] = sg
        return sg

    def text(self, l, title, desc, key, width=240, placeholder="", on=None):
        e = QLineEdit(str(self.cfg[key]))
        e.setFixedWidth(width)
        e.setPlaceholderText(placeholder)

        def done():
            self.cfg[key] = e.text().strip()
            self.cfg.save()
            if on:
                on(self.cfg[key])
        e.editingFinished.connect(done)
        self.row(l, title, desc, e)
        self.ctrl[key] = e
        return e

    def sync(self):
        for k, w in self.ctrl.items():
            if isinstance(w, QLineEdit):
                w.setText(str(self.cfg[k]))
            elif isinstance(w, Switch):
                w.setChecked(self.cfg[k])
            elif isinstance(w, Stepper):
                w.sync()
            elif isinstance(w, Segmented):
                w.set(self.cfg[k])


# ============================ Главная ============================
class HomePage(Page):
    def __init__(self, win):
        super().__init__(win)
        cfg, pl, lib = self.cfg, win.player, win.lib
        self.pl, self.lib, self.rcards = pl, lib, {}
        self.scene = Scene(cfg)
        self.v.addWidget(self.scene)
        self.v.addWidget(NowCard(pl, cfg, "wide"))
        self.v.addWidget(WeatherCard(win.weather))
        self.banner = GameBanner(win)
        self.v.addWidget(self.banner)

        row = QGridLayout()
        row.setSpacing(14)
        self.t_today = StatTile("🎧", "Слушали сегодня")
        self.t_tracks = StatTile("🎵", "Треков в библиотеке")
        self.t_games = StatTile("🎮", "В играх сегодня")
        self.t_next = StatTile("🗓", "До смены сезона")
        self.tiles, self.tile_grid = (self.t_today, self.t_tracks, self.t_games, self.t_next), row
        self.set_portrait(False)
        self.v.addLayout(row)

        self.recent = QFrame()
        self.recent.setObjectName("card")
        rv = QVBoxLayout(self.recent)
        rv.setContentsMargins(22, 18, 22, 18)
        t = QLabel("Недавние игры")
        t.setObjectName("h2")
        rv.addWidget(t)
        self.strip = QHBoxLayout()
        self.strip.setSpacing(12)
        rv.addLayout(self.strip)
        self.v.addWidget(self.recent)
        self.recent.hide()

        l = self.card("Быстрые действия")
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.grp, self.chips = QButtonGroup(self), {}
        for key, name in (("auto", "🗓 Авто"), ("winter", "❄ Зима"), ("autumn", "🍂 Осень"),
                          ("spring", "🌧 Весна"), ("summer", "🌻 Лето")):
            b = tool(name, "chip", True)
            self.grp.addButton(b)
            b.clicked.connect(lambda _, k=key: self.pick(k))
            chips.addWidget(b)
            self.chips[key] = b
        chips.addStretch()
        l.addLayout(chips)
        l.addSpacing(8)
        self.switch(l, "Эффекты на рабочем столе", "Снег, листья, дождь или пыльца поверх рабочего стола", "effects")
        self.switch(l, "Мини-трактор", "Убирает снег и листья с нижнего края экрана", "tractor")
        btns = QHBoxLayout()
        b1 = tool("🚜  Вызвать трактор", "ghost")
        b1.clicked.connect(win.call_tractor)
        b2 = tool("Мини-плеер", "ghost")
        b2.clicked.connect(win.mini.toggle)
        btns.addWidget(b1)
        btns.addWidget(b2)
        btns.addStretch()
        l.addSpacing(8)
        l.addLayout(btns)
        self.v.addStretch()

        pl.tick.connect(self.stats)
        pl.loaded.connect(self.stats)
        lib.loaded.connect(self.rebuild_recent)
        lib.ready.connect(self.on_ready)
        win.watcher.started.connect(lambda _: self.rebuild_recent())
        win.watcher.ended.connect(lambda *_: self.rebuild_recent())
        self.sync()
        self.refresh()

    def set_portrait(self, on):
        super().set_portrait(on)
        cols = 2 if on else 4
        for k, t in enumerate(self.tiles):
            self.tile_grid.removeWidget(t)
            self.tile_grid.addWidget(t, k // cols, k % cols)

    def pick(self, key):
        self.cfg["season"] = key
        self.cfg.save()
        self.win.restyle()
        self.win.sync()

    def sync(self):
        super().sync()
        self.chips[self.cfg["season"]].setChecked(True)

    def rebuild_recent(self):
        while self.strip.count():
            it = self.strip.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
                it.widget().deleteLater()
        self.rcards = {}
        games = sorted(self.lib.games, key=lambda g: -g["last"])[:5]
        for g in games:
            c = GameCard(g, 104, 156)
            c.running = self.win.watcher.name == g["name"]
            c.clicked.connect(self.win.launch)
            if g["appid"] in self.lib.pm:
                c.set_cover(self.lib.pm[g["appid"]])
            self.strip.addWidget(c)
            self.rcards[g["appid"]] = c
        self.strip.addStretch()
        self.recent.setVisible(bool(games))

    def on_ready(self, aid):
        if aid in self.rcards:
            self.rcards[aid].set_cover(self.lib.pm[aid])

    def refresh(self):
        s = current_season(self.cfg)
        h = datetime.now().hour
        hello = "Доброй ночи" if h < 6 else "Доброе утро" if h < 12 else \
            "Добрый день" if h < 18 else "Добрый вечер"
        self.scene.title = f"{hello}!"
        self.scene.sub = f"{SEASON_TXT[s]}\n{date.today().strftime('%d.%m.%Y')}"
        self.stats()

    def stats(self):
        pl, w = self.pl, self.win.watcher
        self.t_today.val.setText(fmt_long(pl.today_sec()))
        self.t_tracks.val.setText(str(len(pl.tracks)))
        gsec = self.cfg["game_day"].get(date.today().isoformat(), 0) + w.elapsed()
        self.t_games.val.setText(fmt_long(gsec))
        k, d = next_season()
        self.t_next.val.setText(f"{d} дн.")
        self.t_next.cap.setText(f"🗓  До: {SEASONS[k]}")
        self.banner.refresh()


# ============================ Сезоны ============================
class SeasonPage(Page):
    def __init__(self, win):
        super().__init__(win)
        self.head("Сезоны", "Выберите атмосферу для рабочего стола и приложения. "
                            "Тонкая настройка эффектов — в разделе «Настройки».")
        g, self.grp, self.cards = QGridLayout(), QButtonGroup(self), {}
        g.setSpacing(14)
        for n, key in enumerate(("auto", "winter", "autumn", "spring", "summer")):
            c = SeasonCard(key)
            c.clicked.connect(lambda _, k=key: self.pick(k))
            self.grp.addButton(c)
            g.addWidget(c, n // 3, n % 3)
            self.cards[key] = c
        self.v.addLayout(g)
        l = self.card()
        self.switch(l, "Показывать эффекты", "Снег, листья, дождь или пыльца на рабочем столе", "effects")
        self.switch(l, "Не мешать в полноэкранных приложениях (игры, видео)",
                    "Эффекты автоматически скрываются, пока вы играете или смотрите видео", "pause_fs")
        self.v.addStretch()
        self.sync()

    def pick(self, key):
        self.cfg["season"] = key
        self.cfg.save()
        self.win.restyle()
        self.win.sync()

    def sync(self):
        super().sync()
        self.cards[self.cfg["season"]].setChecked(True)


# ============================ Музыка ============================
class MusicHero(QFrame):
    def __init__(self, pl, cfg, page):
        super().__init__()
        self.pl, self.tint = pl, None
        self.setMinimumHeight(150)
        h = QHBoxLayout(self)
        h.setContentsMargins(24, 16, 24, 16)
        h.setSpacing(22)
        h.addWidget(Cover(pl, 110, 20))
        v = QVBoxLayout()
        v.setSpacing(4)
        cap = QLabel("ПЛЕЙЛИСТ")
        cap.setObjectName("caps")
        self.title = QLabel("Моя музыка")
        self.title.setObjectName("hero")
        self.sub = QLabel("")
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        row = QHBoxLayout()
        row.setSpacing(10)
        play = tool("▶  Играть", "primary")
        shuf = tool("Вперемешку", "ghost")
        wv = tool("🌊  Моя волна", "ghost")
        wv.setMenu(page.wave_menu())
        folder = tool("📁  Папка", "ghost")
        self.sleep = tool("😴  Таймер сна", "ghost")
        play.clicked.connect(page.play_all)
        shuf.clicked.connect(page.shuffle_all)
        folder.clicked.connect(page.choose)
        m = QMenu(self.sleep)
        for txt, mins in (("Выключен", 0), ("15 минут", 15), ("30 минут", 30), ("45 минут", 45),
                          ("60 минут", 60), ("90 минут", 90)):
            a = QAction(txt, m)
            a.triggered.connect(lambda _, x=mins: pl.set_sleep(x))
            m.addAction(a)
        self.sleep.setMenu(m)
        for b in (play, shuf, wv, folder, self.sleep):
            row.addWidget(b)
        row.addStretch()
        v.addWidget(cap)
        v.addWidget(self.title)
        v.addWidget(self.sub)
        v.addStretch()
        v.addLayout(row)
        h.addLayout(v, 1)
        pl.changed.connect(self.upd)
        pl.meta.connect(lambda i: self.upd() if i == pl.i else None)

    def upd(self):
        self.tint = self.pl.tint(self.pl.i)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect()
        path = QPainterPath()
        path.addRoundedRect(r.x(), r.y(), r.width(), r.height(), 22, 22)
        p.fillPath(path, QColor(PAL["panel"]))
        c = QColor(self.tint) if self.tint else QColor(PAL["accent"])
        c.setAlpha(170 if self.tint else 90)
        g = QLinearGradient(0, 0, r.width(), r.height())
        g.setColorAt(0, c)
        c2 = QColor(c)
        c2.setAlpha(0)
        g.setColorAt(1, c2)
        p.fillPath(path, QBrush(g))


class MusicPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.cfg, self.pl, self.db, self.cur = win, win.cfg, win.player, win.db, None
        pl, cfg = self.pl, self.cfg
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 20, 28, 12)
        v.setSpacing(10)
        self.hero = MusicHero(pl, cfg, self)
        v.addWidget(self.hero)
        self.tall = NowCard(pl, cfg, "tall")
        self.tall.hide()
        v.addWidget(self.tall)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  Поиск…")
        self.plbox = QComboBox()
        self.sort = QComboBox()
        self.sort.addItems(["Как в списке", "По названию", "По исполнителю", "По длительности"])
        self.favbtn = tool("♥", "chip", True)
        self.favbtn.setToolTip("Только избранное")
        more = tool("⋯", "chip")
        m = QMenu(more)
        self.act = {}
        for key, text, fn in (("new", "Новый плейлист…", lambda: self.new_playlist()),
                              ("rename", "Переименовать…", self.rename_playlist),
                              ("delete", "Удалить плейлист", self.delete_playlist),
                              ("import", "Импорт (M3U / M3U8 / XSPF)…", self.import_files),
                              ("export", "Экспорт текущего списка…", self.export_file)):
            a = QAction(text, m)
            a.triggered.connect(lambda _, f=fn: f())
            m.addAction(a)
            self.act[key] = a
            if key == "delete":
                m.addSeparator()
        m.addSeparator()
        m.addAction("▶  Играть всё", self.play_all)
        m.addAction("Вперемешку", self.shuffle_all)
        m.addMenu(self.wave_menu())
        m.addAction("🔍  Найти дубликаты…", self.find_dupes)
        m.addAction("📁  Выбрать папку…", self.choose)
        m.addMenu(self.hero.sleep.menu()).setText("😴  Таймер сна")
        more.setMenu(m)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.plbox)
        bar.addWidget(self.sort)
        bar.addWidget(self.favbtn)
        bar.addWidget(more)
        v.addLayout(bar)
        self.tabs = QWidget()
        th = QHBoxLayout(self.tabs)
        th.setContentsMargins(0, 0, 0, 0)
        self.tab_list, self.tab_queue = tool("Треки", "chip", True), tool("Очередь", "chip", True)
        for b, q in ((self.tab_list, False), (self.tab_queue, True)):
            b.clicked.connect(lambda _, q=q: self.show_tab(q))
            th.addWidget(b, 1)
        self.tabs.hide()
        v.addWidget(self.tabs)
        self.portrait, self.queue_tab = False, False

        body = QHBoxLayout()
        body.setSpacing(14)
        self.left = QWidget()
        left = QVBoxLayout(self.left)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(4)
        hdr = QHBoxLayout()
        a1, b1 = QLabel("НАЗВАНИЕ"), QLabel("ВРЕМЯ")
        a1.setObjectName("caps")
        b1.setObjectName("caps")
        a1.setContentsMargins(70, 0, 0, 0)
        b1.setContentsMargins(0, 0, 14, 0)
        hdr.addWidget(a1)
        hdr.addStretch()
        hdr.addWidget(b1)
        left.addLayout(hdr)
        self.list = DragList()
        self.list.setObjectName("tracks")
        self.list.setMouseTracking(True)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setItemDelegate(TrackDelegate(pl, pl.toggle_fav, self.play_from_list, self.list))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.track_menu)
        self.empty = QLabel("🎵\n\nВыберите папку с музыкой\nили перетащите её в окно")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setObjectName("empty")
        left.addWidget(self.list, 1)
        left.addWidget(self.empty, 1)
        body.addWidget(self.left, 1)
        right = QWidget()
        right.setFixedWidth(310)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(12)
        self.right, self.compact = right, NowCard(pl, cfg, "compact")
        rl.addWidget(self.compact)
        rl.addWidget(QueueList(pl), 1)
        body.addWidget(right)
        v.addLayout(body, 1)

        self.reload_playlists()
        self.plbox.currentIndexChanged.connect(self.on_playlist)
        self.search.textChanged.connect(self.rebuild)
        self.sort.currentIndexChanged.connect(self.rebuild)
        self.favbtn.toggled.connect(self.rebuild)
        self.list.itemActivated.connect(lambda it: self.play_from_list(it.data(Qt.ItemDataRole.UserRole)))
        self.list.reordered.connect(lambda: QTimer.singleShot(0, self.on_reorder))
        pl.loaded.connect(self.rebuild)
        pl.scanned.connect(self.rebuild)
        pl.meta.connect(lambda _: self.list.viewport().update())
        pl.favs.connect(self.on_favs)
        pl.changed.connect(self.on_changed)
        pl.tick.connect(self.on_tick)
        pl.mp.playbackStateChanged.connect(lambda _: self.list.viewport().update())
        self.anim = QTimer(self)
        self.anim.timeout.connect(lambda: self.isVisible() and self.list.viewport().update())
        self.anim.start(80)
        self.rebuild()

    def set_portrait(self, on):
        self.portrait = on
        self.hero.setVisible(not on)
        self.tall.setVisible(on)
        self.tabs.setVisible(on)
        self.compact.setVisible(not on)
        self.sort.setVisible(not on or self.width() >= 640)
        self.layout().setContentsMargins(*((14, 14, 14, 8) if on else (28, 20, 28, 12)))
        self.right.setMinimumWidth(0 if on else 310)
        self.right.setMaximumWidth(16777215 if on else 310)
        self.show_tab(self.queue_tab)

    def show_tab(self, queue):
        self.queue_tab = queue
        self.tab_list.setChecked(not queue)
        self.tab_queue.setChecked(queue)
        self.left.setVisible(not self.portrait or not queue)
        self.right.setVisible(not self.portrait or queue)

    def wave_menu(self):
        from my_wave import MODES
        m = QMenu("🌊  Моя волна", self)
        for k, name in MODES.items():
            if k == "auto":
                m.addSeparator()
            m.addAction(("🕐  " if k == "auto" else "") + name, lambda k=k: self.pl.start_wave(k))
        m.addSeparator()
        m.addAction("🚫  Исключённые исполнители…", self.manage_excluded)
        return m

    def manage_excluded(self):
        from PySide6.QtWidgets import QDialog, QListWidget
        d = QDialog(self)
        d.setWindowTitle("Исключённые из «Моей волны»")
        d.setMinimumWidth(360)
        v = QVBoxLayout(d)
        v.addWidget(QLabel("Эти исполнители не попадают в «Мою волну». Выберите и нажмите «Вернуть»."))
        lst = QListWidget()
        lst.addItems(self.cfg["excluded"])
        v.addWidget(lst)
        back = tool("Вернуть выбранного", "chip")
        back.clicked.connect(lambda: [(self.pl.exclude_artist(i.text(), False), lst.takeItem(lst.row(i))) for i in lst.selectedItems()])
        v.addWidget(back)
        d.exec()

    def edit_tags(self, gi):
        from tagedit import TagDialog
        TagDialog(self.win, gi).exec()

    def find_dupes(self):
        from tagedit import DupDialog
        DupDialog(self.win).exec()

    def play_from_list(self, i):
        self.pl.start(i)
        self.pl.source = self.cur if not self.search.text().strip() and not self.favbtn.isChecked() else "view"

    # ---------- плейлисты ----------
    def reload_playlists(self, select=None):
        target = select if select is not None else self.cur
        self.plbox.blockSignals(True)
        self.plbox.clear()
        self.plbox.addItem("📚  Вся музыка", None)
        for pid, name in self.db.playlists():
            self.plbox.addItem("🎵  " + name, pid)
        self.plbox.setCurrentIndex(next((i for i in range(self.plbox.count())
                                         if self.plbox.itemData(i) == target), 0))
        self.plbox.blockSignals(False)
        self.cur = self.plbox.currentData()
        for k in ("rename", "delete"):
            self.act[k].setEnabled(self.cur is not None)

    def on_playlist(self, _):
        self.cur = self.plbox.currentData()
        for k in ("rename", "delete"):
            self.act[k].setEnabled(self.cur is not None)
        self.rebuild()

    def new_playlist(self):
        name, ok = QInputDialog.getText(self, "Новый плейлист", "Название:")
        if not ok:
            return None
        pid = self.db.pl_create(name)
        self.reload_playlists(select=pid)
        self.rebuild()
        return pid

    def rename_playlist(self):
        if self.cur is None:
            return
        old = self.plbox.currentText().replace("🎵  ", "", 1)
        name, ok = QInputDialog.getText(self, "Переименовать плейлист", "Название:", text=old)
        if ok and name.strip():
            self.db.pl_rename(self.cur, name)
            self.reload_playlists()
            self.rebuild()

    def delete_playlist(self):
        if self.cur is not None and QMessageBox.question(
                self, "Удалить плейлист", f"Удалить «{self.plbox.currentText()[3:]}»? Файлы музыки не затрагиваются.") \
                == QMessageBox.StandardButton.Yes:
            self.db.pl_delete(self.cur)
            self.reload_playlists(select=-1)
            self.rebuild()

    def add_to(self, pid, idxs):
        if pid is None:
            return
        self.db.pl_add(pid, [self.pl.tracks[i]["path"] for i in idxs])
        if self.cur == pid:
            self.rebuild()

    def remove_path(self, pid, path):
        self.db.pl_remove(pid, path)
        if self.cur == pid:
            self.rebuild()

    def remove_from(self, gi):
        if self.cur is not None:
            self.db.pl_remove(self.cur, self.pl.tracks[gi]["path"])
            self.rebuild()

    def import_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Импорт плейлиста", "", "Плейлисты (*.m3u *.m3u8 *.xspf)")
        last = None
        for f in files:
            entries = read_playlist(f)
            good = [e["path"] for e in entries if os.path.isfile(e["path"])]
            if not entries:
                self.win.toast.emit("Импорт плейлиста", f"{os.path.basename(f)}: треки не найдены")
                continue
            last = self.db.pl_create(os.path.splitext(os.path.basename(f))[0])
            self.db.pl_add(last, good)
            self.win.toast.emit("Плейлист импортирован", f"{os.path.basename(f)}: {len(good)} из {len(entries)} треков")
        if last:
            self.reload_playlists(select=last)
            self.rebuild()

    def export_file(self):
        pl = self.pl
        if not pl.view:
            return
        name = self.plbox.currentText()[3:] if self.cur is not None else "Моя музыка"
        path, flt = QFileDialog.getSaveFileName(self, "Экспорт плейлиста", name,
                                                "M3U8 (*.m3u8);;M3U (*.m3u);;XSPF (*.xspf)")
        if not path:
            return
        if not path.lower().endswith((".m3u", ".m3u8", ".xspf")):
            path += ".xspf" if "xspf" in flt else ".m3u8" if "m3u8" in flt else ".m3u"
        entries = [{"path": t["path"], "title": t["title"], "artist": t["artist"], "dur": t["dur"]}
                   for t in (pl.tracks[i] for i in pl.view)]
        try:
            n = write_playlist(path, entries)
            self.win.toast.emit("Плейлист экспортирован", f"{os.path.basename(path)}: {n} треков")
        except OSError as e:
            self.win.toast.emit("Не удалось сохранить плейлист", str(e))

    def track_menu(self, pos):
        it = self.list.itemAt(pos)
        if not it:
            return
        gi, pl, m, acts = it.data(Qt.ItemDataRole.UserRole), self.pl, QMenu(self), {}
        acts[m.addAction("▶   Играть")] = lambda: self.play_from_list(gi)
        acts[m.addAction("⏭   Играть следующим")] = lambda: pl.play_next(gi)
        acts[m.addAction("➕   В очередь")] = lambda: pl.add_queue(gi)
        fav = pl.is_fav(gi)
        acts[m.addAction("Убрать из избранного" if fav else "♥   В избранное")] = lambda: pl.toggle_fav(gi)
        sub = m.addMenu("Добавить в плейлист")
        path = pl.tracks[gi]["path"]
        for pid, name in self.db.playlists():
            has = path in self.db.pl_tracks(pid)                     # трек уже в плейлисте → галочка; клик убирает его
            act = sub.addAction(("✓   " if has else "      ") + name)
            acts[act] = (lambda pid=pid: self.remove_path(pid, path)) if has else (lambda pid=pid: self.add_to(pid, [gi]))
        acts[sub.addAction("＋ Новый плейлист…")] = lambda: self.add_to(self.new_playlist(), [gi])
        if self.cur is not None:
            acts[m.addAction("Убрать из плейлиста")] = lambda: self.remove_from(gi)
        m.addSeparator()
        acts[m.addAction("✏   Изменить теги…")] = lambda: self.edit_tags(gi)
        art = pl.tracks[gi]["artist"]
        if art:
            acts[m.addAction(f"🚫   «{art[:28]}» — не в «Мою волну»")] = lambda: pl.exclude_artist(art)
        a = m.exec(self.list.viewport().mapToGlobal(pos))
        if a in acts:
            acts[a]()

    def on_reorder(self):
        """Порядок строк изменён перетаскиванием — сохраняем его в SQLite."""
        if self.cur is None:
            return
        idx = [self.list.item(r).data(Qt.ItemDataRole.UserRole) for r in range(self.list.count())]
        self.db.pl_set_order(self.cur, [self.pl.tracks[i]["path"] for i in idx])
        self.pl.view = idx
        if self.pl.source == self.cur:
            self.pl.set_context(idx, self.cur)

    # ---------- список ----------
    def choose(self):
        d = QFileDialog.getExistingDirectory(self, "Папка с музыкой", self.cfg["music_dir"])
        if d:
            self.win.open_folder(d)

    def play_all(self):
        pl = self.pl
        if pl.cfg["shuffle"]:
            pl.set_shuffle(False)
        pl.start()

    def shuffle_all(self):
        self.pl.set_shuffle(True)
        self.pl.start()

    def rebuild(self, *_):
        pl, tr = self.pl, self.pl.tracks
        q, favs, k = self.search.text().strip().lower(), self.favbtn.isChecked(), self.sort.currentIndex()
        if self.cur is None:
            base = list(range(pl.lib_count))
        else:
            base = [i for i in (pl.ensure(p) for p in self.db.pl_tracks(self.cur)) if i >= 0]
        idx = [i for i in base if (not favs or pl.is_fav(i)) and
               (not q or q in (tr[i]["title"] + " " + tr[i]["artist"] + " " + tr[i]["album"]).lower())]
        if k == 1:
            idx.sort(key=lambda i: tr[i]["title"].lower())
        elif k == 2:
            idx.sort(key=lambda i: (tr[i]["artist"].lower(), tr[i]["album"].lower(), tr[i]["title"].lower()))
        elif k == 3:
            idx.sort(key=lambda i: tr[i]["dur"])
        pl.view = idx
        if pl.source == self.cur and not q and not favs:
            pl.set_context(idx, self.cur)
        can_drag = self.cur is not None and k == 0 and not q and not favs
        self.list.setDragDropMode(DragList.DragDropMode.InternalMove if can_drag else DragList.DragDropMode.NoDragDrop)
        self.list.setUpdatesEnabled(False)
        self.list.clear()
        for i in idx:
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, i)
            it.setSizeHint(QSize(0, 62))
            self.list.addItem(it)
        self.list.setUpdatesEnabled(True)
        total = sum(tr[i]["dur"] for i in idx) // 1000
        folder = os.path.basename(self.cfg["music_dir"].rstrip("\\/")) if self.cfg["music_dir"] else ""
        self.hero.title.setText(self.plbox.currentText()[3:] if self.cur is not None else (folder or "Моя музыка"))
        self.hero.sub.setText(f"{len(idx)} треков" + (f" · {fmt_long(total)}" if total else "") +
                              ("\nПеретаскивайте строки, чтобы менять порядок" if can_drag else
                               (f"\n{self.cfg['music_dir']}" if self.cfg["music_dir"] and self.cur is None else "")))
        self.list.setVisible(bool(idx))
        self.empty.setVisible(not idx)
        self.empty.setText("🎵\n\nВыберите папку с музыкой\nили перетащите её в окно" if not tr else
                           "В плейлисте пока пусто.\nПравый клик по треку → «Добавить в плейлист»"
                           if self.cur is not None and not base else "Ничего не найдено")

    def on_favs(self):
        if self.favbtn.isChecked():
            self.rebuild()
        else:
            self.list.viewport().update()

    def on_changed(self):
        self.list.viewport().update()               # только подсветка играющего: прокрутку списка не трогаем

    def on_tick(self):
        left = self.pl.sleep_left()
        self.hero.sleep.setText(f"😴  {left // 60 + 1} мин" if left else "😴  Таймер сна")


# ============================ Игры ============================
class GamesPage(Page):
    def __init__(self, win):
        super().__init__(win)
        self.lib, self.cards = win.lib, {}
        self.head("Игры", "Библиотека Steam, свои игры и игровой режим: во время игры эффекты прячутся, "
                          "музыка приглушается, а Discord показывает, во что вы играете.")
        row = QHBoxLayout()
        row.setSpacing(14)
        self.t_today = StatTile("🎮", "Сегодня в играх")
        self.t_steam = StatTile("🕹", "Всего в Steam")
        self.t_top = StatTile("🏆", "Больше всего играли")
        for t in (self.t_today, self.t_steam, self.t_top):
            row.addWidget(t)
        self.v.addLayout(row)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.v.addWidget(self.status)
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  Найти игру…")
        self.sort = QComboBox()
        self.sort.addItems(["Недавние", "По времени игры", "По алфавиту"])
        add = tool("＋  Добавить игру", "primary")
        add.clicked.connect(self.add_game)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.sort)
        bar.addWidget(add)
        self.v.addLayout(bar)
        c1 = QLabel("STEAM")
        c1.setObjectName("caps")
        self.v.addWidget(c1)
        self.steam_grid = GameGrid()
        self.v.addWidget(self.steam_grid)
        self.my_title = QLabel("МОИ ИГРЫ")
        self.my_title.setObjectName("caps")
        self.v.addWidget(self.my_title)
        self.my_grid = GameGrid()
        self.v.addWidget(self.my_grid)
        self.v.addStretch()
        self.search.textChanged.connect(self.rebuild)
        self.sort.currentIndexChanged.connect(self.rebuild)
        self.lib.loaded.connect(self.rebuild)
        self.lib.ready.connect(self.on_ready)
        win.watcher.started.connect(lambda _: self.mark())
        win.watcher.ended.connect(lambda *_: self.mark())
        win.player.tick.connect(self.stats)
        self.rebuild()

    def card_for(self, g):
        c = GameCard(g)
        c.running = self.win.watcher.name == g["name"]
        c.clicked.connect(self.win.launch)
        pm = self.lib.pm.get(g.get("appid", ""))
        if pm:
            c.set_cover(pm)
        return c

    def rebuild(self, *_):
        lib, cfg = self.lib, self.cfg
        q, k = self.search.text().strip().lower(), self.sort.currentIndex()
        games = [g for g in lib.games if q in g["name"].lower()]
        games.sort(key=(lambda g: -g["last"]) if k == 0 else (lambda g: -g["minutes"]) if k == 1
                   else (lambda g: g["name"].lower()))
        self.cards, cards = {}, []
        for g in games:
            c = self.card_for(g)
            self.cards[g["appid"]] = c
            cards.append(c)
        self.steam_grid.set_cards(cards)
        mine = []
        for g in cfg["games"]:
            if q in g["name"].lower():
                gg = {"src": "custom", "name": g["name"], "exe": g["exe"], "appid": "",
                      "minutes": cfg["game_stats"].get(g["name"], 0) // 60, "last": 0}
                c = self.card_for(gg)
                c.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                c.customContextMenuRequested.connect(lambda pos, c=c, g=g: self.menu(c, pos, g))
                mine.append(c)
        self.my_grid.set_cards(mine)
        self.my_title.setVisible(True)
        self.status.setText(
            (f"Steam: {lib.steam} · игр найдено: {len(lib.games)}" if lib.steam else
             "Steam не найден — добавьте игры вручную кнопкой «Добавить игру» (правый клик по карточке — удалить).")
            + ("" if cfg["games"] else "   Пока нет своих игр."))
        self.stats()

    def menu(self, card, pos, g):
        m = QMenu(self)
        a = m.addAction("Удалить из списка")
        if m.exec(card.mapToGlobal(pos)) == a:
            self.cfg["games"] = [x for x in self.cfg["games"] if x["exe"] != g["exe"]]
            self.cfg.save()
            self.rebuild()

    def add_game(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите .exe игры", "", "Приложения (*.exe)")
        if path:
            name = os.path.splitext(os.path.basename(path))[0]
            if not any(x["exe"] == path for x in self.cfg["games"]):
                self.cfg["games"].append({"name": name, "exe": path})
                self.cfg.save()
                self.rebuild()

    def on_ready(self, aid):
        if aid in self.cards:
            self.cards[aid].set_cover(self.lib.pm[aid])

    def mark(self):
        for g in (self.steam_grid, self.my_grid):
            for c in g.cards:
                c.running = self.win.watcher.name == c.game["name"]
                c.update()

    def stats(self):
        w, cfg = self.win.watcher, self.cfg
        gsec = cfg["game_day"].get(date.today().isoformat(), 0) + w.elapsed()
        self.t_today.val.setText(fmt_long(gsec))
        total = sum(g["minutes"] for g in self.lib.games)
        self.t_steam.val.setText(f"{total // 60} ч")
        top = max(self.lib.games, key=lambda g: g["minutes"], default=None)
        self.t_top.val.setText(top["name"][:16] + ("…" if len(top["name"]) > 16 else "") if top and top["minutes"] else "—")


# ============================ Трактор ============================
# ============================ Настройки ============================
SEASON_OPTS = [("winter", "Зима"), ("autumn", "Осень"), ("spring", "Весна"), ("summer", "Лето")]


TUYA_HELP = (
    "<ol style='margin-left:-18px'>"
    "<li>Убедитесь, что лента добавлена в приложение <b>Smart Life</b> и там работает.</li>"
    "<li>Зарегистрируйтесь на <a href='https://iot.tuya.com'>iot.tuya.com</a> (бесплатно). Откройте <b>Cloud → Development → Create Cloud Project</b>: "
    "Industry — <i>Smart Home</i>, Development Method — <i>Smart Home</i>, Data Center — как у вашего аккаунта Smart Life "
    "(Я → настройки → «Аккаунт и безопасность» → «Регион»; для Европы <i>Central Europe</i>).</li>"
    "<li>Подпишитесь на сервисы <b>IoT Core</b> и <b>Authorization Token Management</b> (бесплатно).</li>"
    "<li>В проекте: <b>Devices → Link Tuya App Account → Add App Account</b>, отсканируйте QR-код в Smart Life "
    "(значок сканера в «Я»), выберите «Автоматическая привязка». Лента появится в списке.</li>"
    "<li>На вкладке <b>Overview</b> скопируйте <i>Access ID</i> и <i>Access Secret</i> (никому их не показывайте).</li>"
    "<li>В консоли: <code>py -m pip install tinytuya</code>, затем <code>py -m tinytuya wizard</code>. Введите Access ID и Access Secret, "
    "ID любого устройства из списка, регион (<code>eu</code> — Центральная Европа, <code>eu-w</code> — Западная, <code>us</code>, <code>sg</code>), "
    "на «Download DP Name mappings?» и «Poll local devices?» ответьте <code>Y</code>.</li>"
    "<li>В папке, где запускали консоль (обычно <code>C:\\Users\\ваше_имя</code>), появится <b>devices.json</b>. "
    "Нажмите «Импортировать devices.json…» выше и выберите его.</li>"
    "</ol>"
    "<p>Закройте Smart Life на телефоне, пока работает подсветка: часть лент принимает одно локальное подключение. "
    "Файлы devices.json и tinytuya.json содержат ключи: не публикуйте их.</p>")


class SettingsPage(Page):
    TABS = ["Основные", "Эффекты", "Музыка", "Клавиши", "Виджеты", "Игры", "Discord", "Свет", "Телефон", "Система"]
    LAYOUT = [["main_0", "main_1"],
              ["fx_0", "fx_1", "fx_2", "tractor", "widgets_4"],
              ["music_0", "mini_0"],
              ["keys_0"],
              ["widgets_0", "widgets_1", "widgets_2", "widgets_3"],
              ["games_0"],
              ["games_1"],
              ["light_0", "light_1", "light_2"],
              ["phone"],
              ["system_0", "system_1", "main_2"]]

    def __init__(self, win):
        super().__init__(win)
        self.head("Настройки")
        grid, self.tabgrp, self.pages_ = QGridLayout(), QButtonGroup(self), []
        grid.setSpacing(8)
        self.stack = QStackedWidget()
        for i, name in enumerate(self.TABS):
            b = tool(name, "chip", True)
            b.clicked.connect(lambda _, i=i: self.switch_tab(i))
            self.tabgrp.addButton(b)
            grid.addWidget(b, i // 5, i % 5)
        self.v.addLayout(grid)
        self.v.addWidget(self.stack)
        v0 = self.v
        for self._tab, keys in enumerate(self.LAYOUT):
            sec = QWidget()
            lay = QVBoxLayout(sec)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(14)
            self.v = lay                                    # card() добавляет карточки в текущую вкладку
            for k in keys:
                (self._phone if k == "phone" else getattr(self, "_card_" + k))()
            lay.addStretch()
            self.stack.addWidget(sec)
            self.pages_.append(sec)
        self.v = v0
        v0.addStretch()
        self.tabgrp.buttons()[0].setChecked(True)
        self.switch_tab(0)
        win.weather.updated.connect(self.set_weather)
        win.lib.loaded.connect(self.set_steam)
        win.discord.status.connect(self.set_dstatus)
        self.sync()
        self.set_dstatus(win.dstatus)
        self.set_steam()

    def switch_tab(self, i):
        for k, sec in enumerate(self.pages_):               # высота вкладки = её содержимое
            sec.setSizePolicy(QSizePolicy.Policy.Preferred if k == i else QSizePolicy.Policy.Ignored,
                              QSizePolicy.Policy.Preferred if k == i else QSizePolicy.Policy.Ignored)
        self.stack.setCurrentIndex(i)
        self.stack.updateGeometry()

    # ---------- вкладки ----------
    def _card_main_0(self):
        win, cfg = self.win, self.cfg
        l = self.card("Оформление")
        self.seg(l, "Интерфейс", "Classic — привычный вид, Modern — новое оформление (переключается сразу, музыка не прерывается)",
                 "ui_mode", [("classic", "Classic"), ("modern", "Modern")], lambda v: win.apply_ui_mode(v))
        self.seg(l, "Тема", "«Сезонная» меняет цвета приложения вместе со временем года", "theme",
                 [(v, k) for k, v in THEMES.items()], lambda _: win.restyle())

    def _card_main_1(self):
        win, cfg = self.win, self.cfg
        l = self.card("Запуск")
        self.switch(l, "Запускать вместе с Windows", "Сразу сворачивается в трей", "autostart", set_autostart)
        self.switch(l, "Включать музыку при запуске", "", "autoplay")
        self.switch(l, "Помнить последний трек", "", "resume")
        self.switch(l, "Запоминать положение и размер окон",
                    "Главное окно, мини-плеер и виджеты возвращаются на своё место (учитывается монитор)",
                    "remember_geom")

    def _card_main_2(self):
        win, cfg = self.win, self.cfg
        l = self.card("Данные")
        b = tool("Сбросить настройки", "ghost")
        b.clicked.connect(self.reset)
        self.row(l, "Сбросить настройки", "Избранное, плейлисты, игры и статистика сохранятся", b)
        from version import VERSION
        about = QLabel(f"Seasons Desktop {VERSION} · Пробел — пауза · Ctrl+←/→ — трек · Ctrl+F — поиск по музыке")
        about.setObjectName("muted")
        about.setWordWrap(True)
        l.addWidget(about)

    def _card_fx_0(self):
        win, cfg = self.win, self.cfg
        l = self.card("Эффекты на рабочем столе")
        self.stepper(l, "Плотность частиц", "Сколько снежинок, листьев или капель", "density", 10, 100, 10, lambda v: f"{v}%")
        self.stepper(l, "Скорость частиц", "Как быстро всё падает и летает", "speed", 10, 100, 10, lambda v: f"{v}%")
        self.stepper(l, "Ветер", "Сносит частицы влево или вправо", "wind", 0, 100, 5,
                     lambda v: "нет" if v == 50 else ("← " if v < 50 else "→ ") + f"{abs(v - 50) * 2}%")
        self.stepper(l, "Прозрачность", "Насколько заметны эффекты", "opacity", 20, 100, 10, lambda v: f"{v}%")
        self.stepper(l, "Высота сугробов", "Максимум снега и листьев у нижнего края", "pile_max", 10, 80, 10,
                     lambda v: f"{v} px")
        self.seg(l, "Частота кадров", "Меньше кадров — легче для ПК", "fps",
                 [(20, "20"), (30, "30"), (45, "45"), (60, "60")])
        self.switch(l, "Эффекты по погоде", "Если за окном дождь или снег — на рабочем столе тоже", "weather_fx")

    def _card_fx_1(self):
        win, cfg = self.win, self.cfg
        l = self.card("Погода")
        self.city = QLineEdit(cfg["city"])
        self.city.setPlaceholderText("Ваш город, например Amsterdam")
        self.city.setFixedWidth(220)
        ok = tool("Применить", "primary")
        ok.clicked.connect(self.apply_city)
        self.city.returnPressed.connect(self.apply_city)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.city)
        h.addWidget(ok)
        self.row(l, "Город", "Для погоды, виджетов и расчёта рассвета/заката (маскот)", w)
        self.wstat = QLabel("")
        self.wstat.setObjectName("rd")
        l.addWidget(self.wstat)
        self.seg(l, "Единицы", "Температура", "units", [("c", "°C"), ("f", "°F")], lambda _: win.weather.refresh())

    def _card_fx_2(self):
        win, cfg = self.win, self.cfg
        l = self.card("Сезонный скринсейвер")
        self.switch(l, "Включать скринсейвер после простоя",
                    "Определяется по вводу (GetLastInputInfo). Не включается при блокировке экрана, "
                    "системном скринсейвере, играх и полноэкранных приложениях", "saver")
        self.stepper(l, "Простой до запуска", "Минут без мыши и клавиатуры", "saver_min", 1, 120, 1, lambda v: f"{v} мин")
        self.seg(l, "Какой сезон показывать", "", "saver_mode",
                 [("current", "Текущий"), ("random", "Случайный"), ("selected", "Выбранный")])
        self.seg(l, "Выбранный сезон", "Работает в режиме «Выбранный»", "saver_season", SEASON_OPTS)
        self.stepper(l, "Затемнение фона", "", "saver_dim", 0, 90, 10, lambda v: f"{v}%")
        t = tool("Проверить сейчас", "ghost")
        t.clicked.connect(lambda: win.saver.start(test=True))
        self.row(l, "Проверка", "Любое движение мыши или нажатие клавиши закрывает скринсейвер", t)

    def _card_music_0(self):
        win = self.win
        l = self.card("Воспроизведение")
        self.switch(l, "Плавное нарастание громкости", "При смене трека", "fade")
        self.switch(l, "Выравнивание громкости", "Громкие записи приглушаются, чтобы треки звучали одинаково (анализ в фоне)", "normalize",
                    lambda _: win.player._ramp_gain())
        self.stepper(l, "Кроссфейд", "Плавный переход между треками, секунды; 0 — выключен", "crossfade", 0, 12, 1,
                     lambda v: f"{v} с" if v else "выкл")
        self.switch(l, "Уведомление о новом треке", "Всплывает с обложкой, когда окно свёрнуто", "notify_track")
        self.switch(l, "Тексты песен из интернета", "Ищутся по названию и исполнителю через LRCLIB (lrclib.net)", "lyrics_online",
                    lambda _: (win.lyrics.mem.clear(), win.full.lyr.load()))
        self.switch(l, "Восстанавливать очередь после перезапуска",
                    "Пользовательская очередь («Играть следующим», «В очередь») сохраняется в SQLite", "restore_queue",
                    lambda v: win.save_queue())
        self.dev = QComboBox()
        self.dev.addItem("Системное по умолчанию")
        self.dev.addItems([d.description() for d in QMediaDevices.audioOutputs()])
        self.dev.currentIndexChanged.connect(self.set_dev)
        self.row(l, "Устройство вывода", "Куда играет музыка", self.dev)
        b = tool("Очистить очередь", "ghost")
        b.clicked.connect(lambda: win.player.set_queue([]))
        self.row(l, "Очередь", "Убирает все добавленные вручную треки", b)
        info = QLabel("Плейлисты хранятся в локальной базе SQLite. Импорт и экспорт M3U / M3U8 / XSPF — "
                      "в меню «⋯» на странице «Музыка».")
        info.setObjectName("rd")
        info.setWordWrap(True)
        l.addWidget(info)

    def _card_mini_0(self):
        win, cfg = self.win, self.cfg
        l = self.card("Мини-плеер")
        self.stepper(l, "Прозрачность", "30–100%", "mini_opacity", 30, 100, 5, lambda v: f"{v}%", lambda _: win.mini.apply())
        self.switch(l, "Click-through", "Клики проходят сквозь окно. Зажмите Ctrl+Alt, чтобы снова управлять им",
                    "mini_click", lambda _: win.mini.apply())
        self.preset = Segmented([(85, "Small"), (100, "Medium"), (130, "Large")], cfg["mini_scale"])
        self.preset.changed.connect(self.set_preset)
        self.row(l, "Размер", "Пресеты для любого DPI", self.preset)
        self.stepper(l, "Масштаб", "Произвольный масштаб 75–200%", "mini_scale", 75, 200, 5, lambda v: f"{v}%",
                     lambda v: (self.preset.set(v), win.mini.apply()))
        self.switch(l, "Прилипание к краям", "Магнит к границам рабочей области (порог 20 px, учитывает мониторы)",
                    "mini_magnet")
        b = tool("Показать / скрыть", "ghost")
        b.clicked.connect(win.mini.toggle)
        self.row(l, "Мини-плеер", "Положение и размер запоминаются", b)

    def _card_keys_0(self):
        win, cfg = self.win, self.cfg
        l = self.card("Горячие клавиши")
        self.switch(l, "Глобальные горячие клавиши", "Работают поверх игр. Медиа-клавиши клавиатуры включаются вместе с ними",
                    "hotkeys", lambda _: self.after_keys())
        self.keycaps = {}
        km = win.hk.keymap()
        for name, title in ACTION_NAMES.items():
            cap = KeyCapture(km.get(name, ""))
            cap.entered.connect(lambda s, n=name: self.set_key(n, s))
            self.keycaps[name] = cap
            self.row(l, title, "", cap)
        self.keywarn = QLabel("")
        self.keywarn.setObjectName("rd")
        self.keywarn.setWordWrap(True)
        l.addWidget(self.keywarn)
        b = tool("Сбросить к значениям по умолчанию", "ghost")
        b.clicked.connect(self.reset_keys)
        self.row(l, "Сброс", "Нажмите на поле и введите комбинацию · Backspace — очистить · Esc — отмена", b)

    def _card_widgets_0(self):
        win, cfg = self.win, self.cfg
        ap = lambda *_: win.widgets.apply()
        l = self.card("Виджеты рабочего стола")
        self.switch(l, "Режим перемещения", "Показывает рамки, виджеты можно таскать. Без него они пропускают клики; "
                       "зажмите Ctrl+Alt, чтобы двигать временно", "w_edit", ap)

    def _card_widgets_1(self):
        win, cfg = self.win, self.cfg
        ap = lambda *_: win.widgets.apply()
        l = self.card("Часы, секундомер, таймер")
        self.switch(l, "Показывать", "", "w_clock", ap)
        self.seg(l, "Режим", "", "w_clock_mode", [("clock", "Часы"), ("clock_date", "Часы + дата"),
                                                 ("stopwatch", "Секундомер"), ("countdown", "Таймер")], ap)
        self.stepper(l, "Обратный отсчёт", "Длительность таймера", "w_clock_cd", 1, 180, 5, lambda v: f"{v} мин", ap)

    def _card_widgets_2(self):
        win, cfg = self.win, self.cfg
        ap = lambda *_: win.widgets.apply()
        l = self.card("Погода, валюты и акции")
        self.switch(l, "Погода", "Плитка с текущей погодой; клик — подробности", "w_weather", ap)
        self.switch(l, "Курсы валют", "open.er-api.com (запасной — frankfurter.app), кэш 1 час", "w_rates", ap)
        self.text(l, "Базовая валюта", "", "rates_base", 120, "EUR", ap)
        self.text(l, "Валюты (до 3)", "Через запятую", "rates_list", 200, "USD,GBP,PLN", ap)
        self.switch(l, "Акции", "Yahoo Finance (запасной — Stooq), кэш 10 минут", "w_stocks", ap)
        self.text(l, "Тикеры (до 3)", "Через запятую", "stocks_list", 200, "AAPL,NVDA,TSLA", ap)

    def _card_widgets_3(self):
        win, cfg = self.win, self.cfg
        ap = lambda *_: win.widgets.apply()
        l = self.card("Система")
        self.switch(l, "Системный монитор", "CPU, RAM, GPU (NVIDIA), VRAM, температуры. Нет датчика — «—»", "w_sys", ap)
        self.switch(l, "Сетевой трафик", "Скорость и график за 60 секунд", "w_net", ap)
        self.switch(l, "Учёт времени за ПК", "Сводка за сегодня (нужно включить учёт во вкладке «Система»)", "w_time", ap)

    def _card_widgets_4(self):
        win, cfg = self.win, self.cfg
        ap = lambda *_: win.widgets.apply()
        l = self.card("Маскот")
        self.switch(l, "Живой маскот в меню", "Реагирует на время суток, погоду, музыку и усталость", "mascot_live")
        self.stepper(l, "Устаёт через", "Часов непрерывной работы за ПК", "tired_h", 1, 12, 1, lambda v: f"{v} ч")

    def _card_games_0(self):
        win, cfg = self.win, self.cfg
        l = self.card("Игровой режим")
        self.switch(l, "Включить игровой режим", "Подстраивать приложение под запущенную игру", "game_mode")
        self.switch(l, "Прятать эффекты во время игры", "Рабочий стол не отвлекает и не грузит ПК", "game_hide_fx")
        self.seg(l, "Музыка во время игры", "Что делать с плеером, когда игра запущена", "game_music",
                 [("keep", "Не трогать"), ("duck", "Приглушить"), ("pause", "Пауза")])
        self.stepper(l, "Напоминание о перерыве", "Уведомление, если играете без остановки", "break_min", 0, 240, 15,
                     lambda v: "выкл" if v == 0 else f"{v} мин")
        self.steam_lbl = QLabel("")
        self.steam_lbl.setObjectName("rd")
        self.steam_lbl.setWordWrap(True)
        l.addWidget(self.steam_lbl)

    def _card_games_1(self):
        win, cfg = self.win, self.cfg
        l = self.card("Discord")
        self.switch(l, "Статус в Discord (Rich Presence)", "Показывает, какой трек слушаете и во что играете",
                    "discord", lambda _: win.presence())
        self.appid = QLineEdit(str(cfg["discord_app_id"]))
        self.appid.setPlaceholderText("Application ID")
        self.appid.setFixedWidth(220)
        how = tool("Как получить?", "ghost")
        how.clicked.connect(self.how_discord)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.appid)
        h.addWidget(how)
        self.appid.editingFinished.connect(self.save_appid)
        self.row(l, "Application ID", "Создайте приложение на discord.com/developers", w)
        self.seg(l, "Что показывать", "Трек, игру или всё сразу (игра + «играю уже N мин»)", "discord_mode",
                 [("music", "Трек"), ("game", "Игра"), ("both", "Оба")], lambda _: win.presence())
        self.switch(l, "Обложка трека", "Ищется по названию и исполнителю через Deezer — туда уходят только они",
                    "discord_cover", lambda _: win.presence())
        self.switch(l, "Кнопка «Найти трек»", "Друзья смогут открыть трек в Deezer или найти его на YouTube",
                    "discord_buttons", lambda _: win.presence())
        self.switch(l, "Показывать паузу", "На паузе статус остаётся 5 минут, затем исчезает", "discord_pause",
                    lambda _: win.presence())
        self.dlbl = QLabel("")
        self.dlbl.setObjectName("rd")
        l.addWidget(self.dlbl)

    def _card_system_0(self):
        win = self.win
        from version import VERSION
        l = self.card("Обновления")
        chk = tool("Проверить", "chip")
        chk.clicked.connect(lambda: win.updater.check(True))
        self.row(l, f"Версия {VERSION}", "Новые версии берутся из GitHub Releases, установка одним нажатием", chk)
        self.switch(l, "Проверять обновления автоматически", "Раз в сутки после запуска", "auto_update")
        wn = tool("Показать", "chip")
        wn.clicked.connect(lambda: win.updater.whats_new(True))
        self.row(l, "Что нового", "Описание текущей версии", wn)

    def _card_system_1(self):
        win = self.win
        from version import VERSION
        l = self.card("Учёт времени за компьютером")
        self.switch(l, "Вести учёт времени", "Сколько вы работали, играли и слушали музыку. По умолчанию выключено",
                    "track_time")
        self.stepper(l, "Считать простоем после", "Минут без ввода — время не засчитывается", "idle_min", 1, 30, 1,
                     lambda v: f"{v} мин")
        self.switch(l, "Браузеры считать работой", "Иначе они попадают в категорию «Браузер»", "browser_work")
        self.text(l, "Программы для «Работы»", "Имена процессов через запятую", "work_apps", 300)
        b = tool("Экспорт в CSV…", "ghost")
        b.clicked.connect(self.export_csv)
        self.row(l, "Экспорт статистики", "Таблица по дням, категориям и программам", b)
        note = QLabel("Приватность: всё хранится только на этом компьютере в локальной базе. Сохраняются только имена "
                      "процессов (без заголовков окон), в сеть ничего не отправляется.")
        note.setObjectName("rd")
        note.setWordWrap(True)
        l.addWidget(note)

    def _card_tractor(self):
        win, cfg = self.win, self.cfg
        l = self.card("🚜  Трактор")
        self.prev = TractorPreview(cfg)
        l.addWidget(self.prev)
        l.addSpacing(8)
        self.switch(l, "Трактор включён", "Мини-трактор сгребает снег зимой и убирает листья осенью, выезжая на нижний край экрана", "tractor")
        self.seg(l, "Режим", "Когда трактору выезжать на работу", "tractor_mode",
                 [("auto", "По необходимости"), ("patrol", "Патруль"), ("manual", "По кнопке")])
        self.stepper(l, "Размер", "Масштаб трактора на экране", "tractor_size", 50, 200, 10,
                     lambda v: f"{v}%", lambda _: self.prev.update())
        self.stepper(l, "Скорость", "Как быстро он ездит", "tractor_speed", 30, 250, 10, lambda v: f"{v}%")
        self.switch(l, "Дымок из трубы", "Небольшая анимация выхлопа", "tractor_smoke", lambda _: self.prev.update())
        box = QWidget()
        crow = QHBoxLayout(box)
        crow.setContentsMargins(0, 0, 0, 0)
        crow.setSpacing(6)
        self.grp, self.dots = QButtonGroup(self), {}
        for c in TRACTOR_COLORS:
            d = ColorDot(c)
            d.clicked.connect(lambda _, c=c: self.set_color(c))
            self.grp.addButton(d)
            crow.addWidget(d)
            self.dots[c] = d
        self.row(l, "Цвет", "Цвет трактора", box)
        call = tool("🚜  Вызвать", "chip")
        call.clicked.connect(win.call_tractor)
        self.row(l, "Вызвать трактор сейчас", "Выехать на работу прямо сейчас", call)

    def set_color(self, c):
        self.cfg["tractor_color"] = c
        self.cfg.save()
        self.prev.update()

    def set_light_device_enabled(self, index, enabled):
        devices = self.cfg.get("light_devices") or []

        if 0 <= index < len(devices):
            devices[index]["enabled"] = bool(enabled)

            self.cfg["light_devices"] = devices
            self.cfg.save()

            if not enabled:
                self.win.light.start()
                self.win.light.q.put((
                    "device_off",
                    devices[index].get("id"),
                ))
            else:
                self.win.light.refresh()

    def refresh_light_devices(self):
        if not hasattr(self, "light_devices_layout"):
            return

        while self.light_devices_layout.count():
            item = self.light_devices_layout.takeAt(0)
            widget = item.widget()

            if widget:
                widget.deleteLater()

        devices = self.cfg.get("light_devices") or []

        if not devices:
            note = QLabel(
                "Устройства ещё не импортированы. "
                "Можно импортировать devices.json из TinyTuya."
            )
            note.setObjectName("muted")
            note.setWordWrap(True)
            self.light_devices_layout.addWidget(note)
            return

        for index, device in enumerate(devices):
            checkbox = QCheckBox(
                device.get("name") or device.get("id", "Tuya")
            )
            checkbox.setChecked(
                bool(device.get("enabled", True))
            )

            checkbox.toggled.connect(
                lambda checked, i=index:
                    self.set_light_device_enabled(i, checked)
            )

            self.light_devices_layout.addWidget(checkbox)

    def _card_light_0(self):
        win, cfg = self.win, self.cfg
        l = self.card("💡  Подсветка под обложку (Tuya / Smart Life)")

        self.switch(
            l,
            "Цвет всех выбранных устройств под обложку трека",
            "LED-лента и RGB-лампы получают один и тот же цвет; "
            "без обложки берётся цвет сезона",
            "light_on",
            lambda _: win.light.refresh(),
        )

        self.light_status = QLabel("")
        self.light_status.setObjectName("muted")
        self.light_status.setWordWrap(True)
        self.row(l, "Состояние", "", self.light_status)

        imp = tool("📂  Импортировать devices.json…", "chip")
        imp.clicked.connect(self.import_tuya)

        test = tool("✨  Проверить", "chip")
        test.clicked.connect(win.light.test)

        box = QWidget()
        bl = QHBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(imp)
        bl.addWidget(test)

        self.row(
            l,
            "Подключение",
            "Импорт добавляет все найденные RGB-устройства",
            box,
        )

        self.light_devices_box = QWidget()
        self.light_devices_layout = QVBoxLayout(self.light_devices_box)
        self.light_devices_layout.setContentsMargins(0, 0, 0, 0)
        self.light_devices_layout.setSpacing(5)

        self.row(
            l,
            "Индивидуальное включение",
            "Отметьте устройства, которыми должна управлять подсветка",
            self.light_devices_box,
        )

        self.refresh_light_devices()

        win.light.status.connect(self.set_light_status)
        self.set_light_status(win.light.state)

    def _card_light_1(self):
        win, cfg = self.win, self.cfg
        l = self.card("Поведение света")
        self.stepper(l, "Яркость", "Яркость ленты в процентах", "light_bright", 5, 100, 5, lambda v: f"{v}%",
                     lambda _: win.light.refresh())
        self.seg(l, "Режим яркости", "Постоянная или мягче вечером и ночью", "light_mode",
                 [("fixed", "Постоянная"), ("time", "По времени суток")], lambda _: win.light.refresh())
        self.seg(l, "Несколько устройств", "Красить одновременно или по очереди (бегущая волна света)", "light_sync",
                 [("parallel", "Одновременно"), ("sequence", "По очереди")])
        self.switch(l, "Приглушать на паузе", "На паузе яркость падает до 30%", "light_pause_dim", lambda _: win.light.refresh())
        self.stepper(l, "Выключать после паузы", "Через сколько минут паузы лента гаснет; 0 — не выключать", "light_off_min", 0, 60, 1,
                     lambda v: f"{v} мин" if v else "никогда")

    def _card_light_2(self):
        l = self.card("Как получить devices.json")
        steps = QLabel(TUYA_HELP)
        steps.setWordWrap(True)
        steps.setTextFormat(Qt.TextFormat.RichText)
        steps.setOpenExternalLinks(True)
        steps.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.LinksAccessibleByMouse)
        l.addWidget(steps)

    def set_light_status(self, state):
        from tuya_light import STATUS_TEXT
        self.light_status.setText(
            STATUS_TEXT.get(state, state)
        )

    def import_tuya(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from tuya_light import parse_devices

        path, _ = QFileDialog.getOpenFileName(
            self,
            "devices.json",
            os.path.expanduser("~"),
            "devices.json (*.json)",
        )

        if not path:
            return

        try:
            found = parse_devices(path)
        except Exception as error:
            QMessageBox.warning(
                self,
                "Подсветка",
                f"Не удалось прочитать файл:\n{error}",
            )
            return

        if not found:
            QMessageBox.warning(
                self,
                "Подсветка",
                "В файле не найдено ни одной RGB-лампы "
                "или цветной LED-ленты с локальным ключом.",
            )
            return

        previous = {
            device.get("id"): device
            for device in (self.cfg.get("light_devices") or [])
        }

        devices = []
        missing_ip = []

        for device in found:
            item = dict(device)
            old = previous.get(item["id"], {})

            item["enabled"] = old.get("enabled", True)
            item["ver"] = item.get("ver") or old.get("ver", 0)

            if not item.get("ip"):
                missing_ip.append(
                    item.get("name", item["id"])
                )

            devices.append(item)

        self.cfg["light_devices"] = devices

        # Старые одиночные поля оставляем для совместимости.
        # Если найдена LED-лента, она остаётся основным legacy-устройством.
        legacy = next(
            (
                device for device in devices
                if "лент" in device.get("name", "").lower()
            ),
            devices[0],
        )

        self.cfg["light_id"] = legacy["id"]
        self.cfg["light_key"] = legacy["key"]
        self.cfg["light_ver"] = legacy["ver"]
        self.cfg["light_ip"] = legacy.get("ip", "")

        self.cfg.save()

        self.refresh_light_devices()
        self.sync()
        self.win.light.refresh()

        message = (
            f"Импортировано устройств: {len(devices)}. "
            "Все устройства отмечены для управления одним цветом."
        )

        if missing_ip:
            message += (
                "\nНет IP-адреса у: "
                + ", ".join(missing_ip)
                + ". Выполните «py -m tinytuya scan» "
                "и повторите импорт."
            )

        QMessageBox.information(
            self,
            "Подсветка",
            message,
        )

    def _phone(self):
        from remote.ui import PhonePanel
        self.phone = PhonePanel(self, self.win)

    # ---------- обработчики ----------
    def set_preset(self, v):
        self.cfg["mini_scale"] = v
        self.cfg.save()
        self.ctrl["mini_scale"].sync()
        self.win.mini.apply()

    def after_keys(self):
        res = self.win.hk.reload()
        bad = [ACTION_NAMES[n] for n, ok in res.items() if not ok]
        self.keywarn.setText("⚠ Не удалось занять (используется системой или другой программой): " + ", ".join(bad)
                             if bad else "")

    def set_key(self, name, seq):
        seq = QKeySequence(seq).toString(QKeySequence.SequenceFormat.PortableText) if seq else ""
        km = self.win.hk.keymap()
        other = next((n for n, s in km.items() if n != name and seq and s and
                      QKeySequence(s).toString(QKeySequence.SequenceFormat.PortableText) == seq), None)
        if other:
            QMessageBox.warning(self, "Конфликт", f"Комбинация {seq} уже назначена на «{ACTION_NAMES[other]}».")
            self.keycaps[name].set_seq(km.get(name, ""))
            return
        self.cfg["hotkey_map"][name] = seq
        self.keycaps[name].set_seq(seq)
        self.cfg.save()
        self.after_keys()

    def reset_keys(self):
        self.cfg["hotkey_map"] = {}
        self.cfg.save()
        for n, c in self.keycaps.items():
            c.set_seq(DEFAULT_KEYS.get(n, ""))
        self.after_keys()

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт статистики", "seasons_activity.csv", "CSV (*.csv)")
        if path:
            self.win.activity.flush()
            try:
                self.win.db.export_csv(path)
                self.win.toast.emit("Экспорт готов", os.path.basename(path))
            except OSError as e:
                self.win.toast.emit("Не удалось сохранить файл", str(e))

    def apply_city(self):
        self.cfg["city"] = self.city.text().strip()
        self.cfg.save()
        self.wstat.setText("Ищем город…")
        self.win.weather.refresh()

    def set_weather(self, d):
        self.wstat.setText(f"✓ Найдено: {d['city']}, {d['country']}" if "error" not in d else f"⚠ {d['error']}")

    def set_steam(self):
        lib = self.win.lib
        self.steam_lbl.setText(f"Steam найден: {lib.steam} · игр: {len(lib.games)}" if lib.steam else
                               "Steam не найден — игры можно добавить вручную на странице «Игры».")

    def save_appid(self):
        self.cfg["discord_app_id"] = self.appid.text().strip()
        self.cfg.save()
        self.win.presence()

    def how_discord(self):
        QMessageBox.information(self, "Discord Rich Presence",
                                "1. Откройте discord.com/developers/applications → New Application.\n"
                                "   Название приложения нужно только как запасное — в статусе будет название трека, обложка и полоса времени.\n"
                                "2. Скопируйте «Application ID» и вставьте в поле.\n"
                                "3. В Discord: Настройки → Статус активности → включите «Показывать игровую активность».\n"
                                "4. Включите переключатель выше. Discord должен быть запущен.")

    def set_dstatus(self, s):
        self.dlbl.setText(self.win.discord_text(long=True))

    def set_dev(self, i):
        name = "" if i == 0 else self.dev.itemText(i)
        self.cfg["audio_device"] = name
        self.cfg.save()
        self.win.player.set_device(name)

    def reset(self):
        if QMessageBox.question(self, "Сброс", "Сбросить все настройки по умолчанию?") == \
                QMessageBox.StandardButton.Yes:
            self.cfg.reset()
            set_autostart(False)
            self.win.hk.reload()
            self.win.player.apply_volume()
            self.win.mini.apply()
            self.win.widgets.apply()
            self.win.restyle()
            self.win.sync()

    def sync(self):
        super().sync()
        self.city.setText(self.cfg["city"])
        self.appid.setText(str(self.cfg["discord_app_id"]))
        self.preset.set(self.cfg["mini_scale"])
        km = self.win.hk.keymap()
        for n, c in self.keycaps.items():
            c.set_seq(km.get(n, ""))
        self.dev.blockSignals(True)
        self.dev.setCurrentText(self.cfg["audio_device"] or "Системное по умолчанию")
        self.dev.blockSignals(False)
        d = getattr(self, "dots", {}).get(self.cfg["tractor_color"])
        if d:
            d.setChecked(True)
