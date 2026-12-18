"""Modern UI: заставка при запуске. Статусы приходят из реальных шагов инициализации MainWindow, закрывается сама."""
import random
from PySide6.QtCore import Qt, QRectF, QTimer, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QColor, QLinearGradient, QRadialGradient, QFont, QGuiApplication
from PySide6.QtWidgets import QWidget, QApplication
from core import current_season
from ui_modern import theme
from ui_modern.theme import T, white, col
from ui_modern.widgets import Particles, anim


class ModernSplash(QWidget):
    W, H = 600, 360

    def __init__(self, cfg, total=8):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self.W, self.H)
        theme.apply(cfg)
        self.total, self.done, self.status, self.frac, self.shim = total, 0, "Запуск…", 0.0, 0.0
        self.parts = Particles(current_season(cfg), 40)
        self.parts.setParent(self)
        self.parts.setGeometry(self.rect())
        g = (QGuiApplication.primaryScreen()).availableGeometry()
        self.move(g.center().x() - self.W // 2, g.center().y() - self.H // 2)
        self._fa = anim(self, 300)
        self._fa.valueChanged.connect(lambda v: (setattr(self, "frac", float(v)), self.update()))
        self.t = QTimer(self)
        self.t.timeout.connect(self._tick)
        self.t.start(33)

    def _tick(self):
        self.shim = (self.shim + 0.02) % 1.4
        self.update()

    def step(self, text):
        """Следующий реальный шаг инициализации: подпись и прогресс."""
        self.done += 1
        self.status = text
        self._fa.stop()
        self._fa.setStartValue(self.frac)
        self._fa.setEndValue(min(1.0, self.done / self.total))
        self._fa.start()
        QApplication.processEvents()

    def finish(self):
        self.t.stop()
        self.parts.set_active(False)
        self.status, self.frac = "Готово", 1.0
        self.update()
        a = QPropertyAnimation(self, b"windowOpacity", self)
        a.setDuration(240)
        a.setStartValue(1.0)
        a.setEndValue(0.0)
        a.finished.connect(self.close)
        a.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(10, 10, -10, -10)
        for i in range(8, 0, -1):
            p.setBrush(QColor(0, 0, 0, 14))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r.adjusted(-i, -i + 4, i, i + 6), 28 + i, 28 + i)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, col(T["bg1"]))
        g.setColorAt(1, col(T["bg0"]))
        p.setBrush(g)
        p.setPen(white(30))
        p.drawRoundedRect(r, 28, 28)
        rg = QRadialGradient(r.center().x(), r.top() + 90, 170)
        rg.setColorAt(0, col(T["acc"], 110))
        rg.setColorAt(1, col(T["acc"], 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rg)
        p.drawEllipse(r.center().x() - 170, r.top() - 80, 340, 340)
        f = QFont(self.font())
        f.setPixelSize(64)
        p.setFont(f)
        p.setPen(white(255))
        p.drawText(QRectF(r.left(), r.top() + 36, r.width(), 80), int(Qt.AlignmentFlag.AlignCenter), "❄")
        f.setPixelSize(30)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(r.left(), r.top() + 122, r.width(), 40), int(Qt.AlignmentFlag.AlignCenter), "SeasonsDesktop")
        f.setBold(False)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(white(160))
        p.drawText(QRectF(r.left(), r.top() + 164, r.width(), 22), int(Qt.AlignmentFlag.AlignCenter), "Your seasons. Your music. Your world.")
        bar = QRectF(r.left() + 60, r.bottom() - 76, r.width() - 120, 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(white(30))
        p.drawRoundedRect(bar, 3, 3)
        fill = QRectF(bar.left(), bar.top(), bar.width() * self.frac, 6)
        gg = QLinearGradient(bar.topLeft(), bar.topRight())
        gg.setColorAt(0, col(T["acc"]))
        gg.setColorAt(1, col(T["acc2"]))
        p.setBrush(gg)
        p.drawRoundedRect(fill, 3, 3)
        if fill.width() > 12:                                       # бегущий блик по заполненной части
            sx = fill.left() + fill.width() * (self.shim - .2)
            sh = QLinearGradient(sx - 30, 0, sx + 30, 0)
            sh.setColorAt(0, white(0))
            sh.setColorAt(.5, white(120))
            sh.setColorAt(1, white(0))
            p.setClipRect(fill)
            p.setBrush(sh)
            p.drawRect(QRectF(sx - 30, fill.top(), 60, 6))
            p.setClipping(False)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(white(150))
        p.drawText(QRectF(bar.left(), bar.bottom() + 10, bar.width(), 20), int(Qt.AlignmentFlag.AlignCenter), self.status)
