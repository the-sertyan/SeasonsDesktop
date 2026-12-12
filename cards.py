"""Карточки: погода, игровой баннер, обложки игр, плитки статистики."""
import math
from datetime import datetime
from PySide6.QtCore import Qt, QRectF, QPointF, QVariantAnimation, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QPainterPath, QPolygonF, QLinearGradient, QFont
from PySide6.QtWidgets import QWidget, QFrame, QLabel, QHBoxLayout, QVBoxLayout, QGridLayout
from core import fmt_long
from controls import IconBtn
from weather import describe
from widgets import PAL, AL

NOPEN = Qt.PenStyle.NoPen
DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
SKY = {"clear": ("#2b7fd9", "#6fc3ff"), "night": ("#0c1633", "#2f3f86"), "cloud": ("#475163", "#8c98ab"),
       "rain": ("#26354d", "#5a7396"), "snow": ("#6384ad", "#cfe1f3"), "storm": ("#2a2640", "#62557f"),
       "fog": ("#69707c", "#b0b7c1")}


class StatTile(QFrame):
    def __init__(self, icon, cap):
        super().__init__()
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(2)
        self.val = QLabel("—")
        self.val.setObjectName("big")
        self.cap = QLabel(f"{icon}  {cap}")
        self.cap.setObjectName("muted")
        v.addWidget(self.val)
        v.addWidget(self.cap)


class WeatherCard(QFrame):
    """Погода в вашем городе: сейчас + прогноз на 4 дня. Город — в настройках."""
    def __init__(self, svc):
        super().__init__()
        self.svc, self.kind = svc, "clear"
        self.setMinimumHeight(176)
        h = QHBoxLayout(self)
        h.setContentsMargins(26, 18, 22, 18)
        h.setSpacing(22)
        self.icon = QLabel("⛅")
        self.icon.setObjectName("wicon")
        mid = QVBoxLayout()
        mid.setSpacing(0)
        self.city = QLabel("Погода")
        self.city.setObjectName("wcity")
        self.temp = QLabel("…")
        self.temp.setObjectName("wtemp")
        self.cond = QLabel("Загрузка…")
        self.cond.setObjectName("wcond")
        self.det = QLabel("")
        self.det.setObjectName("wdet")
        for w in (self.city, self.temp, self.cond, self.det):
            mid.addWidget(w)
        h.addWidget(self.icon)
        h.addLayout(mid, 1)
        self.days = []
        for _ in range(4):
            d = QLabel("")
            d.setObjectName("wday")
            d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.days.append(d)
            h.addWidget(d)
        side = QVBoxLayout()
        ref = IconBtn("refresh", 34, tip="Обновить")
        ref.clicked.connect(svc.refresh)
        side.addWidget(ref)
        side.addStretch()
        h.addLayout(side)
        self.cond.setWordWrap(True)
        self.det.setWordWrap(True)
        svc.updated.connect(self.show_data)
        if svc.data:
            self.show_data(svc.data)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for d in self.days:                   # на узком окне прогноз на дни не помещается
            d.setVisible(self.width() >= 760)

    def show_data(self, d):
        if "error" in d:
            self.city.setText("Погода")
            self.temp.setText("—")
            self.cond.setText(d["error"])
            self.det.setText("Проверьте город в Настройках и интернет")
            self.icon.setText("🌐")
            for x in self.days:
                x.setText("")
            return
        text, emo, self.kind = describe(d["code"], d["day"])
        u = d["unit"]
        self.icon.setText(emo)
        self.city.setText(f"{d['city']}, {d['country']}".strip(", ").upper())
        self.temp.setText(f"{d['temp']}{u}")
        self.cond.setText(text)
        self.det.setText(f"Ощущается {d['feels']}{u}   ·   💧 {d['hum']}%   ·   💨 {d['wind']} км/ч")
        for i, lab in enumerate(self.days):
            if i + 1 < len(d["daily"]):
                date, code, hi, lo = d["daily"][i + 1]
                dn = "Завтра" if i == 0 else DAYS[datetime.strptime(date, "%Y-%m-%d").weekday()]
                lab.setText(f"{dn}\n{describe(code)[1]}\n{hi}° / {lo}°")
            else:
                lab.setText("")
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        c1, c2 = SKY.get(self.kind, SKY["clear"])
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(c1))
        g.setColorAt(1, QColor(c2))
        path = QPainterPath()
        path.addRoundedRect(r, 22, 22)
        p.fillPath(path, QBrush(g))
        p.setClipPath(path)
        p.setPen(NOPEN)
        p.setBrush(QColor(255, 255, 255, 18))
        p.drawEllipse(QPointF(r.right() - 40, r.top() - 30), 150, 150)
        p.drawEllipse(QPointF(r.left() + 60, r.bottom() + 50), 120, 120)


class GameBanner(QFrame):
    """Статус игрового режима и Discord."""
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setObjectName("card")
        h = QHBoxLayout(self)
        h.setContentsMargins(22, 16, 22, 16)
        h.setSpacing(16)
        ic = QLabel("🎮")
        ic.setObjectName("gicon")
        v = QVBoxLayout()
        v.setSpacing(2)
        self.title, self.sub = QLabel(), QLabel()
        self.title.setObjectName("h2")
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        v.addWidget(self.title)
        v.addWidget(self.sub)
        h.addWidget(ic)
        h.addLayout(v, 1)
        self.pill = QLabel()
        self.pill.setObjectName("pill")
        h.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignVCenter)
        self.refresh()

    def refresh(self):
        w = self.win.watcher
        if w.name:
            self.title.setText(f"Сейчас в игре: {w.name}")
            self.sub.setText(f"Сессия: {fmt_long(w.elapsed())}. Игровой режим активен — "
                             "эффекты и музыка подстроены.")
        else:
            self.title.setText("Игровой режим")
            self.sub.setText("Запустите игру из Steam или добавленный .exe — эффекты, музыка и Discord "
                             "подстроятся сами.")
        self.pill.setText(self.win.discord_text())
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 20, 20)
        p.fillPath(path, QColor(PAL["panel"]))
        if self.win.watcher.name:
            c = QColor(PAL["accent"])
            c.setAlpha(110)
            g = QLinearGradient(r.topLeft(), r.topRight())
            g.setColorAt(0, c)
            c2 = QColor(c)
            c2.setAlpha(0)
            g.setColorAt(1, c2)
            p.fillPath(path, QBrush(g))


def fmt_hours(minutes):
    return f"{minutes // 60} ч" if minutes >= 60 else f"{minutes} мин" if minutes else "новая"


class GameCard(QWidget):
    """Обложка игры: подъём и подсветка при наведении, бейдж «В игре»."""
    clicked = Signal(object)

    def __init__(self, game, w=150, h=225):
        super().__init__()
        self.game, self.pm, self.running, self.hv, self.cw, self.ch = game, None, False, 0.0, w, h
        self.setFixedSize(w, h + 12)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(150)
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

    def set_cover(self, pm):
        self.pm = pm.scaled(self.cw * 2, self.ch * 2, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w, h, g = self.cw, self.ch, self.game
        r = QRectF(0, 12 - 7 * self.hv, w, h)
        for i in range(1, 8):                                       # тень
            p.setPen(QPen(QColor(0, 0, 0, int(26 * (1 - i / 8) * (1 + self.hv))), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-i, -i + 5, i, i + 5), 14 + i, 14 + i)
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.setClipPath(path)
        if self.pm:
            p.drawPixmap(r, self.pm, QRectF((self.pm.width() - w * 2) / 2, (self.pm.height() - h * 2) / 2,
                                           w * 2, h * 2))
        else:
            hue = sum(map(ord, g["name"])) * 7 % 360
            gr = QLinearGradient(r.topLeft(), r.bottomRight())
            gr.setColorAt(0, QColor.fromHsl(hue, 150, 105))
            gr.setColorAt(1, QColor.fromHsl((hue + 40) % 360, 160, 55))
            p.fillRect(r, QBrush(gr))
            p.setPen(QColor(255, 255, 255, 200))
            p.setFont(QFont("Segoe UI", int(h * .22), QFont.Weight.Bold))
            p.drawText(r, AL.AlignCenter, g["name"][:1].upper())
        sh = QLinearGradient(0, r.top() + h * .5, 0, r.bottom())
        sh.setColorAt(0, QColor(0, 0, 0, 0))
        sh.setColorAt(1, QColor(0, 0, 0, 215))
        p.fillRect(r, QBrush(sh))
        p.setPen(QColor("white"))
        small = w < 130
        p.setFont(QFont("Segoe UI", 8 if small else 10, QFont.Weight.Bold))
        p.drawText(QRectF(r.left() + 10, r.bottom() - (34 if small else 44), w - 20, 20),
                   AL.AlignLeft | AL.AlignVCenter,
                   p.fontMetrics().elidedText(g["name"], Qt.TextElideMode.ElideRight, w - 20))
        p.setPen(QColor(255, 255, 255, 190))
        p.setFont(QFont("Segoe UI", 7 if small else 9))
        p.drawText(QRectF(r.left() + 10, r.bottom() - (18 if small else 24), w - 20, 16),
                   AL.AlignLeft | AL.AlignVCenter, "🎮 " + fmt_hours(g.get("minutes", 0)))
        if self.running:
            p.setClipping(False)
            p.setPen(NOPEN)
            p.setBrush(QColor(PAL["accent"]))
            p.drawRoundedRect(QRectF(r.left() + 8, r.top() + 8, 74, 22), 11, 11)
            p.setPen(QColor(PAL["on"]))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            p.drawText(QRectF(r.left() + 8, r.top() + 8, 74, 22), AL.AlignCenter, "● В ИГРЕ")
            p.setClipPath(path)
        if self.hv > 0:                                             # подсветка и кнопка play
            p.setClipping(False)
            acc = QColor(PAL["accent"])
            acc.setAlpha(int(255 * self.hv))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(acc, 2.5))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 14, 14)
            c = r.center()
            p.setPen(NOPEN)
            fill = QColor(acc)
            p.setBrush(fill)
            p.drawEllipse(c, 24 * self.hv, 24 * self.hv)
            if self.hv > .5:
                p.setBrush(QColor(PAL["on"]))
                p.drawPolygon(QPolygonF([QPointF(c.x() - 6, c.y() - 11), QPointF(c.x() - 6, c.y() + 11),
                                         QPointF(c.x() + 12, c.y())]))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.game)


class GameGrid(QWidget):
    """Адаптивная сетка карточек игр."""
    def __init__(self, cw=150):
        super().__init__()
        self.cw, self.cards, self._cols = cw, [], 0
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setSpacing(16)

    def set_cards(self, cards):
        for c in self.cards:
            self.g.removeWidget(c)
            c.setParent(None)
            c.deleteLater()
        self.cards, self._cols = cards, 0
        self.relayout()

    def relayout(self):
        cols = max(1, (self.width() + 16) // (self.cw + 16))
        if cols == self._cols and self.g.count() == len(self.cards):
            return
        self._cols = cols
        for c in self.cards:
            self.g.removeWidget(c)
        A = Qt.AlignmentFlag
        for i, c in enumerate(self.cards):
            self.g.addWidget(c, i // cols, i % cols, A.AlignTop | A.AlignLeft)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.relayout()
