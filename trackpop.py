"""Всплывающее уведомление о новом треке (обложка, название, исполнитель)."""
from PySide6.QtCore import Qt, QTimer, QPropertyAnimation, QRectF
from PySide6.QtGui import QPainter, QColor, QGuiApplication, QFont
from PySide6.QtWidgets import QWidget
from player import PLAYING
from widgets import PAL


class TrackPopup(QWidget):
    W, H = 360, 96

    def __init__(self, win):
        super().__init__()
        self.win, self.pl = win, win.player
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                            Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(self.W, self.H)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.setDuration(220)
        self.fade.finished.connect(lambda: self.hide() if self.windowOpacity() < 0.05 else None)
        self.wait = QTimer(self)
        self.wait.setSingleShot(True)
        self.wait.timeout.connect(self.show_now)
        self.life = QTimer(self)
        self.life.setSingleShot(True)
        self.life.timeout.connect(lambda: self._fade(0))
        self.last = -2

    def on_track(self):
        if self.win.cfg["notify_track"] and self.pl.i != self.last and self.pl.i >= 0:
            self.wait.start(500)                          # при быстром листании показываем только последний трек

    def show_now(self):
        pl, win = self.pl, self.win
        if pl.i == self.last or pl.mp.playbackState() != PLAYING or win.isActiveWindow() or not win.cfg["notify_track"]:
            return
        try:
            from winutil import fullscreen_app_active
            if win.cfg["pause_fs"] and fullscreen_app_active():
                return
        except Exception:
            pass
        self.last, t = pl.i, pl.cur
        self.t, self.pm = t, pl.thumb(pl.i, 72, 14)
        g = (win.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        self.move(g.right() - self.W - 20, g.bottom() - self.H - 20)
        self.setWindowOpacity(0)
        self.show()
        self._fade(1)
        self.life.start(4500)
        self.update()

    def _fade(self, to):
        self.fade.stop()
        self.fade.setStartValue(self.windowOpacity())
        self.fade.setEndValue(to)
        self.fade.start()

    def mousePressEvent(self, e):
        self.hide()
        self.win.present()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 24, 36, 238))
        p.drawRoundedRect(QRectF(1, 1, self.W - 2, self.H - 2), 18, 18)
        p.drawPixmap(12, 12, self.pm)
        f = QFont(self.font())
        f.setPixelSize(15)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("white"))
        r = QRectF(96, 16, self.W - 112, 24)
        p.drawText(r, int(Qt.AlignmentFlag.AlignVCenter), p.fontMetrics().elidedText(self.t["title"], Qt.TextElideMode.ElideRight, int(r.width())))
        f.setBold(False)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 170))
        r = QRectF(96, 42, self.W - 112, 20)
        p.drawText(r, int(Qt.AlignmentFlag.AlignVCenter), p.fontMetrics().elidedText(self.t["artist"] or "Неизвестный исполнитель", Qt.TextElideMode.ElideRight, int(r.width())))
        p.setPen(QColor(PAL["accent"]))
        p.drawText(QRectF(96, 64, 200, 18), int(Qt.AlignmentFlag.AlignVCenter), "♪ Сейчас играет")
