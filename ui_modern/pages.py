"""Modern UI: страницы Главная, Музыка, Сезоны, Игры. Данные и действия — из тех же сервисов, что и в Classic."""
import os, time
from datetime import datetime
from PySide6.QtCore import (Qt, QRectF, QSize, QPoint, QAbstractListModel, QModelIndex, QTimer, Signal, QPropertyAnimation,
                            QEasingCurve)
from PySide6.QtGui import QPainter, QColor, QLinearGradient, QPainterPath, QFont, QFontMetrics, QPen, QPixmap
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QScrollArea, QLineEdit, QListView, QStyledItemDelegate,
                               QStyle, QMenu, QFrame, QLabel, QComboBox, QFileDialog, QSizePolicy, QAbstractItemView)
from core import current_season, next_season, fmt_long, SEASONS
from player import PLAYING
from weather import describe
from ui_modern.theme import T, SEASON, white, col, lab_css, MENU_QSS
from ui_modern.widgets import (MButton, MToggle, Glass, MCover, Particles, FlowLayout, label, anim)


def scroller():
    sc = QScrollArea()
    sc.setObjectName("mScroll")
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.Shape.NoFrame)
    sc.viewport().setAutoFillBackground(False)
    return sc


def header(title, sub=""):
    box = QVBoxLayout()
    box.setSpacing(2)
    box.addWidget(label(title, 30, 800))
    if sub:
        box.addWidget(label(sub, 13, 500, .6, wrap=True))
    return box


class Reflow(QWidget):
    """Сетка карточек, которая сама меняет число колонок по ширине."""
    def __init__(self, min_w=300, gap=16):
        super().__init__()
        self.g, self.items, self.min_w, self.cols = QGridLayout(self), [], min_w, 0
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setSpacing(gap)

    def add(self, w, span=1):
        self.items.append((w, span))
        self.cols = 0
        self.relayout()

    def relayout(self):
        n = max(1, min(3, self.width() // self.min_w))
        if n == self.cols:
            return
        self.cols = n
        for w, _ in self.items:
            self.g.removeWidget(w)
        r = c = 0
        for w, span in self.items:
            span = min(span, n)
            if c + span > n:
                r, c = r + 1, 0
            self.g.addWidget(w, r, c, 1, span)
            c += span
            if c >= n:
                r, c = r + 1, 0
        for i in range(n):
            self.g.setColumnStretch(i, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.relayout()


# ====================================================== ГЛАВНАЯ ======================================================
class Hero(QWidget):
    """Приветствие с сезонной сценой и частицами."""
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setMinimumHeight(190)
        self.parts = Particles(current_season(win.cfg), 46)
        self.parts.setParent(self)
        self.title = label("", 34, 800)
        self.sub = label("", 14, 500, .72, wrap=True)
        self.chip = label("", 12, 700, .9)
        v = QVBoxLayout(self)
        v.setContentsMargins(34, 28, 34, 26)
        v.addWidget(self.chip)
        v.addWidget(self.title)
        v.addWidget(self.sub)
        v.addStretch()
        self.refresh()

    def refresh(self):
        s = current_season(self.win.cfg)
        d = SEASON[s]
        h = datetime.now().hour
        hello = "Доброй ночи" if h < 5 else "Доброе утро" if h < 11 else "Добрый день" if h < 18 else "Добрый вечер"
        nxt, days = next_season()
        self.chip.setText(f"{d['emoji']}  {d['name'].upper()}  ·  ДО «{SEASON[nxt]['name'].upper()}» {days} ДН.")
        self.title.setText(hello)
        self.sub.setText(d["tag"] + f".  {datetime.now():%d.%m.%Y}")
        self.parts.set_season(s)
        self.update()

    def resizeEvent(self, e):
        self.parts.setGeometry(self.rect())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, col(T["acc"], 120))
        g.setColorAt(.55, col(T["bg1"], 255))
        g.setColorAt(1, col(T["acc2"], 90))
        p.setBrush(g)
        p.setPen(QPen(white(26), 1))
        p.drawRoundedRect(r, 28, 28)


class NowCard(Glass):
    def __init__(self, win):
        super().__init__()
        self.win, self.pl = win, win.player
        h = QHBoxLayout(self)
        h.setSpacing(18)
        self.cover = MCover(self.pl, 132, 20, hover_arrows=True)
        self.cover.clicked.connect(win.modern.open_full)
        h.addWidget(self.cover)
        c = QVBoxLayout()
        c.setSpacing(3)
        c.addWidget(label("СЕЙЧАС ИГРАЕТ", 11, 700, .55))
        self.title, self.artist = label("", 20, 800), label("", 13, 500, .65)
        c.addWidget(self.title)
        c.addWidget(self.artist)
        c.addStretch()
        row = FlowLayout(hs=8, vs=8)
        self.prev, self.play, self.next = MButton("⏮", "icon", size=38), MButton("▶", "primary", size=44), MButton("⏭", "icon", size=38)
        self.play.setFixedWidth(44)
        wave = MButton("🌊 Моя волна", "ghost")
        wave.setMenu(self._wave_menu())
        for w in (self.prev, self.play, self.next, wave):
            row.addWidget(w)
        c.addLayout(row)
        h.addLayout(c, 1)
        self.prev.clicked.connect(lambda: self.pl.prev())
        self.next.clicked.connect(lambda: self.pl.next())
        self.play.clicked.connect(self.pl.toggle)
        self.pl.changed.connect(self.refresh)
        self.pl.mp.playbackStateChanged.connect(self.refresh)
        self.refresh()

    def _wave_menu(self):
        m = self.win.music.wave_menu()
        m.setStyleSheet(MENU_QSS)
        return m

    def refresh(self, *_):
        t = self.pl.cur
        self.title.setText(t["title"] if t else "Тишина")
        self.artist.setText((t["artist"] or "Неизвестный исполнитель") if t else "Выберите трек в библиотеке или запустите «Мою волну»")
        self.cover.set_index(self.pl.i if t else None)
        self.play.setText("⏸" if self.pl.mp.playbackState() == PLAYING else "▶")


class WeatherCard(Glass):
    def __init__(self, win):
        super().__init__()
        self.win = win
        v = QVBoxLayout(self)
        v.setSpacing(2)
        self.city = label("ПОГОДА", 11, 700, .55)
        self.big = label("—", 44, 800)
        self.cond = label("Загрузка…", 15, 600)
        self.det = label("", 12, 500, .6, wrap=True)
        for w in (self.city, self.big, self.cond, self.det):
            v.addWidget(w)
        v.addStretch()
        win.weather.updated.connect(self.show_data)
        if getattr(win.weather, "data", None):
            self.show_data(win.weather.data)

    def show_data(self, d):
        if "error" in d:
            self.big.setText("—")
            self.cond.setText("Нет данных")
            self.det.setText("Проверьте город в Настройках и интернет")
            return
        text, emo, _ = describe(d["code"], d["day"])
        u = d["unit"]
        self.city.setText(f"{d['city']}, {d['country']}".strip(", ").upper())
        self.big.setText(f"{emo} {d['temp']}{u}")
        self.cond.setText(text)
        self.det.setText(f"Ощущается {d['feels']}{u}  ·  💧 {d['hum']}%  ·  💨 {d['wind']} км/ч")


class StatsCard(Glass):
    def __init__(self, win):
        super().__init__()
        self.win = win
        v = QVBoxLayout(self)
        v.addWidget(label("СЕГОДНЯ", 11, 700, .55))
        g = QGridLayout()
        g.setSpacing(12)
        self.vals = []
        for i, name in enumerate(("Музыка", "Треков в библиотеке", "В играх", "До смены сезона")):
            box = QVBoxLayout()
            box.setSpacing(0)
            val = label("—", 22, 800)
            self.vals.append(val)
            box.addWidget(val)
            box.addWidget(label(name, 11, 500, .55))
            g.addLayout(box, i // 2, i % 2)
        v.addLayout(g)
        v.addStretch()
        win.player.tick.connect(self.refresh)
        win.player.loaded.connect(self.refresh)
        self.refresh()

    def refresh(self):
        pl, cfg = self.win.player, self.win.cfg
        gsec = sum(cfg["game_day"].values()) if isinstance(cfg["game_day"], dict) and all(isinstance(x, (int, float)) for x in cfg["game_day"].values()) else 0
        self.vals[0].setText(fmt_long(pl.today_sec()))
        self.vals[1].setText(str(pl.lib_count))
        self.vals[2].setText(fmt_long(gsec) if gsec else "—")
        nxt, days = next_season()
        self.vals[3].setText(f"{days} дн.")


class GameTile(Glass):
    clicked = Signal(dict)

    def __init__(self, g, pm, running):
        super().__init__(radius=18, pad=6)
        self.g, self.pm, self.running = g, pm, running
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(150, 200)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.g)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        b = self.body().adjusted(8, 8, -8, -8)
        art = QRectF(b.left(), b.top(), b.width(), b.height() - 44)
        path = QPainterPath()
        path.addRoundedRect(art, 12, 12)
        p.setClipPath(path)
        if self.pm and not self.pm.isNull():
            s = self.pm.scaled(art.size().toSize(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(QPoint(int(art.left() - (s.width() - art.width()) / 2), int(art.top() - (s.height() - art.height()) / 2)), s)
        else:
            gr = QLinearGradient(art.topLeft(), art.bottomRight())
            gr.setColorAt(0, col(T["acc"], 170))
            gr.setColorAt(1, col(T["acc2"], 170))
            p.fillRect(art, gr)
            p.setPen(white(230))
            f = QFont(self.font())
            f.setPixelSize(40)
            f.setBold(True)
            p.setFont(f)
            p.drawText(art, int(Qt.AlignmentFlag.AlignCenter), (self.g["name"][:1] or "?").upper())
        p.setClipping(False)
        if self.running:
            p.setBrush(col("#3ddc84"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(art.left() + 8, art.top() + 8, 70, 20), 10, 10)
            p.setPen(QColor("#04210f"))
            f = QFont(self.font())
            f.setPixelSize(11)
            f.setBold(True)
            p.setFont(f)
            p.drawText(QRectF(art.left() + 8, art.top() + 8, 70, 20), int(Qt.AlignmentFlag.AlignCenter), "● играет")
        p.setPen(white(240))
        f = QFont(self.font())
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        fm = QFontMetrics(f)
        p.drawText(QRectF(b.left() + 2, art.bottom() + 6, b.width() - 4, 18), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   fm.elidedText(self.g["name"], Qt.TextElideMode.ElideRight, int(b.width() - 4)))
        f.setBold(False)
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(white(140))
        h = self.g.get("minutes", 0) / 60
        p.drawText(QRectF(b.left() + 2, art.bottom() + 24, b.width() - 4, 16), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   f"{h:.1f} ч в игре" if h else "ещё не играли")


class ModernHome(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        sc = scroller()
        body = QWidget()
        self.v = QVBoxLayout(body)
        self.v.setContentsMargins(36, 30, 36, 24)
        self.v.setSpacing(18)
        self.hero = Hero(win)
        self.v.addWidget(self.hero)
        self.grid = Reflow(340)
        self.grid.add(NowCard(win), 2)
        self.grid.add(WeatherCard(win))
        self.grid.add(StatsCard(win))
        self.v.addWidget(self.grid)
        row = QHBoxLayout()
        row.addWidget(label("Недавние игры", 18, 800))
        row.addStretch()
        more = MButton("Все игры →", "ghost")
        more.clicked.connect(lambda: win.modern.show_page("games"))
        row.addWidget(more)
        self.v.addLayout(row)
        self.games = QHBoxLayout()
        self.games.setSpacing(14)
        self.v.addLayout(self.games)
        self.v.addStretch()
        sc.setWidget(body)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(sc)
        win.lib.loaded.connect(self.fill_games)
        win.lib.ready.connect(lambda _: self.fill_games())
        win.watcher.started.connect(lambda _: self.fill_games())
        win.watcher.ended.connect(lambda *_: self.fill_games())
        self.fill_games()

    def fill_games(self, *_):
        while self.games.count():
            it = self.games.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        lib = self.win.lib
        gs = sorted(lib.games, key=lambda g: -g["last"])[:5]
        if not gs:
            self.games.addWidget(label("Пока нет игр. Откройте раздел «Игры», чтобы подключить Steam или добавить свою.", 13, 500, .6))
        for g in gs:
            t = GameTile(g, lib.pm.get(g.get("appid", "")), self.win.watcher.name == g["name"])
            t.clicked.connect(self.win.launch)
            self.games.addWidget(t)
        self.games.addStretch()

    def on_season(self):
        self.hero.refresh()
        self.hero.parts.set_season(current_season(self.win.cfg))


# ====================================================== МУЗЫКА ======================================================
class TrackModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.idx = []

    def set(self, idx):
        self.beginResetModel()
        self.idx = idx
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return len(self.idx)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.UserRole and index.isValid():
            return self.idx[index.row()]


TILE_W, TILE_H = 178, 226


class TileDelegate(QStyledItemDelegate):
    def __init__(self, pl, view):
        super().__init__(view)
        self.pl = pl

    def sizeHint(self, option, index):
        return QSize(TILE_W, TILE_H)

    @staticmethod
    def rects(r):
        art = QRectF(r.left() + 10, r.top() + 8, TILE_W - 20, TILE_W - 20)
        return art, QRectF(art.right() - 40, art.top() + 8, 32, 32), QRectF(art.right() - 58, art.bottom() - 58, 48, 48)

    def paint(self, p, option, index):
        gi = index.data(Qt.ItemDataRole.UserRole)
        pl, t = self.pl, self.pl.tracks[gi]
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hov = bool(option.state & QStyle.StateFlag.State_MouseOver)
        sel = bool(option.state & QStyle.StateFlag.State_Selected)
        playing = gi == pl.i
        r = QRectF(option.rect).adjusted(3, 3, -3, -3)
        if hov or sel or playing:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col(T["acc"], 34) if playing else white(18 if hov else 12))
            p.drawRoundedRect(r, 18, 18)
        art, heart, play = self.rects(r)
        pm = pl.thumb(gi, int(art.width()), 14)
        p.drawPixmap(art.topLeft().toPoint(), pm)
        if hov or playing:
            p.setBrush(QColor(0, 0, 0, 70 if not playing else 40))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(art, 14, 14)
        if hov:
            g = QLinearGradient(play.topLeft(), play.bottomRight())
            g.setColorAt(0, col(T["acc"]))
            g.setColorAt(1, col(T["acc2"]))
            p.setBrush(g)
            p.drawEllipse(play)
            p.setPen(QColor("#0a1020"))
            f = QFont(option.font)
            f.setPixelSize(20)
            p.setFont(f)
            p.drawText(play.adjusted(3, 0, 0, 0), int(Qt.AlignmentFlag.AlignCenter), "▶")
        if hov or pl.is_fav(gi):
            f = QFont(option.font)
            f.setPixelSize(22)
            p.setFont(f)
            p.setPen(col("#ff6b8b") if pl.is_fav(gi) else white(220))
            p.drawText(heart, int(Qt.AlignmentFlag.AlignCenter), "♥" if pl.is_fav(gi) else "♡")
        if playing and not hov:
            p.setPen(col(T["acc"]))
            f = QFont(option.font)
            f.setPixelSize(12)
            f.setBold(True)
            p.setFont(f)
            p.drawText(QRectF(art.left() + 8, art.top() + 8, 80, 18), int(Qt.AlignmentFlag.AlignLeft), "▌▌▌ играет")
        f = QFont(option.font)
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(col(T["acc"]).lighter(125) if playing else white(240))
        fm = QFontMetrics(f)
        p.drawText(QRectF(r.left() + 12, art.bottom() + 8, r.width() - 24, 18), int(Qt.AlignmentFlag.AlignLeft),
                   fm.elidedText(t["title"], Qt.TextElideMode.ElideRight, int(r.width() - 24)))
        f.setBold(False)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(white(135))
        fm = QFontMetrics(f)
        p.drawText(QRectF(r.left() + 12, art.bottom() + 27, r.width() - 24, 16), int(Qt.AlignmentFlag.AlignLeft),
                   fm.elidedText(t["artist"] or "Неизвестный исполнитель", Qt.TextElideMode.ElideRight, int(r.width() - 24)))


class TrackView(QListView):
    play_req, fav_req, menu_req = Signal(int), Signal(int), Signal(int, QPoint)

    def __init__(self, pl):
        super().__init__()
        self.setObjectName("mList")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.viewport().setAutoFillBackground(False)
        self.setSpacing(2)
        self.model_ = TrackModel()
        self.setModel(self.model_)
        self.setItemDelegate(TileDelegate(pl, self))
        self.customContextMenuRequested.connect(self._ctx)
        self.doubleClicked.connect(lambda ix: self.play_req.emit(ix.data(Qt.ItemDataRole.UserRole)))

    def _ctx(self, pos):
        ix = self.indexAt(pos)
        if ix.isValid():
            self.menu_req.emit(ix.data(Qt.ItemDataRole.UserRole), self.viewport().mapToGlobal(pos))

    def mousePressEvent(self, e):
        ix = self.indexAt(e.position().toPoint())
        if ix.isValid() and e.button() == Qt.MouseButton.LeftButton:
            r = QRectF(self.visualRect(ix)).adjusted(3, 3, -3, -3)
            _, heart, play = TileDelegate.rects(r)
            gi = ix.data(Qt.ItemDataRole.UserRole)
            if heart.contains(e.position()):
                return self.fav_req.emit(gi)
            if play.contains(e.position()):
                return self.play_req.emit(gi)
        super().mousePressEvent(e)


class QueueDrawer(Glass):
    def __init__(self, win):
        super().__init__(radius=24, lift=False, pad=10)
        self.win, self.pl = win, win.player
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(label("Очередь", 17, 800))
        top.addStretch()
        clr = MButton("Очистить", "ghost", size=30)
        clr.clicked.connect(lambda: self.pl.set_queue([]))
        top.addWidget(clr)
        v.addLayout(top)
        self.lst = TrackListSimple()
        self.lst.activated_gi.connect(self.play)
        v.addWidget(self.lst, 1)
        self.pl.queue_changed.connect(self.refresh)
        self.pl.changed.connect(self.refresh)
        self.pl.modes.connect(self.refresh)
        self.setFixedWidth(340 + 2 * self.PAD)
        self.refresh()

    def refresh(self, *_):
        pl = self.pl
        rows = []
        if pl.cur:
            rows.append(("now", pl.i))
        rows += [("user", i) for i in pl.queue]
        rows += [("next", i) for i in pl.upcoming(30)]
        self.lst.set_rows(pl, rows)

    def play(self, kind, gi, pos):
        pl = self.pl
        if kind == "user":
            pl.queue.pop(pos - (1 if pl.cur else 0))
            pl.play_index(gi, True)
            pl.queue_changed.emit()
        elif kind == "next":
            pl.play_index(gi)


class TrackListSimple(QListView):
    activated_gi = Signal(str, int, int)

    def __init__(self):
        super().__init__()
        self.setObjectName("mList")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.viewport().setAutoFillBackground(False)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.m = TrackModel()
        self.setModel(self.m)
        self.rows, self.pl = [], None
        d = QStyledItemDelegate(self)
        d.sizeHint = lambda o, i: QSize(100, 54)
        d.paint = self._paint
        self.setItemDelegate(d)
        self.clicked.connect(lambda ix: self.activated_gi.emit(self.rows[ix.row()][0], self.rows[ix.row()][1], ix.row()))

    def set_rows(self, pl, rows):
        self.pl, self.rows = pl, rows
        self.m.set(list(range(len(rows))))

    def _paint(self, p, option, index):
        kind, gi = self.rows[index.row()]
        pl, t = self.pl, self.pl.tracks[gi]
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect).adjusted(2, 2, -2, -2)
        if kind == "now" or option.state & QStyle.StateFlag.State_MouseOver:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col(T["acc"], 40) if kind == "now" else white(14))
            p.drawRoundedRect(r, 12, 12)
        p.drawPixmap(int(r.left() + 6), int(r.top() + 5), pl.thumb(gi, 40, 8))
        f = QFont(option.font)
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(col(T["acc"]).lighter(125) if kind == "now" else white(235))
        fm = QFontMetrics(f)
        w = int(r.width() - 64)
        p.drawText(QRectF(r.left() + 54, r.top() + 6, w, 18), int(Qt.AlignmentFlag.AlignLeft), fm.elidedText(t["title"], Qt.TextElideMode.ElideRight, w))
        f.setBold(False)
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(white(130))
        tag = {"now": "Сейчас играет", "user": "В вашей очереди", "next": t["artist"] or "Неизвестный исполнитель"}[kind]
        p.drawText(QRectF(r.left() + 54, r.top() + 26, w, 16), int(Qt.AlignmentFlag.AlignLeft), tag)


class ModernMusic(QWidget):
    SORTS = ["Как в папке", "По названию", "По исполнителю"]

    def __init__(self, win):
        super().__init__()
        self.win, self.pl, self.cfg = win, win.player, win.cfg
        self.mode, self.sort = "all", 0
        v = QVBoxLayout(self)
        v.setContentsMargins(36, 30, 36, 8)
        v.setSpacing(14)
        v.addLayout(header("Музыка", "Библиотека, избранное и плейлисты"))
        bar = FlowLayout()
        self.search = QLineEdit()
        self.search.setObjectName("mSearch")
        self.search.setPlaceholderText("🔍  Поиск по трекам")
        self.search.setFixedHeight(38)
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(self.rebuild)
        bar.addWidget(self.search)
        self.chips = {}
        for key, text in (("all", "Все"), ("fav", "♥ Избранное")):
            b = MButton(text, "ghost", True)
            b.clicked.connect(lambda _, k=key: self.set_mode(k))
            self.chips[key] = b
            bar.addWidget(b)
        self.pl_combo = QComboBox()
        self.pl_combo.setObjectName("mCombo")
        self.pl_combo.setFixedHeight(38)
        self.pl_combo.currentIndexChanged.connect(self.on_playlist)
        bar.addWidget(self.pl_combo)
        self.b_sort = MButton(self.SORTS[0], "ghost")
        self.b_sort.clicked.connect(self.cycle_sort)
        bar.addWidget(self.b_sort)
        self.b_queue = MButton("☰ Очередь", "ghost", True)
        bar.addWidget(self.b_queue)
        v.addLayout(bar)
        act = FlowLayout()
        play = MButton("▶  Играть всё", "primary")
        shuf = MButton("⇄  Вперемешку", "ghost")
        wave = MButton("🌊  Моя волна", "ghost")
        wave.setMenu(self._menu(win.music.wave_menu()))
        more = MButton("⋯", "ghost")
        more.setMenu(self._more_menu())
        play.clicked.connect(lambda: self.play_all(False))
        shuf.clicked.connect(lambda: self.play_all(True))
        for w in (play, shuf, wave, more):
            act.addWidget(w)
        self.count = label("", 12, 500, .55)
        act.addWidget(self.count)
        v.addLayout(act)
        body = QHBoxLayout()
        body.setSpacing(14)
        self.view = TrackView(self.pl)
        self.view.play_req.connect(self.play_gi)
        self.view.fav_req.connect(self.pl.toggle_fav)
        self.view.menu_req.connect(self.track_menu)
        body.addWidget(self.view, 1)
        self.drawer = QueueDrawer(win)
        self.drawer.setMaximumWidth(0)
        self.drawer.hide()
        body.addWidget(self.drawer)
        v.addLayout(body, 1)
        self.b_queue.toggled.connect(self.toggle_drawer)
        self.da = QPropertyAnimation(self.drawer, b"maximumWidth", self)
        self.da.setDuration(280)
        self.da.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.da.finished.connect(lambda: self.drawer.setVisible(self.drawer.maximumWidth() > 0))
        self.chips["all"].setChecked(True)
        self.fill_playlists()
        for s in (self.pl.loaded, self.pl.favs):
            s.connect(self.rebuild)
        self.pl.meta.connect(lambda _: self.view.viewport().update())
        self.pl.changed.connect(self.view.viewport().update)
        self.rebuild()

    def _menu(self, m):
        m.setStyleSheet(MENU_QSS)
        return m

    def _more_menu(self):
        m = QMenu(self)
        m.setStyleSheet(MENU_QSS)
        m.addAction("📁  Выбрать папку…", self.win.music.choose)
        m.addAction("🔍  Найти дубликаты…", self.win.music.find_dupes)
        m.addAction("📝  Новый плейлист…", lambda: (self.win.music.new_playlist(), self.fill_playlists()))
        return m

    def fill_playlists(self):
        self.pl_combo.blockSignals(True)
        self.pl_combo.clear()
        self.pl_combo.addItem("📚 Вся музыка", None)
        for pid, name in self.win.db.playlists():
            self.pl_combo.addItem("🎶 " + name, pid)
        self.pl_combo.blockSignals(False)

    def set_mode(self, k):
        self.mode = k
        for kk, b in self.chips.items():
            b.setChecked(kk == k)
        self.rebuild()

    def on_playlist(self, _):
        self.rebuild()

    def cycle_sort(self):
        self.sort = (self.sort + 1) % len(self.SORTS)
        self.b_sort.setText(self.SORTS[self.sort])
        self.rebuild()

    def toggle_drawer(self, on):
        self.da.stop()
        self.drawer.show()
        self.da.setStartValue(self.drawer.maximumWidth())
        self.da.setEndValue(340 + 2 * Glass.PAD if on else 0)
        self.da.start()

    def rebuild(self, *_):
        pl, q = self.pl, self.search.text().strip().lower()
        pid = self.pl_combo.currentData()
        idx = list(range(pl.lib_count))
        if pid is not None:
            pos = {pl.tracks[i]["path"]: i for i in idx}
            idx = [pos[p] for p in self.win.db.pl_tracks(pid) if p in pos]
        if self.mode == "fav":
            idx = [i for i in idx if pl.is_fav(i)]
        if q:
            idx = [i for i in idx if q in (pl.tracks[i]["title"] + " " + pl.tracks[i]["artist"] + " " + pl.tracks[i]["album"]).lower()]
        if self.sort == 1:
            idx.sort(key=lambda i: pl.tracks[i]["title"].lower())
        elif self.sort == 2:
            idx.sort(key=lambda i: (pl.tracks[i]["artist"].lower(), pl.tracks[i]["title"].lower()))
        self.shown = idx
        self.view.model_.set(idx)
        self.count.setText(f"{len(idx)} из {pl.lib_count} треков")

    def play_gi(self, gi):
        pl = self.pl
        pl.view = list(self.shown)
        pl.start(gi)
        pl.source = "view"

    def play_all(self, shuffle):
        if not self.shown:
            return
        self.pl.view = list(self.shown)
        if shuffle:
            self.pl.set_shuffle(True)
        self.pl.start()
        self.pl.source = "view"

    def track_menu(self, gi, pos):
        pl, m = self.pl, QMenu(self)
        m.setStyleSheet(MENU_QSS)
        t = pl.tracks[gi]
        acts = {}
        acts[m.addAction("▶  Играть")] = lambda: self.play_gi(gi)
        acts[m.addAction("⏭  Играть следующим")] = lambda: pl.play_next(gi)
        acts[m.addAction("＋  В очередь")] = lambda: pl.add_queue(gi)
        acts[m.addAction("♥  Убрать из избранного" if pl.is_fav(gi) else "♡  В избранное")] = lambda: pl.toggle_fav(gi)
        sub = m.addMenu("Добавить в плейлист")
        sub.setStyleSheet(MENU_QSS)
        path = t["path"]
        for pid, name in self.win.db.playlists():
            has = path in self.win.db.pl_tracks(pid)
            a = sub.addAction(("✓   " if has else "      ") + name)
            acts[a] = (lambda pid=pid: (self.win.music.remove_path(pid, path), self.rebuild())) if has else (lambda pid=pid: self.win.music.add_to(pid, [gi]))
        m.addSeparator()
        acts[m.addAction("✏  Изменить теги…")] = lambda: self.win.music.edit_tags(gi)
        if t["artist"]:
            acts[m.addAction(f"🚫  «{t['artist'][:26]}» — не в «Мою волну»")] = lambda: pl.exclude_artist(t["artist"])
        a = m.exec(pos)
        if a in acts:
            acts[a]()


# ====================================================== СЕЗОНЫ ======================================================
class SeasonTile(QWidget):
    clicked = Signal(str)

    def __init__(self, key):
        super().__init__()
        self.key, self.sel, self.h = key, False, 0.0
        self.setMinimumHeight(200)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.parts = Particles(key if key != "auto" else "winter", 34)
        self.parts.setParent(self)
        self.parts.set_active(False)
        self._a = anim(self, 220)
        self._a.valueChanged.connect(lambda v: (setattr(self, "h", float(v)), self.update()))

    def set_selected(self, on):
        self.sel = on
        self.parts.set_active(on or self.h > 0.5)
        self.update()

    def _to(self, v):
        self._a.stop(); self._a.setStartValue(self.h); self._a.setEndValue(v); self._a.start()

    def enterEvent(self, e):
        self._to(1.0)
        self.parts.set_active(True)

    def leaveEvent(self, e):
        self._to(0.0)
        self.parts.set_active(self.sel)

    def resizeEvent(self, e):
        self.parts.setGeometry(self.rect())

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        key = self.key
        d = SEASON[key if key != "auto" else "winter"]
        r = QRectF(self.rect()).adjusted(4, 4 - 3 * self.h, -4, -4 - 3 * self.h)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, col(d["acc"], 150 + 40 * self.h))
        g.setColorAt(.6, col(d["bg1"]))
        g.setColorAt(1, col(d["bg0"]))
        p.setBrush(g)
        p.setPen(QPen(col(d["acc"], 255) if self.sel else white(30 + 30 * self.h), 2 if self.sel else 1))
        p.drawRoundedRect(r, 26, 26)
        f = QFont(self.font())
        f.setPixelSize(44)
        p.setFont(f)
        p.setPen(white(255))
        emo = d["emoji"] if key != "auto" else "🗓"
        p.drawText(QRectF(r.left() + 22, r.top() + 14, 80, 60), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), emo)
        f.setPixelSize(24)
        f.setBold(True)
        p.setFont(f)
        name = d["name"] if key != "auto" else "Авто"
        p.drawText(QRectF(r.left() + 22, r.bottom() - 74, r.width() - 40, 32), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), name)
        f.setBold(False)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(white(170))
        p.drawText(QRectF(r.left() + 22, r.bottom() - 44, r.width() - 40, 20), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   d["tag"] if key != "auto" else "Сезон выбирается по календарю")
        if self.sel:
            p.setBrush(col(d["acc"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(r.right() - 92, r.top() + 16, 76, 24), 12, 12)
            p.setPen(QColor("#0a1020"))
            f.setBold(True)
            f.setPixelSize(11)
            p.setFont(f)
            p.drawText(QRectF(r.right() - 92, r.top() + 16, 76, 24), int(Qt.AlignmentFlag.AlignCenter), "✓ ВЫБРАНО")


class ModernSeasons(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.cfg = win, win.cfg
        sc = scroller()
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(36, 30, 36, 24)
        v.setSpacing(18)
        v.addLayout(header("Сезоны", "Выберите атмосферу: цвета интерфейса, эффекты на рабочем столе и подсветка подстроятся"))
        self.grid = Reflow(280)
        self.tiles = {}
        for key in ("auto", "winter", "spring", "summer", "autumn"):
            t = SeasonTile(key)
            t.clicked.connect(self.pick)
            self.tiles[key] = t
            self.grid.add(t)
        v.addWidget(self.grid)
        card = Glass(lift=False)
        cl = QVBoxLayout(card)
        cl.setSpacing(14)
        self.toggles = {}
        for key, title, desc in (("effects", "Показывать эффекты", "Снег, листья, дождь или пыльца на рабочем столе"),
                                 ("pause_fs", "Не мешать в полноэкранных приложениях", "Эффекты скрываются в играх и видео"),
                                 ("weather_fx", "Эффекты по погоде", "Если за окном дождь или снег, он идёт и на рабочем столе")):
            row = QHBoxLayout()
            col_ = QVBoxLayout()
            col_.setSpacing(0)
            col_.addWidget(label(title, 14, 700))
            col_.addWidget(label(desc, 12, 500, .55))
            row.addLayout(col_, 1)
            tg = MToggle(bool(self.cfg[key]))
            tg.toggled.connect(lambda c, k=key: self.set_flag(k, c))
            self.toggles[key] = tg
            row.addWidget(tg)
            cl.addLayout(row)
        v.addWidget(card)
        v.addStretch()
        sc.setWidget(body)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(sc)
        self.sync()

    def set_flag(self, k, on):
        self.cfg[k] = bool(on)
        self.cfg.save()
        self.win.sync()

    def pick(self, key):
        self.cfg["season"] = key
        self.cfg.save()
        self.win.restyle()
        self.win.sync()

    def sync(self):
        cur = self.cfg["season"]
        for k, t in self.tiles.items():
            t.set_selected(k == cur)
        for k, tg in self.toggles.items():
            if tg.isChecked() != bool(self.cfg[k]):
                tg.blockSignals(True)
                tg.setChecked(bool(self.cfg[k]))
                tg.k = 1.0 if self.cfg[k] else 0.0
                tg.blockSignals(False)
                tg.update()


# ====================================================== ИГРЫ ======================================================
class GameRow(Glass):
    clicked = Signal(dict)

    def __init__(self, g, pm, running, last):
        super().__init__(radius=16, pad=2)
        self.g = g
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setSpacing(14)
        th = QLabel()
        th.setFixedSize(46, 46)
        if pm and not pm.isNull():
            th.setPixmap(pm.scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
        else:
            th.setText((g["name"][:1] or "?").upper())
            th.setAlignment(Qt.AlignmentFlag.AlignCenter)
            th.setStyleSheet(lab_css(20, 800) + f";background:{T['acc']};color:#0a1020;border-radius:10px")
        h.addWidget(th)
        c = QVBoxLayout()
        c.setSpacing(0)
        c.addWidget(label(g["name"] + ("   ● играет" if running else ""), 14, 700, color="#3ddc84" if running else "#f4f6fb"))
        c.addWidget(label(f"{g.get('minutes', 0) / 60:.1f} ч в игре" + (f"  ·  последний запуск {last}" if last else ""), 12, 500, .55))
        h.addLayout(c, 1)
        go = MButton("▶  Играть", "primary", size=34)
        go.clicked.connect(lambda: self.clicked.emit(self.g))
        h.addWidget(go)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.g)


class ModernGames(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.cfg, self.lib = win, win.cfg, win.lib
        self.grid_mode = self.cfg.get("ui_games_view", "grid") == "grid"
        sc = scroller()
        body = QWidget()
        self.v = QVBoxLayout(body)
        self.v.setContentsMargins(36, 30, 36, 24)
        self.v.setSpacing(16)
        self.v.addLayout(header("Игры", "Steam и свои игры: во время игры эффекты прячутся, музыка приглушается, а Discord показывает, во что вы играете"))
        st = QHBoxLayout()
        st.setSpacing(10)
        self.stat = []
        for name in ("Сегодня в играх", "Игр в библиотеке", "Больше всего играли"):
            c = Glass(radius=18, lift=False, pad=4)
            cv = QVBoxLayout(c)
            cv.setSpacing(0)
            val = label("—", 20, 800)
            self.stat.append(val)
            cv.addWidget(val)
            cv.addWidget(label(name, 11, 600, .55))
            st.addWidget(c, 1)
        self.v.addLayout(st)
        bar = FlowLayout()
        self.search = QLineEdit()
        self.search.setObjectName("mSearch")
        self.search.setPlaceholderText("🔍  Найти игру…")
        self.search.setFixedHeight(38)
        self.search.setFixedWidth(240)
        self.search.textChanged.connect(self.rebuild)
        self.sort = QComboBox()
        self.sort.setObjectName("mCombo")
        self.sort.setFixedHeight(38)
        self.sort.addItems(["Недавние", "По времени игры", "По алфавиту"])
        self.sort.currentIndexChanged.connect(self.rebuild)
        self.b_grid, self.b_list = MButton("▦", "icon", True, 38, "Сетка"), MButton("☰", "icon", True, 38, "Список")
        self.b_grid.setChecked(self.grid_mode)
        self.b_list.setChecked(not self.grid_mode)
        self.b_grid.clicked.connect(lambda: self.set_view(True))
        self.b_list.clicked.connect(lambda: self.set_view(False))
        add = MButton("＋  Добавить игру", "primary")
        add.clicked.connect(win.games.add_game)
        refresh = MButton("↻", "icon", size=38, tip="Обновить библиотеку Steam")
        refresh.clicked.connect(self.lib.load)
        bar.addWidget(self.search)
        bar.addWidget(self.sort)
        bar.addWidget(self.b_grid)
        bar.addWidget(self.b_list)
        bar.addWidget(refresh)
        bar.addWidget(add)
        self.v.addLayout(bar)
        self.status = label("", 12, 500, .55, wrap=True)
        self.v.addWidget(self.status)
        self.holder = QWidget()
        self.hl = QVBoxLayout(self.holder)
        self.hl.setContentsMargins(0, 0, 0, 0)
        self.hl.setSpacing(10)
        self.v.addWidget(self.holder)
        self.v.addStretch()
        sc.setWidget(body)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(sc)
        self.lib.loaded.connect(self.rebuild)
        self.lib.ready.connect(lambda _: self.rebuild())
        win.watcher.started.connect(lambda _: self.rebuild())
        win.watcher.ended.connect(lambda *_: self.rebuild())
        win.player.tick.connect(self.stats)
        self.rebuild()

    def set_view(self, grid):
        self.grid_mode = grid
        self.cfg["ui_games_view"] = "grid" if grid else "list"
        self.cfg.save()
        self.b_grid.setChecked(grid)
        self.b_list.setChecked(not grid)
        self.rebuild()

    def all_games(self):
        mine = [{"src": "custom", "name": g["name"], "exe": g["exe"], "appid": "", "minutes": self.cfg["game_stats"].get(g["name"], 0) // 60, "last": 0}
                for g in self.cfg["games"]]
        return list(self.lib.games) + mine

    def rebuild(self, *_):
        q, k = self.search.text().strip().lower(), self.sort.currentIndex()
        gs = [g for g in self.all_games() if q in g["name"].lower()]
        gs.sort(key=(lambda g: -g["last"]) if k == 0 else (lambda g: -g["minutes"]) if k == 1 else (lambda g: g["name"].lower()))
        while self.hl.count():
            it = self.hl.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        run = self.win.watcher.name
        if self.grid_mode:
            grid = Reflow(190, 14)
            for g in gs:
                t = GameTile(g, self.lib.pm.get(g.get("appid", "")), run == g["name"])
                t.clicked.connect(self.win.launch)
                t.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                t.customContextMenuRequested.connect(lambda pos, t=t, g=g: self.menu(t, pos, g))
                grid.add(t)
            grid.min_w = 190
            self.hl.addWidget(grid)
        else:
            for g in gs:
                last = datetime.fromtimestamp(g["last"]).strftime("%d.%m.%Y") if g["last"] else ""
                r = GameRow(g, self.lib.pm.get(g.get("appid", "")), run == g["name"], last)
                r.clicked.connect(self.win.launch)
                r.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                r.customContextMenuRequested.connect(lambda pos, r=r, g=g: self.menu(r, pos, g))
                self.hl.addWidget(r)
        if not gs:
            self.hl.addWidget(label("Ничего не найдено. Подключите Steam или добавьте игру кнопкой выше.", 13, 500, .6))
        lib = self.lib
        self.status.setText(f"Steam: {lib.steam} · игр найдено: {len(lib.games)}" if lib.steam else
                            "Steam не найден — добавьте игры вручную (правый клик по карточке — удалить).")
        self.stats()

    def menu(self, w, pos, g):
        if g.get("src") != "custom":
            return
        m = QMenu(self)
        m.setStyleSheet(MENU_QSS)
        a = m.addAction("Удалить из списка")
        if m.exec(w.mapToGlobal(pos)) == a:
            self.cfg["games"] = [x for x in self.cfg["games"] if x["exe"] != g["exe"]]
            self.cfg.save()
            self.rebuild()

    def stats(self, *_):
        gs = self.all_games()
        day = self.cfg["game_day"]
        today = sum(day.values()) if isinstance(day, dict) and all(isinstance(x, (int, float)) for x in day.values()) else 0
        self.stat[0].setText(fmt_long(today) if today else "—")
        self.stat[1].setText(str(len(gs)))
        top = max(gs, key=lambda g: g["minutes"], default=None)
        self.stat[2].setText(top["name"] if top and top["minutes"] else "—")
