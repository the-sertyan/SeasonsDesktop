"""Плеер: кнопки управления, карточка «Сейчас играет», очередь, нижняя панель, мини-окно."""
import math
from PySide6.QtCore import Qt, QRectF, QRect, QTimer, QSize, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QPainterPath, QLinearGradient, QFont, QGuiApplication
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QPushButton, QHBoxLayout, QVBoxLayout, QListWidgetItem,
                               QStyledItemDelegate, QMenu, QStyle, QGridLayout)
from core import fmt_time
from controls import IconBtn, draw_icon
from widgets import PAL, Cover, ElideLabel, EqBars, ClickSlider, DragList, AL, tool
from winutil import set_click_through, ctrl_alt, snap_delta, clamp_visible

PLAYING = QMediaPlayer.PlaybackState.PlayingState


def draw_diag(p, r, inward, color, w=2.4):
    """Две диагональные стрелки: наружу (развернуть) или внутрь к центру (свернуть)."""
    from PySide6.QtCore import QPointF
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, w)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    x, y, s = r.x(), r.y(), min(r.width(), r.height())
    cx, cy, h = x + s / 2, y + s / 2, s * 0.15
    a, b = QPointF(x + s * 0.30, y + s * 0.70), QPointF(x + s * 0.70, y + s * 0.30)
    p.drawLine(a, b)
    if inward:      # наконечники у центра, смотрят друг на друга
        heads = ((QPointF(cx + s * 0.07, cy - s * 0.07), 1, -1), (QPointF(cx - s * 0.07, cy + s * 0.07), -1, 1))
    else:           # наконечники на концах, смотрят наружу
        heads = ((b, -1, 1), (a, 1, -1))
    for tip, sx, sy in heads:
        p.drawLine(tip, QPointF(tip.x() + sx * h, tip.y()))
        p.drawLine(tip, QPointF(tip.x(), tip.y() + sy * h))


class ExpandCover(Cover):
    """Обложка в нижней панели: при наведении затемняется и показывает стрелки «развернуть плеер»."""
    clicked = Signal()

    def __init__(self, pl, size, radius):
        super().__init__(pl, size, radius)
        self.hover, self.rad = False, radius
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Развернуть плеер")

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.hover:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), self.rad, self.rad)
            p.fillPath(path, QColor(0, 0, 0, 120))
            draw_diag(p, QRectF(self.rect()), False, QColor("white"))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class CollapseBtn(QPushButton):
    """Кнопка «свернуть» (две стрелки внутрь) для полноэкранного плеера."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(44, 40)
        self.setToolTip("Свернуть (Esc)")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("chip")

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        draw_diag(p, QRectF(self.rect()), True, QColor(PAL["text"]))


class Heart(IconBtn):
    def __init__(self, pl, size=36):
        super().__init__("heart", size, checkable=True, tip="В избранное")
        self.pl = pl
        self.clicked.connect(self.go)
        pl.changed.connect(self.sync)
        pl.favs.connect(self.sync)

    def go(self):
        if self.pl.cur:
            self.pl.toggle_fav(self.pl.i)
        self.sync()

    def sync(self):
        self.setChecked(self.pl.is_fav(self.pl.i))
        self.update()


class Transport(QWidget):
    """Перемешать · Назад · PLAY · Вперёд · Повтор + перемотка."""
    def __init__(self, pl, cfg, heart=True):
        super().__init__()
        self.pl, self.cfg = pl, cfg
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        r = QHBoxLayout()
        r.setSpacing(10)
        self.shuf = IconBtn("shuffle", 36, checkable=True, tip="Перемешать")
        self.prev = IconBtn("prev", 40, tip="Назад (Ctrl+←)")
        self.play = IconBtn("play", 50, big=True, tip="Играть / пауза (Пробел)")
        self.nxt = IconBtn("next", 40, tip="Вперёд (Ctrl+→)")
        self.rep = IconBtn("repeat", 36, checkable=True, tip="Повтор: выкл → всё → трек")
        r.addStretch()
        for b in (self.shuf, self.prev, self.play, self.nxt, self.rep):
            r.addWidget(b)
        if heart:                                       # лайк рядом с кнопками трека, сразу после повтора
            r.addWidget(Heart(pl, 36))
        r.addStretch()
        v.addLayout(r)
        s = QHBoxLayout()
        s.setSpacing(10)
        self.pos, self.dur = QLabel("0:00"), QLabel("0:00")
        self.pos.setObjectName("muted")
        self.dur.setObjectName("muted")
        self.seek = ClickSlider(Qt.Orientation.Horizontal)
        self.seek.setRange(0, 0)
        s.addWidget(self.pos)
        s.addWidget(self.seek, 1)
        s.addWidget(self.dur)
        v.addLayout(s)
        mp = pl.mp
        self.play.clicked.connect(lambda: pl.toggle())
        self.prev.clicked.connect(lambda: pl.prev())
        self.nxt.clicked.connect(lambda: pl.next())
        self.shuf.clicked.connect(lambda on: pl.set_shuffle(on))
        self.rep.clicked.connect(lambda: pl.cycle_repeat())
        mp.durationChanged.connect(self.on_dur)
        mp.positionChanged.connect(self.on_pos)
        mp.playbackStateChanged.connect(
            lambda s: self.play.set_kind("pause" if s == PLAYING else "play"))
        self.seek.sliderMoved.connect(mp.setPosition)
        pl.modes.connect(self.modes)
        self.modes()

    def modes(self):
        self.shuf.setChecked(self.cfg["shuffle"])
        self.rep.setChecked(self.cfg["repeat"] > 0)
        self.rep.set_kind("repeat1" if self.cfg["repeat"] == 2 else "repeat")

    def on_dur(self, d):
        self.seek.setRange(0, d)
        self.dur.setText(fmt_time(d))

    def on_pos(self, p):
        self.pos.setText(fmt_time(p))
        if not self.seek.isSliderDown():
            self.seek.setValue(p)


class NowCard(QFrame):
    """Карточка «Сейчас играет»: wide (главная) или compact (страница музыки)."""
    def __init__(self, pl, cfg, mode="wide"):
        super().__init__()
        self.pl, self.tint = pl, None
        self.setObjectName("card")
        tall = mode == "tall"
        wide = mode == "wide" or tall
        lay = QHBoxLayout(self)
        lay.setContentsMargins(22 if wide else 16, 22 if wide else 14, 22 if wide else 16, 22 if wide else 14)
        lay.setSpacing(22 if wide else 14)
        cover = Cover(pl, 232 if tall else 196 if wide else 88, 18 if wide else 14)
        col = QVBoxLayout()
        col.setSpacing(2)
        top = QHBoxLayout()
        cap = QLabel("СЕЙЧАС ИГРАЕТ")
        cap.setObjectName("caps")
        top.addWidget(cap)
        top.addStretch()
        top.addWidget(EqBars(pl))
        top.addWidget(Heart(pl, 36 if wide else 30))
        self.title, self.artist, self.album = ElideLabel(), ElideLabel(), ElideLabel()
        self.title.setObjectName("nt" if wide else "na")
        self.artist.setObjectName("na" if wide else "muted")
        self.album.setObjectName("muted")
        col.addLayout(top)
        col.addWidget(self.title)
        col.addWidget(self.artist)
        if wide:
            col.addWidget(self.album)
            col.addStretch()
            if not tall:                      # в вертикальном виде плеер уже внизу
                col.addWidget(Transport(pl, cfg, heart=False))
        lay.addWidget(cover)
        lay.addLayout(col, 1)
        pl.changed.connect(self.refresh)
        pl.meta.connect(lambda i: self.refresh() if i == pl.i else None)
        self.refresh()

    def refresh(self):
        t = self.pl.cur
        if t:
            self.title.setText(t["title"])
            self.artist.setText(t["artist"] or "Неизвестный исполнитель")
            self.album.setText(t["album"])
        else:
            self.title.setText("Ничего не играет")
            self.artist.setText("Выберите папку с музыкой")
            self.album.setText("")
        self.tint = self.pl.tint(self.pl.i)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 20, 20)
        p.fillPath(path, QColor(PAL["panel"]))
        c = QColor(self.tint) if self.tint else QColor(PAL["accent"])
        c.setAlpha(135 if self.tint else 64)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, c)
        c2 = QColor(c)
        c2.setAlpha(0)
        g.setColorAt(.85, c2)
        p.fillPath(path, QBrush(g))


class QueueDelegate(QStyledItemDelegate):
    def __init__(self, pl, parent=None):
        super().__init__(parent)
        self.pl = pl

    def sizeHint(self, opt, idx):
        return QSize(0, 54)

    def paint(self, p, opt, idx):
        gi, kind = idx.data(Qt.ItemDataRole.UserRole), idx.data(Qt.ItemDataRole.UserRole + 1)
        pl = self.pl
        if gi is None or gi >= len(pl.tracks):
            return
        t, r, acc = pl.tracks[gi], opt.rect.adjusted(2, 2, -2, -2), QColor(PAL["accent"])
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if kind == "cur":
            bg = QColor(acc)
            bg.setAlpha(42)
        elif opt.state & QStyle.StateFlag.State_MouseOver:
            bg = QColor(255, 255, 255, 14) if not PAL["light"] else QColor(0, 0, 0, 12)
        else:
            bg = None
        if bg:
            path = QPainterPath()
            path.addRoundedRect(QRectF(r), 10, 10)
            p.fillPath(path, bg)
        p.drawPixmap(r.left() + 6, r.center().y() - 19, pl.thumb(gi, 38, 8))
        f = QFont(opt.font)
        f.setPointSizeF(10)
        f.setBold(True)
        p.setFont(f)
        p.setPen(acc if kind == "cur" else QColor(PAL["text"]))
        x, w = r.left() + 54, r.width() - 54 - (34 if kind == "user" else 8)
        p.drawText(x, r.top() + 21, p.fontMetrics().elidedText(t["title"], Qt.TextElideMode.ElideRight, w))
        f2 = QFont(opt.font)
        f2.setPointSizeF(8.5)
        p.setFont(f2)
        p.setPen(QColor(PAL["muted"]))
        p.drawText(x, r.top() + 38, p.fontMetrics().elidedText(
            t["artist"] or "Неизвестный исполнитель", Qt.TextElideMode.ElideRight, w))
        if kind == "user":                                # метка «добавлено вручную»
            p.save()
            p.translate(r.right() - 26, r.center().y() - 9)
            p.scale(18, 18)
            draw_icon(p, "queue", acc)
            p.restore()
        p.restore()


class QueueList(QFrame):
    """Очередь: текущий трек → пользовательская очередь (drag-and-drop) → остаток плейлиста."""
    def __init__(self, pl):
        super().__init__()
        self.pl = pl
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 10)
        v.setSpacing(6)
        head = QHBoxLayout()
        cap = QLabel("ОЧЕРЕДЬ")
        cap.setObjectName("caps")
        clr = tool("Очистить", "chip")
        clr.clicked.connect(lambda: pl.set_queue([]))
        head.addWidget(cap)
        head.addStretch()
        head.addWidget(clr)
        v.addLayout(head)
        self.list = DragList()
        self.list.setObjectName("tracks")
        self.list.setMouseTracking(True)
        self.list.setDragDropMode(DragList.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setVerticalScrollMode(DragList.ScrollMode.ScrollPerPixel)
        self.list.setItemDelegate(QueueDelegate(pl, self.list))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.menu)
        self.list.itemActivated.connect(self.activate)
        self.list.reordered.connect(lambda: QTimer.singleShot(0, self.moved))
        v.addWidget(self.list, 1)
        self.note = QLabel("Свои треки отмечены значком — их можно перетаскивать")
        self.note.setObjectName("rd")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        for sg in (pl.changed, pl.loaded, pl.modes, pl.scanned, pl.queue_changed):
            sg.connect(self.rebuild)
        pl.meta.connect(lambda _: self.list.viewport().update())
        self.rebuild()

    def rebuild(self, *_):
        pl = self.pl
        self.list.clear()

        def add(gi, kind):
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, gi)
            it.setData(Qt.ItemDataRole.UserRole + 1, kind)
            it.setSizeHint(QSize(0, 54))
            if kind != "user":
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsDragEnabled)
            self.list.addItem(it)
        if pl.cur:
            add(pl.i, "cur")
        for gi in pl.queue:
            add(gi, "user")
        for gi in pl.upcoming(30):
            add(gi, "auto")
        self.note.setText("Перемешано: треки идут в этом порядке, без повторов" if pl.cfg["shuffle"]
                          else "Свои треки отмечены значком — их можно перетаскивать")

    def user_pos(self, row):
        return sum(1 for r in range(row) if self.list.item(r).data(Qt.ItemDataRole.UserRole + 1) == "user")

    def moved(self):
        order = [self.list.item(r).data(Qt.ItemDataRole.UserRole) for r in range(self.list.count())
                 if self.list.item(r).data(Qt.ItemDataRole.UserRole + 1) == "user"]
        self.pl.set_queue(order)

    def activate(self, it):
        kind, gi, row = it.data(Qt.ItemDataRole.UserRole + 1), it.data(Qt.ItemDataRole.UserRole), \
            self.list.row(it)
        if kind == "user":
            self.pl.play_queue_pos(self.user_pos(row))
        elif kind == "auto":
            self.pl.play_index(gi)
        else:
            self.pl.toggle()

    def menu(self, pos):
        it = self.list.itemAt(pos)
        if not it:
            return
        kind, gi, row = it.data(Qt.ItemDataRole.UserRole + 1), it.data(Qt.ItemDataRole.UserRole), \
            self.list.row(it)
        m, pl = QMenu(self), self.pl
        acts = {}
        if kind == "user":
            acts[m.addAction("Играть сейчас")] = lambda: pl.play_queue_pos(self.user_pos(row))
            acts[m.addAction("Убрать из очереди")] = lambda: pl.set_queue(
                [x for k, x in enumerate(pl.queue) if k != self.user_pos(row)])
        elif kind == "auto":
            acts[m.addAction("Играть следующим")] = lambda: pl.play_next(gi)
            acts[m.addAction("В конец очереди")] = lambda: pl.add_queue(gi)
        else:
            return
        a = m.exec(self.list.viewport().mapToGlobal(pos))
        if a in acts:
            acts[a]()


class PlayerBar(QFrame):
    """Нижняя панель плеера (как в Spotify)."""
    def __init__(self, pl, cfg, on_mini):
        super().__init__()
        self.expand = lambda: None                      # окно подставит открытие полноэкранного плеера
        self.pl, self.cfg, self.last = pl, cfg, cfg["volume"] or 50
        self.setObjectName("bar")
        self.setFixedHeight(96)
        h = QGridLayout(self)
        h.setContentsMargins(18, 8, 18, 8)
        h.setHorizontalSpacing(14)
        lw = QWidget()
        lw.setFixedWidth(320)
        l = QHBoxLayout(lw)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(12)
        cv = ExpandCover(pl, 64, 12)
        cv.clicked.connect(lambda: self.expand())
        l.addWidget(cv)
        t = QVBoxLayout()
        t.setSpacing(1)
        self.title, self.artist = ElideLabel(), ElideLabel()
        self.title.setObjectName("bt")
        self.artist.setObjectName("muted")
        t.addStretch()
        t.addWidget(self.title)
        t.addWidget(self.artist)
        t.addStretch()
        l.addLayout(t, 1)
        tr = Transport(pl, cfg)
        tr.setMaximumWidth(640)
        rw = QWidget()
        rw.setFixedWidth(220)
        r = QHBoxLayout(rw)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(6)
        mini = IconBtn("mini", 36, tip="Мини-плеер (Ctrl+Alt+M)")
        mini.clicked.connect(on_mini)
        self.mute = IconBtn("vol", 36, tip="Звук")
        self.vol = ClickSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(cfg["volume"])
        self.vol.setFixedWidth(100)
        r.addStretch()
        r.addWidget(mini)
        r.addWidget(self.mute)
        r.addWidget(self.vol)
        self.grid, self.parts, self.portrait = h, (lw, tr, rw), None
        self.set_portrait(False)
        self.vol.valueChanged.connect(self.set_vol)
        self.vol.sliderReleased.connect(cfg.save)
        self.mute.clicked.connect(self.toggle_mute)
        pl.changed.connect(self.refresh)
        pl.meta.connect(lambda i: self.refresh() if i == pl.i else None)
        self.refresh()
        self.set_vol(cfg["volume"])

    def set_portrait(self, on):
        if on == self.portrait:
            return
        self.portrait = on
        g, (lw, tr, rw) = self.grid, self.parts
        for w in self.parts:
            g.removeWidget(w)
        lw.setMinimumWidth(200 if on else 320)
        lw.setMaximumWidth(16777215 if on else 320)
        tr.setMaximumWidth(16777215 if on else 640)
        self.setFixedHeight(180 if on else 96)
        g.setColumnStretch(0, 1 if on else 0)
        g.setColumnStretch(1, 0 if on else 1)
        if on:                       # сверху трек и громкость, снизу крупное управление
            g.addWidget(lw, 0, 0)
            g.addWidget(rw, 0, 1)
            g.addWidget(tr, 1, 0, 1, 2)
        else:
            g.addWidget(lw, 0, 0)
            g.addWidget(tr, 0, 1)
            g.addWidget(rw, 0, 2)
        g.setColumnStretch(2, 0)

    def refresh(self):
        t = self.pl.cur
        self.title.setText(t["title"] if t else "Seasons Desktop")
        self.artist.setText((t["artist"] or "Неизвестный исполнитель") if t else "Выберите музыку")

    def set_vol(self, v):
        self.cfg["volume"] = v
        if v:
            self.last = v
        self.pl.apply_volume()
        self.pl.volume_changed.emit(v)                  # пульт на телефоне видит изменение громкости
        self.mute.set_kind("mute" if v == 0 else "vol")

    def toggle_mute(self):
        self.vol.setValue(0 if self.cfg["volume"] else self.last)
        self.cfg.save()


class MiniPlayer(QWidget):
    """Мини-окно: waveform с перемоткой кликом, магнит к краям, прозрачность, click-through,
    масштаб 0.75–2.0. Рисуется целиком (без дочерних виджетов) — поэтому одинаково
    скругляется и масштабируется на любых DPI."""
    M, BW, BH = 16, 430, 112
    moved = Signal()

    def __init__(self, pl, cfg):
        super().__init__()
        self.setObjectName("mini")
        F = Qt.WindowType
        self.setWindowFlags(F.Tool | F.FramelessWindowHint | F.WindowStaysOnTopHint | F.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setMouseTracking(True)
        self.pl, self.cfg = pl, cfg
        self.peaks, self.peaks_path, self.peaks_cb = None, "", None
        self.tint, self.hover, self._drag, self._seek, self._ct, self._placed = None, None, None, False, None, False
        self.s = 1.0
        self.apply()
        pl.changed.connect(self.on_track)
        pl.meta.connect(lambda i: self.on_track() if i == pl.i else None)
        pl.favs.connect(self.update)
        pl.mp.playbackStateChanged.connect(lambda _: self.update())
        pl.mp.positionChanged.connect(lambda _: self.update() if self.isVisible() else None)
        self.ct = QTimer(self)
        self.ct.timeout.connect(self.poll_ct)
        self.ct.start(120)

    # ---------- настройки ----------
    def apply(self):
        c = self.cfg
        self.s = max(.75, min(2.0, c["mini_scale"] / 100))
        self.setFixedSize(int((self.BW + 2 * self.M) * self.s), int((self.BH + 2 * self.M) * self.s))
        self.setWindowOpacity(max(.3, min(1.0, c["mini_opacity"] / 100)))
        self._ct = None
        self.poll_ct()
        if self.isVisible():
            clamp_visible(self)
        self.update()

    def poll_ct(self):
        """Click-through; при зажатых Ctrl+Alt окно снова ловит клики (горячая зона)."""
        if not self.isVisible():
            return
        on = bool(self.cfg["mini_click"]) and not ctrl_alt()
        if on != self._ct:
            self._ct = on
            set_click_through(self, on)

    def showEvent(self, e):
        self._ct = None
        self.poll_ct()
        self.moved.emit()

    def hideEvent(self, e):
        self.moved.emit()

    def toggle(self):
        if self.isVisible():
            self.hide()
            return
        if not self._placed:
            g = QGuiApplication.primaryScreen().availableGeometry()
            self.move(g.right() - self.width() - 12, g.bottom() - self.height() - 12)
            self._placed = True
        self.show()
        clamp_visible(self)

    # ---------- данные ----------
    def on_track(self):
        t = self.pl.cur
        self.tint = self.pl.tint(self.pl.i)
        path = t["path"] if t else ""
        if path != self.peaks_path:
            self.peaks_path, self.peaks = path, None
            if path and self.peaks_cb:
                self.peaks_cb(path)
        self.update()

    def set_peaks(self, path, data):
        if path == self.peaks_path:
            self.peaks = data
            self.update()

    # ---------- геометрия элементов (в «дизайнерских» координатах) ----------
    def rects(self):
        M, x0 = self.M, self.M + 112
        return {"cover": QRectF(M + 14, M + 14, 84, 84), "close": QRectF(M + self.BW - 36, M + 10, 24, 24),
                "wave": QRectF(x0, M + 52, self.BW - 126, 26), "prev": QRectF(x0, M + 82, 26, 26),
                "play": QRectF(x0 + 30, M + 79, 32, 32), "next": QRectF(x0 + 66, M + 82, 26, 26),
                "heart": QRectF(x0 + 96, M + 82, 26, 26)}

    def hit(self, pt):
        for k, r in self.rects().items():
            if k != "cover" and r.contains(pt):
                return k
        return None

    # ---------- рисование ----------
    def _btn(self, p, name, kind, on=False, big=False):
        r = self.rects()[name]
        hv = self.hover == name
        acc, text, mut = QColor(PAL["accent"]), QColor(PAL["text"]), QColor(PAL["muted"])
        p.setPen(Qt.PenStyle.NoPen)
        if big:
            p.setBrush(acc.lighter(112) if hv else acc)
            p.drawEllipse(r)
            col, inset = QColor(PAL["on"]), r.width() * .28
        else:
            if hv:
                bg = QColor(text)
                bg.setAlpha(30)
                p.setBrush(bg)
                p.drawEllipse(r)
            col, inset = (acc if on else text if hv else mut), r.width() * .22
        p.save()
        p.translate(r.x() + inset, r.y() + inset)
        sc = r.width() - 2 * inset
        p.scale(sc, sc)
        draw_icon(p, kind, col, on)
        p.restore()

    def _wave(self, p, r):
        mp, pk = self.pl.mp, self.peaks
        dur, pos = mp.duration(), mp.position()
        ratio = pos / dur if dur > 0 else 0.0
        bw, gap = 3, 2
        n = int(r.width() // (bw + gap))
        acc, mut = QColor(PAL["accent"]), QColor(PAL["muted"])
        mut.setAlpha(120)
        p.setPen(Qt.PenStyle.NoPen)
        playing = mp.playbackState() == PLAYING
        for i in range(n):
            if pk:
                lo = int(i * len(pk) / n)
                h = max(3.0, max(pk[lo:max(lo + 1, int((i + 1) * len(pk) / n))]) / 255 * r.height())
            else:                                           # заглушка, пока пики считаются
                h = 4.0 + (2.0 * math.sin(i * .5 + pos / 250) if playing else 0)
            p.setBrush(acc if (i + .5) / n <= ratio else mut)
            p.drawRoundedRect(QRectF(r.left() + i * (bw + gap), r.center().y() - h / 2, bw, h), 1.5, 1.5)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.s, self.s)
        M, pl = self.M, self.pl
        card = QRectF(M, M, self.BW, self.BH)
        for i in range(1, M + 1):                           # мягкая тень
            p.setPen(QPen(QColor(0, 0, 0, int(46 * (1 - i / (M + 1)) ** 2)), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(card.adjusted(-i, -i + 4, i, i + 4), 22 + i, 22 + i)
        path = QPainterPath()
        path.addRoundedRect(card, 22, 22)
        p.fillPath(path, QColor(PAL["panel"]))
        c = QColor(self.tint) if self.tint else QColor(PAL["accent"])
        c.setAlpha(120 if self.tint else 55)
        g = QLinearGradient(card.topLeft(), card.bottomRight())
        g.setColorAt(0, c)
        c2 = QColor(c)
        c2.setAlpha(0)
        g.setColorAt(.9, c2)
        p.fillPath(path, QBrush(g))
        p.setPen(QPen(QColor(255, 255, 255, 38) if not PAL["light"] else QColor(0, 0, 0, 40), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

        R, t = self.rects(), pl.cur
        pm = pl.thumb(pl.i, max(84, int(84 * self.s)), 16)
        p.drawPixmap(R["cover"], pm, QRectF(pm.rect()))
        x0, tw = M + 112, self.BW - 126 - 28
        f = QFont("Segoe UI")
        f.setPixelSize(15)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(PAL["text"]))
        p.drawText(QRectF(x0, M + 12, tw, 22), AL.AlignLeft | AL.AlignVCenter, p.fontMetrics().elidedText(
            t["title"] if t else "Ничего не играет", Qt.TextElideMode.ElideRight, int(tw)))
        f.setPixelSize(12)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(PAL["muted"]))
        p.drawText(QRectF(x0, M + 33, tw, 18), AL.AlignLeft | AL.AlignVCenter, p.fontMetrics().elidedText(
            (t["artist"] or "Неизвестный исполнитель") if t else "Выберите музыку",
            Qt.TextElideMode.ElideRight, int(tw)))
        self._wave(p, R["wave"])
        playing = pl.mp.playbackState() == PLAYING
        self._btn(p, "prev", "prev")
        self._btn(p, "play", "pause" if playing else "play", big=True)
        self._btn(p, "next", "next")
        self._btn(p, "heart", "heart", on=pl.is_fav(pl.i))
        self._btn(p, "close", "close")
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(PAL["muted"]))
        p.drawText(QRectF(x0 + 130, M + 82, self.BW - 126 - 130, 26), AL.AlignRight | AL.AlignVCenter,
                   f"{fmt_time(pl.mp.position())} / {fmt_time(pl.mp.duration())}")

    # ---------- мышь ----------
    def _pt(self, e):
        return e.position() / self.s

    def seek_to(self, pt):
        r, dur = self.rects()["wave"], self.pl.mp.duration()
        if dur > 0:
            self.pl.mp.setPosition(int(max(0.0, min(1.0, (pt.x() - r.left()) / r.width())) * dur))

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        pt = self._pt(e)
        h = self.hit(pt)
        pl = self.pl
        if h == "wave":
            self._seek = True
            self.seek_to(pt)
        elif h == "prev":
            pl.prev()
        elif h == "next":
            pl.next()
        elif h == "play":
            pl.toggle()
        elif h == "heart":
            pl.toggle_fav(pl.i)
        elif h == "close":
            self.hide()
        else:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        pt = self._pt(e)
        if self._seek:
            self.seek_to(pt)
        elif self._drag is not None:
            new = e.globalPosition().toPoint() - self._drag
            if self.cfg["mini_magnet"]:                     # прилипание к краям рабочей области
                dx, dy = snap_delta(QRect(new, self.size()), int(self.M * self.s), 20)
                new.setX(new.x() + dx)
                new.setY(new.y() + dy)
            self.move(new)
        else:
            h = self.hit(pt)
            if h != self.hover:
                self.hover = h
                self.setCursor(Qt.CursorShape.PointingHandCursor if h else Qt.CursorShape.ArrowCursor)
                self.update()

    def mouseReleaseEvent(self, e):
        was = self._drag is not None
        self._drag, self._seek = None, False
        if was:
            self.moved.emit()

    def leaveEvent(self, e):
        self.hover = None
        self.update()
