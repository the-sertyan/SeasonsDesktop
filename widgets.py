"""Виджеты: плеер, карточки, анимированные сезонные сцены."""
import math, random, time
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QSize, QRect, QEvent, Signal
from PySide6.QtGui import (QPainter, QColor, QPen, QBrush, QPainterPath, QPolygonF,
                           QLinearGradient, QFont, QTextOption, QGuiApplication)
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QPushButton, QHBoxLayout, QVBoxLayout,
                               QSlider, QStyle, QStyledItemDelegate, QSizePolicy, QListWidget)
from core import current_season, fmt_time
from overlay import paint_tractor

# Текущая палитра (обновляется окном при смене темы)
PAL = {"bg": "#1e1f22", "panel": "#2b2d31", "side": "#1e1f22", "text": "#f2f3f5",
       "muted": "#a0a7b4", "accent": "#5865f2", "on": "#ffffff", "light": False}
NOPEN, NOBRUSH = Qt.PenStyle.NoPen, Qt.BrushStyle.NoBrush
AL = Qt.AlignmentFlag
PLAYING = QMediaPlayer.PlaybackState.PlayingState


def tool(text, name="ic", checkable=False, tip=""):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCheckable(checkable)
    b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return b


class DragList(QListWidget):
    """Список с перетаскиванием строк; после сброса шлёт reordered."""
    reordered = Signal()

    def dropEvent(self, e):
        super().dropEvent(e)
        self.reordered.emit()


class ClickSlider(QSlider):
    """Слайдер, на который можно кликнуть в любом месте."""
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.maximum() > self.minimum():
            v = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(),
                                               int(e.position().x()), self.width())
            self.setValue(v)
            self.sliderMoved.emit(v)
        super().mousePressEvent(e)


class ElideLabel(QLabel):
    """Метка, которая обрезает длинный текст многоточием."""
    def __init__(self, text=""):
        super().__init__()
        self._t = ""
        self.setMinimumWidth(10)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, t):
        self._t = t
        self.setToolTip(t)
        self._el()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._el()

    def _el(self):
        QLabel.setText(self, self.fontMetrics().elidedText(
            self._t, Qt.TextElideMode.ElideRight, max(self.width(), 10)))


def draw_bars(p, x, y, w, h, t, playing, color, n=4):
    p.setPen(NOPEN)
    p.setBrush(color)
    bw = w / (n * 2 - 1)
    for k in range(n):
        f = 0.5 + 0.5 * math.sin(t * (1.3 + k * .37) + k * 1.7) if playing else 0.15
        bh = max(3.0, h * (.25 + .75 * f))
        p.drawRoundedRect(QRectF(x + k * bw * 2, y + h - bh, bw, bh), bw / 2, bw / 2)


class EqBars(QWidget):
    def __init__(self, pl):
        super().__init__()
        self.pl, self.t = pl, 0.0
        self.setFixedSize(26, 20)
        tm = QTimer(self)
        tm.timeout.connect(self.step)
        tm.start(60)

    def step(self):
        if self.isVisible():
            self.t += .25
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_bars(p, 0, 0, self.width(), self.height(), self.t,
                  self.pl.mp.playbackState() == PLAYING, QColor(PAL["accent"]))


class Cover(QLabel):
    def __init__(self, pl, size, radius=10):
        super().__init__()
        self.pl, self.s, self.r = pl, size, radius
        self.setFixedSize(size, size)
        pl.changed.connect(self.refresh)
        pl.meta.connect(lambda i: self.refresh() if i == pl.i else None)
        self.refresh()

    def refresh(self):
        self.setPixmap(self.pl.thumb(self.pl.i, self.s, self.r))


class TrackDelegate(QStyledItemDelegate):
    """Строка плейлиста: обложка (с кнопкой play при наведении), название, ♥, длительность."""
    def __init__(self, pl, on_heart, on_play, parent=None):
        super().__init__(parent)
        self.pl, self.on_heart, self.on_play = pl, on_heart, on_play

    def sizeHint(self, opt, idx):
        return QSize(0, 62)

    @staticmethod
    def heart_rect(r):
        return QRect(r.right() - 108, r.center().y() - 15, 30, 30)

    @staticmethod
    def cover_rect(r):
        return QRect(r.left() + 10, r.center().y() - 23, 46, 46)

    def paint(self, p, opt, idx):
        gi, pl = idx.data(Qt.ItemDataRole.UserRole), self.pl
        if gi is None or gi >= len(pl.tracks):
            return
        t, r = pl.tracks[gi], opt.rect.adjusted(2, 2, -2, -2)
        playing = gi == pl.i
        hover = bool(opt.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected))
        acc = QColor(PAL["accent"])
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if playing or hover:
            bg = QColor(acc) if playing else \
                (QColor(0, 0, 0, 14) if PAL["light"] else QColor(255, 255, 255, 17))
            if playing:
                bg.setAlpha(42)
            path = QPainterPath()
            path.addRoundedRect(QRectF(r), 12, 12)
            p.fillPath(path, bg)
        cr = self.cover_rect(r)
        p.drawPixmap(cr.left(), cr.top(), pl.thumb(gi, 46, 9))
        if hover and not playing:                         # кнопка play на обложке
            ov = QPainterPath()
            ov.addRoundedRect(QRectF(cr), 9, 9)
            p.fillPath(ov, QColor(0, 0, 0, 120))
            p.setPen(NOPEN)
            p.setBrush(QColor("white"))
            c = QPointF(cr.center())
            p.drawPolygon(QPolygonF([QPointF(c.x() - 5, c.y() - 8), QPointF(c.x() - 5, c.y() + 8),
                                     QPointF(c.x() + 9, c.y())]))
        x, right = r.left() + 70, r.right() - 116
        f = QFont(opt.font)
        f.setPointSizeF(10.5)
        f.setBold(True)
        p.setFont(f)
        p.setPen(acc if playing else QColor(PAL["text"]))
        p.drawText(x, r.top() + 24, p.fontMetrics().elidedText(
            t["title"], Qt.TextElideMode.ElideRight, max(right - x, 20)))
        f2 = QFont(opt.font)
        f2.setPointSizeF(9)
        p.setFont(f2)
        p.setPen(QColor(PAL["muted"]))
        sub = " · ".join(s for s in (t["artist"] or "Неизвестный исполнитель", t["album"]) if s)
        p.drawText(x, r.top() + 43, p.fontMetrics().elidedText(
            sub, Qt.TextElideMode.ElideRight, max(right - x, 20)))
        p.drawText(QRect(r.right() - 70, r.top(), 60, r.height()),
                   AL.AlignVCenter | AL.AlignRight, fmt_time(t["dur"]) if t["dur"] else "")
        fav = pl.is_fav(gi)
        if fav or hover or playing:
            hr = self.heart_rect(r)
            p.save()
            p.translate(hr.left() + 5, hr.top() + 5)
            p.scale(20, 20)
            from controls import draw_icon
            draw_icon(p, "heart", acc if fav else QColor(PAL["muted"]), fav)
            p.restore()
        if playing:
            draw_bars(p, r.right() - 140, r.center().y() - 8, 18, 16, time.time() * 4,
                      pl.mp.playbackState() == PLAYING, acc, 3)
        p.restore()

    def editorEvent(self, ev, model, opt, idx):
        if ev.type() == QEvent.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.LeftButton:
            r, pt, gi = opt.rect.adjusted(2, 2, -2, -2), ev.position().toPoint(), \
                idx.data(Qt.ItemDataRole.UserRole)
            if self.heart_rect(r).contains(pt):
                self.on_heart(gi)
                return True
            if self.cover_rect(r).contains(pt):
                self.on_play(gi)
                return True
        return False


# ======================= сезонные сцены =======================
def circ(p, x, y, r, c, ry=None):
    p.setPen(NOPEN)
    p.setBrush(QColor(c))
    p.drawEllipse(QPointF(x, y), r, ry if ry is not None else r)


def sky(p, w, h, c1, c2):
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor(c1))
    g.setColorAt(1, QColor(c2))
    p.fillRect(0, 0, w, h, QBrush(g))


AUTUMN = ["#d65a1e", "#e89628", "#b03420", "#e0be3c"]


class Scene(QWidget):
    """Анимированная иллюстрация текущего сезона (снеговик, дуб, цветы, подсолнухи)."""
    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.t, self.title, self.sub = cfg, 0.0, "", ""
        self.setFixedHeight(250)
        rnd = random.Random(7)
        self.fx = [(rnd.random(), rnd.random(), rnd.uniform(.6, 1.6), rnd.uniform(0, 6.28))
                   for _ in range(46)]
        self.stars = [(rnd.random(), rnd.random() * .5, rnd.uniform(0, 6.28)) for _ in range(40)]
        tm = QTimer(self)
        tm.timeout.connect(self.step)
        tm.start(40)

    def step(self):
        if self.isVisible():
            self.t += .04
            self.update()

    def paintEvent(self, _):
        s, w, h = current_season(self.cfg), self.width(), self.height()
        g = h - 52
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(0, 0, w, h, 20, 20)
        p.setClipPath(clip)
        getattr(self, "_" + s)(p, w, h, g)
        shade = QLinearGradient(0, 0, w * .65, 0)
        shade.setColorAt(0, QColor(0, 0, 0, 120))
        shade.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(0, 0, w, h, QBrush(shade))
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI", 24, QFont.Weight.Bold))
        p.drawText(QRectF(28, 30, w * .6, 46), AL.AlignLeft | AL.AlignVCenter, self.title)
        p.setFont(QFont("Segoe UI", 11))
        p.setPen(QColor(255, 255, 255, 225))
        o = QTextOption(AL.AlignLeft)
        o.setWrapMode(QTextOption.WrapMode.WordWrap)
        p.drawText(QRectF(28, 84, w * .46, 90), self.sub, o)

    # ---- зима ----
    def _winter(self, p, w, h, g):
        sky(p, w, h, "#0a1830", "#35609c")
        for x, y, ph in self.stars:
            circ(p, x * w, y * g, 1.3, QColor(255, 255, 255, max(int(120 + 110 * math.sin(self.t * 2 + ph)), 0)))
        circ(p, w * .64, 56, 34, QColor(255, 250, 220, 40))
        circ(p, w * .64, 56, 22, "#f7f2d6")
        circ(p, w * .25, g + 80, w * .6, "#e9f1fb", 95)
        circ(p, w * .8, g + 90, w * .55, "#dfe9f6", 95)
        for x, sc in ((.56, 1), (.64, .75), (.94, .9)):
            self._fir(p, w * x, g + 8, sc)
        self._snowman(p, w * .8, g + 14)
        for x, y, s, ph in self.fx:
            circ(p, (x * w + math.sin(self.t + ph) * 12) % w, (y * h + self.t * 28 * s) % h,
                 1.2 * s, QColor(255, 255, 255, 205))

    def _fir(self, p, x, y, s):
        p.setPen(NOPEN)
        p.setBrush(QColor("#4a3322"))
        p.drawRect(QRectF(x - 4 * s, y - 14 * s, 8 * s, 16 * s))
        for by, hw in ((y - 12 * s, 26), (y - 38 * s, 20), (y - 64 * s, 14)):
            p.setBrush(QColor("#1d5a45"))
            p.drawPolygon(QPolygonF([QPointF(x - hw * s, by), QPointF(x + hw * s, by),
                                     QPointF(x, by - 38 * s)]))
            p.setBrush(QColor(255, 255, 255, 235))
            p.drawPolygon(QPolygonF([QPointF(x - hw * .5 * s, by - 19 * s),
                                     QPointF(x + hw * .5 * s, by - 19 * s),
                                     QPointF(x, by - 38 * s)]))

    def _snowman(self, p, x, y):
        t, bob = self.t, math.sin(self.t * 1.4) * 1.2
        circ(p, x, y - 30, 30, "#f6fafe")
        circ(p, x, y - 76, 22, "#f6fafe")
        circ(p, x, y - 108 + bob, 16, "#f6fafe")
        p.setPen(QPen(QColor("#5a3d27"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x - 18, y - 80), QPointF(x - 50, y - 96))
        p.drawLine(QPointF(x + 18, y - 80), QPointF(x + 50, y - 100 + math.sin(t * 3) * 10))
        p.setPen(NOPEN)
        p.setBrush(QColor("#d8453b"))
        p.drawRoundedRect(QRectF(x - 19, y - 97 + bob * .5, 38, 9), 4, 4)
        tl = math.sin(t * 3) * 3
        p.drawPolygon(QPolygonF([QPointF(x + 10, y - 90), QPointF(x + 22 + tl, y - 76),
                                 QPointF(x + 14 + tl, y - 72), QPointF(x + 5, y - 88)]))
        p.setBrush(QColor("#22252b"))
        p.drawRect(QRectF(x - 20, y - 122 + bob, 40, 4))
        p.drawRect(QRectF(x - 12, y - 142 + bob, 24, 21))
        p.setBrush(QColor("#d8453b"))
        p.drawRect(QRectF(x - 12, y - 127 + bob, 24, 5))
        circ(p, x - 5.5, y - 111 + bob, 1.8, "#222")
        circ(p, x + 5.5, y - 111 + bob, 1.8, "#222")
        p.setBrush(QColor("#f08a24"))
        p.drawPolygon(QPolygonF([QPointF(x, y - 108 + bob), QPointF(x + 15, y - 104 + bob),
                                 QPointF(x, y - 101 + bob)]))
        for dy in (-82, -70, -40, -27):
            circ(p, x, y + dy, 2.4, "#222")

    # ---- осень ----
    def _autumn(self, p, w, h, g):
        sky(p, w, h, "#2a1740", "#f08a3c")
        circ(p, w * .5, g - 4, 48, QColor(255, 214, 120, 60))
        circ(p, w * .5, g - 4, 32, "#ffd88a")
        circ(p, w * .3, g + 80, w * .6, "#7a3b1d", 95)
        circ(p, w * .85, g + 90, w * .55, "#5e2c15", 95)
        self._oak(p, w * .8, g + 14)
        self._pumpkin(p, w * .64, g + 12, 1)
        self._pumpkin(p, w * .91, g + 14, .7)
        for x, y, s, ph in self.fx[:26]:
            p.save()
            p.translate((x * w + math.sin(self.t * 1.2 + ph) * 22) % w, (y * h + self.t * 30 * s) % h)
            p.rotate(self.t * 80 * s + ph * 50)
            circ(p, 0, 0, 5 * s, AUTUMN[int(ph * 10) % 4], 2.6 * s)
            p.restore()

    def _oak(self, p, x, y):
        p.setPen(NOPEN)
        p.setBrush(QColor("#4a2c18"))
        p.drawPolygon(QPolygonF([QPointF(x - 9, y), QPointF(x + 9, y),
                                 QPointF(x + 5, y - 66), QPointF(x - 5, y - 66)]))
        for k, (dx, dy, r) in enumerate(((0, -100, 36), (-32, -80, 27), (32, -82, 29),
                                         (-14, -124, 25), (20, -122, 23))):
            circ(p, x + dx + math.sin(self.t * 1.5 + dx) * 2, y + dy, r, AUTUMN[k % 4])

    def _pumpkin(self, p, x, y, s):
        circ(p, x, y - 16 * s, 24 * s, "#e8741c", 18 * s)
        for dx in (-10, 10):
            circ(p, x + dx * s, y - 16 * s, 9 * s, "#cf5f12", 18 * s)
        p.setBrush(QColor("#4c8a2f"))
        p.drawRect(QRectF(x - 2.5 * s, y - 38 * s, 5 * s, 8 * s))

    # ---- весна ----
    def _spring(self, p, w, h, g):
        sky(p, w, h, "#6ec0f3", "#dff3ff")
        cx, cy = w * .68, g + 10
        p.setBrush(NOBRUSH)
        for k, c in enumerate(("#ff6b6b", "#ffa94d", "#ffe066", "#69db7c", "#4dabf7", "#9775fa")):
            col = QColor(c)
            col.setAlpha(150)
            p.setPen(QPen(col, 7))
            r = 150 - k * 8
            p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), 0, 180 * 16)
        bx = w * .5 + math.sin(self.t * .4) * 6
        for dx, dy, r in ((0, 0, 24), (26, -9, 30), (56, 0, 24), (28, 9, 22)):
            circ(p, bx + dx, 52 + dy, r, "#d3deea")
        p.setPen(QPen(QColor(70, 130, 220, 200), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for k in range(16):
            x = bx + 4 + (k * 7) % 56
            y = 70 + (self.t * 130 + k * 41) % (g - 70)
            p.drawLine(QPointF(x, y), QPointF(x - 2, y + 9))
        circ(p, w * .25, g + 80, w * .6, "#6cc36f", 95)
        circ(p, w * .8, g + 88, w * .6, "#4fae5c", 95)
        for x, c, hh in ((.5, "#ff6b9a", 54), (.57, "#ffd43b", 40), (.64, "#b197fc", 62),
                         (.84, "#ff8787", 48), (.91, "#ffd43b", 38), (.97, "#74c0fc", 46)):
            fx, sw = w * x, math.sin(self.t * 1.8 + x * 9) * 4
            p.setPen(QPen(QColor("#2f8f46"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(fx, g + 16), QPointF(fx + sw, g + 16 - hh))
            circ(p, fx + sw, g + 12 - hh, 7, c, 10)
            circ(p, fx + sw, g + 6 - hh, 4, QColor(255, 255, 255, 120), 3)

    # ---- лето (без солнца: бабочки, облака, подсолнухи) ----
    def _summer(self, p, w, h, g):
        sky(p, w, h, "#3aa7ee", "#d4f0ff")
        for k, (sx, sy, sc) in enumerate(((0, 40, 1), (.5, 72, .75), (.8, 34, .9))):
            cl = (self.t * (8 + k * 3) + sx * w) % (w + 220) - 110
            for dx, dy, r in ((0, 0, 18), (22, -8, 24), (46, 0, 18)):
                circ(p, cl + dx * sc, sy + dy * sc, r * sc, QColor(255, 255, 255, 235))
        circ(p, w * .25, g + 80, w * .6, "#b9dc4c", 95)
        circ(p, w * .8, g + 88, w * .6, "#93c640", 95)
        for x, sc in ((.5, 1), (.6, .8), (.7, 1.15), (.9, .9)):
            self._sunflower(p, w * x, g + 16, sc)
        for k, (bx, by, c) in enumerate(((.58, .38, "#ff7ab8"), (.84, .5, "#ffb13b"), (.7, .3, "#7ad0ff"))):
            self._butterfly(p, w * bx + math.sin(self.t * .7 + k * 2) * 40,
                            by * h + math.sin(self.t * 1.3 + k) * 14, self.t * 9 + k, c)
        for x, y, s, ph in self.fx[:20]:
            circ(p, (x * w + self.t * 10 * s) % w, y * h + math.sin(self.t + ph) * 10, 1.6 * s,
                 QColor(255, 240, 150, max(int(130 + 100 * math.sin(self.t * 2 + ph)), 0)))

    def _butterfly(self, p, x, y, ph, c):
        flap = abs(math.sin(ph))
        p.save()
        p.translate(x, y)
        for sg in (-1, 1):
            circ(p, sg * 7 * flap, -4, 7 * flap + 1, c, 8)
            circ(p, sg * 5 * flap, 6, 5 * flap + 1, QColor(c).darker(115), 6)
        p.setPen(QPen(QColor("#3a2a20"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(0, -8), QPointF(0, 10))
        p.restore()

    def _sunflower(self, p, x, y, s):
        sw = math.sin(self.t * 1.6 + x) * 3
        hx, hy = x + sw, y - 70 * s
        p.setPen(QPen(QColor("#3c8a3a"), 3 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x, y), QPointF(hx, hy))
        circ(p, x - 9 * s, y - 26 * s, 8 * s, "#4aa046", 4 * s)
        circ(p, x + 9 * s, y - 38 * s, 8 * s, "#4aa046", 4 * s)
        for k in range(12):
            p.save()
            p.translate(hx, hy)
            p.rotate(k * 30)
            circ(p, 0, -15 * s, 5 * s, "#ffcf2e", 9 * s)
            p.restore()
        circ(p, hx, hy, 10 * s, "#6b3d1c")


SEASON_ART = {
    "auto": ("🗓", "Авто", "По календарю", "#5865f2", "#8b5cf6"),
    "winter": ("⛄", "Зима", "Снегопад, сугробы и трактор", "#1b3a6b", "#5aa0e0"),
    "autumn": ("🍂", "Осень", "Листопад и тёплый закат", "#6b2c12", "#e8863a"),
    "spring": ("🌷", "Весна", "Дождь, капли и цветы", "#1c6b4a", "#5cd08a"),
    "summer": ("🌻", "Лето", "Пыльца, бабочки и тепло", "#c07a10", "#ffd23f"),
}


class SeasonCard(QPushButton):
    def __init__(self, key):
        super().__init__()
        self.key = key
        self.setCheckable(True)
        self.setFixedHeight(128)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def paintEvent(self, _):
        ic, name, desc, c1, c2 = SEASON_ART[self.key]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(c1))
        g.setColorAt(1, QColor(c2))
        path = QPainterPath()
        path.addRoundedRect(r, 18, 18)
        p.fillPath(path, QBrush(g))
        if self.underMouse():
            p.fillPath(path, QColor(255, 255, 255, 30))
        if self.isChecked():
            p.setPen(QPen(QColor("white"), 3))
            p.drawPath(path)
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI Emoji", 34))
        p.drawText(QRectF(r.right() - 92, r.top() + 8, 84, 72), AL.AlignCenter, ic)
        p.setFont(QFont("Segoe UI", 15, QFont.Weight.Bold))
        p.drawText(QRectF(r.left() + 18, r.bottom() - 60, r.width() - 30, 28),
                   AL.AlignLeft | AL.AlignVCenter, name + ("  ✓" if self.isChecked() else ""))
        p.setFont(QFont("Segoe UI", 9))
        p.setPen(QColor(255, 255, 255, 215))
        p.drawText(QRectF(r.left() + 18, r.bottom() - 34, r.width() - 30, 22),
                   AL.AlignLeft | AL.AlignVCenter, desc)


class ColorDot(QPushButton):
    def __init__(self, color):
        super().__init__()
        self.color = color
        self.setCheckable(True)
        self.setFixedSize(36, 36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(NOPEN)
        p.setBrush(QColor(self.color))
        p.drawEllipse(QRectF(6, 6, 24, 24))
        if self.isChecked():
            p.setBrush(NOBRUSH)
            p.setPen(QPen(QColor(PAL["text"]), 2.5))
            p.drawEllipse(QRectF(2, 2, 32, 32))


class TractorPreview(QWidget):
    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.t = cfg, 0.0
        self.setFixedHeight(160)
        tm = QTimer(self)
        tm.timeout.connect(self.step)
        tm.start(33)

    def step(self):
        if self.isVisible():
            self.t += .033
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, cfg = self.width(), self.height(), self.cfg
        clip = QPainterPath()
        clip.addRoundedRect(0, 0, w, h, 16, 16)
        p.setClipPath(clip)
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, QColor(PAL["panel"]).lighter(118))
        g.setColorAt(1, QColor(PAL["panel"]))
        p.fillRect(0, 0, w, h, QBrush(g))
        p.fillRect(0, h - 30, w, 30, QColor(0, 0, 0, 50))
        p.setPen(QPen(QColor(255, 255, 255, 90), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for k in range(-1, int(w // 70) + 2):
            x = k * 70 - (self.t * 90) % 70
            p.drawLine(QPointF(x, h - 14), QPointF(x + 30, h - 14))
        sz = min(1.5, cfg["tractor_size"] / 100 * 1.1)
        if cfg["tractor_smoke"]:
            p.setPen(NOPEN)
            for k in range(6):
                age = (self.t * .8 + k / 6) % 1
                p.setBrush(QColor(130, 130, 135, int(130 * (1 - age))))
                r = (4 + age * 10) * sz
                p.drawEllipse(QPointF(w / 2 + 34 * sz - age * 80, h - 26 - 60 * sz - age * 36), r, r)
        p.save()
        p.translate(w / 2, h - 26 + math.sin(self.t * 14) * .8)
        p.scale(sz, sz)
        paint_tractor(p, cfg["tractor_color"], self.t * 400)
        p.restore()


class Mascot(QWidget):
    EMO = {"winter": "⛄", "autumn": "🎃", "spring": "🌷", "summer": "🌻"}

    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.t = cfg, 0.0
        self.setFixedHeight(84)
        tm = QTimer(self)
        tm.timeout.connect(self.step)
        tm.start(50)

    def step(self):
        if self.isVisible():
            self.t += .05
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setFont(QFont("Segoe UI Emoji", 34))
        p.drawText(QRectF(0, math.sin(self.t * 2.2) * 4, self.width(), self.height()),
                   AL.AlignCenter, self.EMO[current_season(self.cfg)])
