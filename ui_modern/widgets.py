"""Modern UI: анимированные виджеты (кнопки, переключатели, карточки, обложка, частицы, переходы)."""
import math, random
from PySide6.QtCore import (Qt, QPointF, QRectF, QTimer, QVariantAnimation, QEasingCurve, QPropertyAnimation, Signal, QPoint)
from PySide6.QtGui import QPainter, QColor, QLinearGradient, QRadialGradient, QPainterPath, QPen, QFont
from PySide6.QtCore import QRect, QSize
from PySide6.QtWidgets import (QPushButton, QAbstractButton, QFrame, QStackedWidget, QWidget, QGraphicsOpacityEffect, QLabel, QLayout)
from ui_modern.theme import T, white, col, lab_css


def anim(parent, ms=180, curve=QEasingCurve.Type.OutCubic):
    a = QVariantAnimation(parent)
    a.setDuration(ms)
    a.setEasingCurve(curve)
    return a


def label(text="", size=13, weight=500, alpha=1.0, color="#f4f6fb", wrap=False):
    l = QLabel(text)
    l.setStyleSheet(lab_css(size, weight, color, alpha))
    l.setWordWrap(wrap)
    return l


class Hover(QWidget):
    """База: плавное значение 0..1 при наведении (self.h) и нажатии (self.p)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.h = self.p = 0.0
        self._ah, self._ap = anim(self, 170), anim(self, 90)
        self._ah.valueChanged.connect(lambda v: (setattr(self, "h", float(v)), self.update()))
        self._ap.valueChanged.connect(lambda v: (setattr(self, "p", float(v)), self.update()))

    def _to(self, a, cur, to):
        a.stop()
        a.setStartValue(cur)
        a.setEndValue(to)
        a.start()

    def enterEvent(self, e):
        self._to(self._ah, self.h, 1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._to(self._ah, self.h, 0.0)
        super().leaveEvent(e)


class MButton(QPushButton):
    """Кнопка: primary (градиент сезона), ghost (стекло), icon (круг). Анимации наведения и нажатия."""
    def __init__(self, text="", kind="ghost", checkable=False, size=None, tip=""):
        super().__init__(text)
        self.kind, self.h, self.p = kind, 0.0, 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setCheckable(checkable)
        self.setFlat(True)
        self.setToolTip(tip)
        self.fs = 13
        self._ah, self._ap = anim(self, 170), anim(self, 80)
        self._ah.valueChanged.connect(lambda v: (setattr(self, "h", float(v)), self.update()))
        self._ap.valueChanged.connect(lambda v: (setattr(self, "p", float(v)), self.update()))
        if kind == "icon":
            self.setFixedSize(size or 40, size or 40)
            self.fs = int((size or 40) * 0.42)
        else:
            self.setFixedHeight(size or 38)
            self.setMinimumWidth(40)

    def sizeHint(self):
        s = super().sizeHint()
        if self.kind == "icon":
            return s
        f = QFont(self.font())
        f.setPixelSize(self.fs)
        f.setBold(True)
        from PySide6.QtGui import QFontMetrics
        from PySide6.QtCore import QSize
        return QSize(QFontMetrics(f).horizontalAdvance(self.text()) + 34, self.height())

    def _go(self, a, cur, to):
        a.stop()
        a.setStartValue(cur)
        a.setEndValue(to)
        a.start()

    def enterEvent(self, e):
        self._go(self._ah, self.h, 1.0)

    def leaveEvent(self, e):
        self._go(self._ah, self.h, 0.0)
        self._go(self._ap, self.p, 0.0)

    def mousePressEvent(self, e):
        self._go(self._ap, self.p, 1.0)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._go(self._ap, self.p, 0.0)
        super().mouseReleaseEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        inset = 1.0 + self.p * 1.6                                   # нажатие слегка «вдавливает» кнопку
        r = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        rad = r.height() / 2
        on = self.isChecked()
        if self.kind == "primary":
            g = QLinearGradient(r.topLeft(), r.topRight())
            g.setColorAt(0, col(T["acc"]).lighter(100 + int(self.h * 12)))
            g.setColorAt(1, col(T["acc2"]).lighter(100 + int(self.h * 12)))
            p.setBrush(g)
            tc = QColor("#0a1020")
        else:
            a = 16 + self.h * 22 + (40 if on else 0) + self.p * 10
            p.setBrush(col(T["acc"], a) if on else white(a))
            tc = col(T["acc"]).lighter(125) if on else QColor("#f4f6fb")
        p.setPen(Qt.PenStyle.NoPen if self.kind == "primary" else QPen(col(T["acc"], 120) if on else white(18 + self.h * 20), 1))
        p.drawRoundedRect(r, rad, rad)
        f = QFont(self.font())
        f.setPixelSize(self.fs)
        f.setBold(True)
        p.setFont(f)
        p.setPen(tc if self.isEnabled() else white(90))
        p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), self.text())


class MToggle(QAbstractButton):
    """Анимированный переключатель."""
    def __init__(self, on=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setFixedSize(46, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.k = 1.0 if on else 0.0
        self._a = anim(self, 190, QEasingCurve.Type.OutBack)
        self._a.valueChanged.connect(lambda v: (setattr(self, "k", float(v)), self.update()))
        self.toggled.connect(lambda c: (self._a.stop(), self._a.setStartValue(self.k), self._a.setEndValue(1.0 if c else 0.0), self._a.start()))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        k = max(0.0, min(1.0, self.k))
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, col(T["acc"], 70 + 185 * k) if k else white(40))
        g.setColorAt(1, col(T["acc2"], 70 + 185 * k) if k else white(40))
        p.setBrush(g)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 6
        x = r.left() + 3 + (r.width() - d - 6) * self.k
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(x, r.top() + 3, d, d))


class Glass(QFrame):
    """Полупрозрачная карточка: скругление, мягкая тень, подсветка и «подъём» при наведении."""
    PAD = 14

    def __init__(self, radius=22, lift=True, pad=18, accent=False):
        super().__init__()
        self.radius, self.lift, self.accent, self.h = radius, lift, accent, 0.0
        P = self.PAD
        self.setContentsMargins(P + pad, P - 4 + pad, P + pad, P + 6 + pad)
        self._a = anim(self, 200)
        self._a.valueChanged.connect(lambda v: (setattr(self, "h", float(v)), self.update()))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def _to(self, v):
        self._a.stop()
        self._a.setStartValue(self.h)
        self._a.setEndValue(v)
        self._a.start()

    def enterEvent(self, e):
        if self.lift:
            self._to(1.0)

    def leaveEvent(self, e):
        self._to(0.0)

    def body(self):
        P = self.PAD
        return QRectF(self.rect()).adjusted(P, P - 4 - 3 * self.h, -P, -P - 6 - 3 * self.h)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.body()
        for i in range(7, 0, -1):                                    # мягкая тень слоями
            s = i * 2.0 + self.h * 3
            p.setBrush(QColor(0, 0, 0, int(11 + self.h * 3)))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r.adjusted(-s * .5, s * .15 + 4, s * .5, s), self.radius + s * .4, self.radius + s * .4)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, white(22 + self.h * 14))
        g.setColorAt(1, white(8 + self.h * 8))
        p.setBrush(g)
        p.setPen(QPen(col(T["acc"], 110 * self.h + 30) if self.accent or self.h else white(24), 1))
        p.drawRoundedRect(r, self.radius, self.radius)


class MCover(QWidget):
    """Обложка со скруглением и плавной сменой (кроссфейд). Подсказку и клик даёт владелец."""
    clicked = Signal()

    def __init__(self, pl, size, radius, hover_arrows=False):
        super().__init__()
        self.pl, self.sz, self.rad, self.arrows = pl, size, radius, hover_arrows
        self.old = self.new = None
        self.k, self.h = 1.0, 0.0
        self.setFixedSize(size, size)
        self._a = anim(self, 360, QEasingCurve.Type.InOutQuad)
        self._a.valueChanged.connect(lambda v: (setattr(self, "k", float(v)), self.update()))
        self._ah = anim(self, 160)
        self._ah.valueChanged.connect(lambda v: (setattr(self, "h", float(v)), self.update()))
        if hover_arrows:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_index(self, i):
        pm = self.pl.thumb(i, self.sz, self.rad) if i is not None and i >= 0 else None
        if pm is self.new or (pm is not None and self.new is not None and pm.cacheKey() == self.new.cacheKey()):
            return
        self.old, self.new = self.new, pm
        self._a.stop()
        self._a.setStartValue(0.0)
        self._a.setEndValue(1.0)
        self._a.start()

    def enterEvent(self, e):
        self._ah.stop()
        self._ah.setStartValue(self.h)
        self._ah.setEndValue(1.0)
        self._ah.start()

    def leaveEvent(self, e):
        self._ah.stop()
        self._ah.setStartValue(self.h)
        self._ah.setEndValue(0.0)
        self._ah.start()

    def mousePressEvent(self, e):
        if self.arrows and e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        if self.new is None and self.old is None:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, col(T["acc"], 150))
            g.setColorAt(1, col(T["acc2"], 150))
            p.setBrush(g)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r, self.rad, self.rad)
            p.setPen(white(220))
            f = QFont(self.font())
            f.setPixelSize(int(self.sz * 0.42))
            p.setFont(f)
            p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), "♪")
        else:
            if self.old is not None and self.k < 1:
                p.setOpacity(1 - self.k)
                p.drawPixmap(0, 0, self.old)
            if self.new is not None:
                p.setOpacity(self.k if self.old is not None else 1.0)
                p.drawPixmap(0, 0, self.new)
            p.setOpacity(1.0)
        if self.arrows and self.h > 0.01:
            from player_ui import draw_diag
            path = QPainterPath()
            path.addRoundedRect(r, self.rad, self.rad)
            p.fillPath(path, QColor(0, 0, 0, int(130 * self.h)))
            draw_diag(p, r, False, white(255 * self.h))


class FadeStack(QStackedWidget):
    """Переход между страницами: плавное появление со смещением вверх."""
    def go(self, index, animate=True):
        if index == self.currentIndex():
            return
        self.setCurrentIndex(index)
        w = self.widget(index)
        if not animate or not self.isVisible():
            return
        fx = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(fx)
        a = QPropertyAnimation(fx, b"opacity", w)
        a.setDuration(260)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        a.finished.connect(lambda: w.setGraphicsEffect(None))      # эффект снимаем: иначе страница рисуется через кэш
        a.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        y0 = w.pos().y()
        b = QPropertyAnimation(w, b"pos", w)
        b.setDuration(300)
        b.setStartValue(QPoint(w.pos().x(), y0 + 16))
        b.setEndValue(QPoint(w.pos().x(), y0))
        b.setEasingCurve(QEasingCurve.Type.OutCubic)
        b.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)


class Particles(QWidget):
    """Сезонные частицы: снег, лепестки, пыльца и листья. Таймер работает только пока виджет виден и включён."""
    def __init__(self, season="winter", count=38):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.season, self.n, self.items, self.active = season, count, [], True
        self.t = QTimer(self)
        self.t.timeout.connect(self.step)

    def set_season(self, s):
        self.season, self.items = s, []

    def set_active(self, on):
        self.active = on
        self._sync()

    def _sync(self):
        if self.active and self.isVisible():
            if not self.t.isActive():
                self.t.start(33)
        else:
            self.t.stop()

    def showEvent(self, e):
        self._sync()

    def hideEvent(self, e):
        self.t.stop()

    def _new(self, top=False):
        w, h = max(1, self.width()), max(1, self.height())
        s = self.season
        sp = {"winter": 26, "spring": 22, "summer": 14, "autumn": 30}[s]
        return {"x": random.uniform(0, w), "y": random.uniform(-h * .2, h) if not top else -10, "r": random.uniform(1.4, 4.2) * (1.6 if s == "autumn" else 1),
                "v": random.uniform(.6, 1.4) * sp * (-0.7 if s == "summer" else 1), "d": random.uniform(-14, 14), "ph": random.uniform(0, 6.28), "a": random.uniform(.35, .9)}

    def step(self):
        w, h = self.width(), self.height()
        if w < 4 or h < 4:
            return
        while len(self.items) < self.n:
            self.items.append(self._new())
        dt = 0.033
        for it in self.items:
            it["y"] += it["v"] * dt
            it["ph"] += dt * 1.6
            it["x"] += (it["d"] + math.sin(it["ph"]) * 12) * dt
            if it["y"] > h + 12 or it["y"] < -h * .3 - 12 or it["x"] < -20 or it["x"] > w + 20:
                it.update(self._new(top=True))
                if self.season == "summer":
                    it["y"] = h + 6
                it["x"] = random.uniform(0, w)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.season
        p.setPen(Qt.PenStyle.NoPen)
        for it in self.items:
            if s == "winter":
                p.setBrush(QColor(255, 255, 255, int(255 * it["a"])))
                p.drawEllipse(QPointF(it["x"], it["y"]), it["r"], it["r"])
            elif s == "spring":
                p.setBrush(QColor(255, 190, 215, int(220 * it["a"])))
                p.save(); p.translate(it["x"], it["y"]); p.rotate(math.degrees(it["ph"]))
                p.drawEllipse(QPointF(0, 0), it["r"] * 1.6, it["r"] * .8); p.restore()
            elif s == "summer":
                g = QRadialGradient(QPointF(it["x"], it["y"]), it["r"] * 4)
                g.setColorAt(0, QColor(255, 230, 120, int(210 * it["a"])))
                g.setColorAt(1, QColor(255, 200, 80, 0))
                p.setBrush(g)
                p.drawEllipse(QPointF(it["x"], it["y"]), it["r"] * 4, it["r"] * 4)
            else:
                p.setBrush(QColor(255, 120 + int(it["a"] * 60), 40, int(230 * it["a"])))
                p.save(); p.translate(it["x"], it["y"]); p.rotate(math.degrees(it["ph"]) * 1.4)
                p.drawEllipse(QPointF(0, 0), it["r"] * 1.7, it["r"] * .9); p.restore()


class NavItem(QAbstractButton):
    """Пункт боковой навигации: иконка + подпись, плавная плашка выбора."""
    def __init__(self, icon, text):
        super().__init__()
        self.icon_t, self.text_t, self.compact = icon, text, False
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(46)
        self.k = self.h = 0.0
        self._ak, self._ah = anim(self, 240), anim(self, 150)
        self._ak.valueChanged.connect(lambda v: (setattr(self, "k", float(v)), self.update()))
        self._ah.valueChanged.connect(lambda v: (setattr(self, "h", float(v)), self.update()))
        self.toggled.connect(lambda c: self._run(self._ak, self.k, 1.0 if c else 0.0))
        self.setToolTip(text)

    def _run(self, a, cur, to):
        a.stop(); a.setStartValue(cur); a.setEndValue(to); a.start()

    def enterEvent(self, e):
        self._run(self._ah, self.h, 1.0)

    def leaveEvent(self, e):
        self._run(self._ah, self.h, 0.0)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        a = self.k * 38 + self.h * 14
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, col(T["acc"], a * (1 if self.k else 0) + self.h * 10))
        g.setColorAt(1, col(T["acc2"], a * .4))
        p.setBrush(g if self.k else white(self.h * 14))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(r, 14, 14)
        if self.k > 0.01:                                            # акцентная полоска слева
            p.setBrush(col(T["acc"]))
            p.drawRoundedRect(QRectF(r.left() - 1, r.center().y() - 11 * self.k, 3.5, 22 * self.k), 2, 2)
        f = QFont(self.font())
        f.setPixelSize(18)
        p.setFont(f)
        p.setPen(col(T["acc"]).lighter(130) if self.k > .5 else white(215))
        ir = QRectF(r.left() + 6, r.top(), 40, r.height()) if not self.compact else r
        p.drawText(ir, int(Qt.AlignmentFlag.AlignCenter), self.icon_t)
        if not self.compact:
            f.setPixelSize(14)
            f.setWeight(QFont.Weight.DemiBold if self.k > .5 else QFont.Weight.Medium)
            p.setFont(f)
            p.setPen(white(255 if self.k > .5 else 190))
            p.drawText(QRectF(r.left() + 52, r.top(), r.width() - 56, r.height()), int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self.text_t)


class MSeek(QWidget):
    """Тонкий слайдер (прогресс и громкость): заливка градиентом сезона, ползунок при наведении."""
    moved = Signal(float)                                            # 0..1, при перетаскивании и клике

    def __init__(self, thickness=5):
        super().__init__()
        self.v, self.th, self.drag, self.h = 0.0, thickness, False, 0.0
        self.setFixedHeight(18)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._a = anim(self, 140)
        self._a.valueChanged.connect(lambda x: (setattr(self, "h", float(x)), self.update()))

    def set_value(self, v):
        if not self.drag:
            self.v = max(0.0, min(1.0, v))
            self.update()

    def _fx(self, e):
        self.v = max(0.0, min(1.0, (e.position().x() - 6) / max(1, self.width() - 12)))
        self.moved.emit(self.v)
        self.update()

    def mousePressEvent(self, e):
        self.drag = True
        self._fx(e)

    def mouseMoveEvent(self, e):
        if self.drag:
            self._fx(e)

    def mouseReleaseEvent(self, e):
        self.drag = False

    def enterEvent(self, e):
        self._a.stop(); self._a.setStartValue(self.h); self._a.setEndValue(1.0); self._a.start()

    def leaveEvent(self, e):
        self._a.stop(); self._a.setStartValue(self.h); self._a.setEndValue(0.0); self._a.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        th = self.th + self.h * 2
        r = QRectF(6, (self.height() - th) / 2, self.width() - 12, th)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(white(36))
        p.drawRoundedRect(r, th / 2, th / 2)
        f = QRectF(r.left(), r.top(), r.width() * self.v, th)
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, col(T["acc"]))
        g.setColorAt(1, col(T["acc2"]))
        p.setBrush(g)
        p.drawRoundedRect(f, th / 2, th / 2)
        if self.h > 0.02 or self.drag:
            k = 1.0 if self.drag else self.h
            p.setBrush(QColor("white"))
            p.drawEllipse(QPointF(f.right(), r.center().y()), 6 * k, 6 * k)


class FlowLayout(QLayout):
    """Ряд элементов, который переносится на новую строку, когда не хватает ширины (адаптивные панели инструментов)."""
    def __init__(self, parent=None, hs=10, vs=10):
        super().__init__(parent)
        self.items, self.hs, self.vs = [], hs, vs
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, it):
        self.items.append(it)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._do(r, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self.items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, rect, test):
        x, y, lh = rect.x(), rect.y(), 0
        for it in self.items:
            if it.widget() is not None and it.widget().isHidden():
                continue
            sz = it.sizeHint()
            if x + sz.width() > rect.right() + 1 and lh > 0:
                x, y, lh = rect.x(), y + lh + self.vs, 0
            if not test:
                it.setGeometry(QRect(x, y, sz.width(), sz.height()))
            x += sz.width() + self.hs
            lh = max(lh, sz.height())
        return y + lh - rect.y()
