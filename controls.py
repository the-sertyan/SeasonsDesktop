"""Контролы: векторные иконки, переключатели, степперы, сегменты."""
from PySide6.QtCore import Qt, QRectF, QPointF, QVariantAnimation, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QPainterPath, QPolygonF, QKeySequence
from PySide6.QtWidgets import (QAbstractButton, QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel,
                               QPushButton, QButtonGroup)
from widgets import PAL

NOPEN, NOBRUSH = Qt.PenStyle.NoPen, Qt.BrushStyle.NoBrush


def mix(a, b, t):
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t), int(a.alpha() + (b.alpha() - a.alpha()) * t))


def _poly(p, pts):
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))


def draw_icon(p, kind, col, on=False):
    """Рисует иконку в единичном квадрате (painter уже масштабирован)."""
    pen = QPen(col, .085, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(col)
    if kind == "play":
        _poly(p, [(.26, .14), (.26, .86), (.86, .5)])
    elif kind == "pause":
        p.drawRoundedRect(QRectF(.2, .14, .22, .72), .06, .06)
        p.drawRoundedRect(QRectF(.58, .14, .22, .72), .06, .06)
    elif kind == "next":
        _poly(p, [(.1, .16), (.1, .84), (.7, .5)])
        p.drawRoundedRect(QRectF(.74, .16, .14, .68), .05, .05)
    elif kind == "prev":
        _poly(p, [(.9, .16), (.9, .84), (.3, .5)])
        p.drawRoundedRect(QRectF(.12, .16, .14, .68), .05, .05)
    elif kind == "shuffle":
        p.setBrush(NOBRUSH)
        a = QPainterPath()
        a.moveTo(.08, .32)
        a.lineTo(.3, .32)
        a.cubicTo(.55, .32, .5, .68, .74, .68)
        a.lineTo(.8, .68)
        p.drawPath(a)
        b = QPainterPath()
        b.moveTo(.08, .68)
        b.lineTo(.3, .68)
        b.cubicTo(.55, .68, .5, .32, .74, .32)
        b.lineTo(.8, .32)
        p.drawPath(b)
        p.setBrush(col)
        _poly(p, [(.8, .2), (.97, .32), (.8, .44)])
        _poly(p, [(.8, .56), (.97, .68), (.8, .8)])
    elif kind in ("repeat", "repeat1"):
        p.setBrush(NOBRUSH)
        p.drawRoundedRect(QRectF(.1, .28, .8, .44), .15, .15)
        p.setBrush(col)
        _poly(p, [(.54, .12), (.54, .44), (.76, .28)])
        _poly(p, [(.46, .56), (.46, .88), (.24, .72)])
        if kind == "repeat1":
            p.drawLine(QPointF(.5, .4), QPointF(.5, .62))
            p.drawLine(QPointF(.5, .4), QPointF(.44, .44))
    elif kind == "heart":
        path = QPainterPath()
        path.moveTo(.5, .86)
        path.cubicTo(.06, .56, .1, .16, .34, .16)
        path.cubicTo(.44, .16, .5, .24, .5, .3)
        path.cubicTo(.5, .24, .56, .16, .66, .16)
        path.cubicTo(.9, .16, .94, .56, .5, .86)
        p.setBrush(col if on else NOBRUSH)
        p.drawPath(path)
    elif kind in ("vol", "mute"):
        _poly(p, [(.12, .4), (.28, .4), (.48, .22), (.48, .78), (.28, .6), (.12, .6)])
        p.setBrush(NOBRUSH)
        if kind == "vol":
            p.drawArc(QRectF(.28, .28, .44, .44), -50 * 16, 100 * 16)
            p.drawArc(QRectF(.12, .12, .76, .76), -50 * 16, 100 * 16)
        else:
            p.drawLine(QPointF(.62, .38), QPointF(.88, .62))
            p.drawLine(QPointF(.88, .38), QPointF(.62, .62))
    elif kind == "close":
        p.drawLine(QPointF(.25, .25), QPointF(.75, .75))
        p.drawLine(QPointF(.75, .25), QPointF(.25, .75))
    elif kind == "mini":
        p.setBrush(NOBRUSH)
        p.drawRoundedRect(QRectF(.1, .2, .8, .6), .12, .12)
        p.setBrush(col)
        p.drawRoundedRect(QRectF(.5, .48, .3, .2), .05, .05)
    elif kind == "queue":
        p.drawLine(QPointF(.1, .26), QPointF(.62, .26))
        p.drawLine(QPointF(.1, .48), QPointF(.62, .48))
        p.drawLine(QPointF(.1, .7), QPointF(.4, .7))
        _poly(p, [(.62, .56), (.62, .9), (.92, .73)])
    elif kind == "refresh":
        p.setBrush(NOBRUSH)
        p.drawArc(QRectF(.2, .2, .6, .6), 70 * 16, 270 * 16)
        p.setBrush(col)
        _poly(p, [(.56, .08), (.8, .2), (.56, .36)])


class IconBtn(QAbstractButton):
    """Векторная кнопка: большая круглая (play) или лёгкая иконка с подсветкой."""
    def __init__(self, kind, size=34, big=False, checkable=False, tip=""):
        super().__init__()
        self.kind, self.big, self.hv = kind, big, 0.0
        self.setCheckable(checkable)
        self.setFixedSize(size, size)
        self.setToolTip(tip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(130)
        self.anim.valueChanged.connect(self._hv)

    def _hv(self, v):
        self.hv = float(v)
        self.update()

    def _to(self, v):
        self.anim.stop()
        self.anim.setStartValue(self.hv)
        self.anim.setEndValue(v)
        self.anim.start()

    def enterEvent(self, e):
        self._to(1.0)

    def leaveEvent(self, e):
        self._to(0.0)

    def set_kind(self, k):
        self.kind = k
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        acc, text, mut = QColor(PAL["accent"]), QColor(PAL["text"]), QColor(PAL["muted"])
        if self.big:
            s = 1.0 + .08 * self.hv - (.06 if self.isDown() else 0)
            p.translate(w / 2, w / 2)
            p.scale(s, s)
            p.translate(-w / 2, -w / 2)
            p.setPen(NOPEN)
            p.setBrush(acc)
            p.drawEllipse(QRectF(1, 1, w - 2, w - 2))
            col, inset = QColor(PAL["on"]), w * .28
        else:
            if self.hv > 0:
                bg = QColor(text)
                bg.setAlpha(int(28 * self.hv))
                p.setPen(NOPEN)
                p.setBrush(bg)
                p.drawEllipse(QRectF(1, 1, w - 2, w - 2))
            col = acc if self.isChecked() else mix(mut, text, self.hv)
            inset = w * .22
        p.save()
        p.translate(inset, inset)
        sc = w - 2 * inset
        p.scale(sc, sc)
        draw_icon(p, self.kind, col, self.isChecked())
        p.restore()
        if self.isChecked() and self.kind in ("shuffle", "repeat", "repeat1"):
            p.setPen(NOPEN)
            p.setBrush(acc)
            p.drawEllipse(QPointF(w / 2, w - 3), 1.9, 1.9)


class Switch(QAbstractButton):
    """Переключатель в стиле iOS/Discord с анимацией."""
    def __init__(self, checked=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self._x = 1.0 if checked else 0.0
        self.setFixedSize(48, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(170)
        self.anim.valueChanged.connect(self._set)
        self.toggled.connect(self._go)

    def _set(self, v):
        self._x = float(v)
        self.update()

    def _go(self, on):
        self.anim.stop()
        self.anim.setStartValue(self._x)
        self.anim.setEndValue(1.0 if on else 0.0)
        self.anim.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        off = QColor(PAL["muted"])
        off.setAlpha(95)
        p.setPen(NOPEN)
        p.setBrush(mix(off, QColor(PAL["accent"]), self._x))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        r = h - 6
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(3 + (w - 6 - r) * self._x, 3, r, r))


class Stepper(QWidget):
    """[−] значение [+] — вместо длинных ползунков. Удержание повторяет шаг."""
    def __init__(self, cfg, key, lo, hi, step, fmt=None, on=None):
        super().__init__()
        self.cfg, self.key, self.lo, self.hi, self.step, self.fmt, self.on = cfg, key, lo, hi, step, fmt, on
        l = QHBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(8)
        self.minus, self.plus = QPushButton("−"), QPushButton("+")
        for b, d in ((self.minus, -step), (self.plus, step)):
            b.setObjectName("step")
            b.setAutoRepeat(True)
            b.setAutoRepeatDelay(350)
            b.setAutoRepeatInterval(70)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _, d=d: self.set(cfg[key] + d))
            b.released.connect(cfg.save)
        self.val = QLabel()
        self.val.setObjectName("stepval")
        self.val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l.addWidget(self.minus)
        l.addWidget(self.val)
        l.addWidget(self.plus)
        self.sync()

    def set(self, v):
        v = max(self.lo, min(self.hi, v))
        if v != self.cfg[self.key]:
            self.cfg[self.key] = v
            self.sync()
            if self.on:
                self.on(v)

    def sync(self):
        v = self.cfg[self.key]
        self.val.setText(self.fmt(v) if self.fmt else str(v))
        self.minus.setEnabled(v > self.lo)
        self.plus.setEnabled(v < self.hi)


class Segmented(QFrame):
    """Сегментированный выбор: [ Вариант 1 | Вариант 2 | Вариант 3 ]."""
    changed = Signal(object)

    def __init__(self, options, value):
        super().__init__()
        self.setObjectName("segbox")
        l = QHBoxLayout(self)
        l.setContentsMargins(3, 3, 3, 3)
        l.setSpacing(2)
        self.grp, self.btns = QButtonGroup(self), {}
        for v, t in options:
            b = QPushButton(t)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.grp.addButton(b)
            l.addWidget(b)
            self.btns[v] = b
            b.clicked.connect(lambda _, v=v: self.changed.emit(v))
        self.set(value)

    def set(self, v):
        b = self.btns.get(v)
        if b:
            b.setChecked(True)
        else:                                   # значение не совпало ни с одним пунктом
            self.grp.setExclusive(False)
            for x in self.btns.values():
                x.setChecked(False)
            self.grp.setExclusive(True)


def make_row(title, desc, widget):
    """Строка настройки: слева название и описание, справа контрол."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 8, 0, 8)
    h.setSpacing(18)
    v = QVBoxLayout()
    v.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("rt")
    v.addWidget(t)
    if desc:
        d = QLabel(desc)
        d.setObjectName("rd")
        d.setWordWrap(True)
        v.addWidget(d)
    h.addLayout(v, 1)
    h.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
    return w


def sep():
    f = QFrame()
    f.setObjectName("sep")
    f.setFixedHeight(1)
    return f


class KeyCapture(QPushButton):
    """Кнопка-поле для назначения комбинации клавиш (захват QKeySequence)."""
    entered = Signal(str)

    def __init__(self, text=""):
        super().__init__()
        self.setObjectName("keycap")
        self.seq, self.capturing = text, False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self.start)
        self.show_text()

    def show_text(self):
        self.setText("Нажмите комбинацию…" if self.capturing else (self.seq.replace("+", " + ") or "— не назначено —"))

    def set_seq(self, s):
        self.seq = s
        self.show_text()

    def start(self):
        self.capturing = True
        self.show_text()
        self.grabKeyboard()

    def stop(self):
        if self.capturing:
            self.capturing = False
            self.releaseKeyboard()
        self.show_text()

    def focusOutEvent(self, e):
        self.stop()
        super().focusOutEvent(e)

    def keyPressEvent(self, e):
        if not self.capturing:
            return super().keyPressEvent(e)
        k = e.key()
        if k in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr):
            return
        if k == Qt.Key.Key_Escape:
            return self.stop()
        if k in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and \
                e.modifiers() == Qt.KeyboardModifier.NoModifier:
            self.stop()
            self.entered.emit("")
            return
        try:
            ks = QKeySequence(e.keyCombination())
        except Exception:
            ks = QKeySequence(int(e.modifiers().value) | int(k))
        self.stop()
        self.entered.emit(ks.toString(QKeySequence.SequenceFormat.PortableText))
