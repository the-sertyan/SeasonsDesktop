"""Modern UI: нижняя панель плеера и полноэкранный плеер с размытым фоном из обложки."""
from PySide6.QtCore import Qt, QRectF, QSize, QEasingCurve
from PySide6.QtGui import QPainter, QColor, QLinearGradient, QPixmap
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout
from core import fmt_time
from fullplayer import FullPlayer
from player import PLAYING
from widgets import ElideLabel
from ui_modern.theme import T, white, col, lab_css
from ui_modern.widgets import MButton, MCover, MSeek, anim, label


class MPlayerBar(QWidget):
    """Плавающая стеклянная панель: обложка (при наведении — «развернуть»), трек, управление, прогресс, громкость."""
    def __init__(self, win):
        super().__init__()
        self.win, self.pl, self.cfg = win, win.player, win.cfg
        self.setFixedHeight(104)
        h = QHBoxLayout(self)
        h.setContentsMargins(30, 12, 30, 22)
        h.setSpacing(18)
        self.cover = MCover(self.pl, 62, 14, hover_arrows=True)
        self.cover.clicked.connect(self.open_full)
        self.cover.setToolTip("Развернуть плеер")
        info = QVBoxLayout()
        info.setSpacing(2)
        info.addStretch()
        self.title, self.artist = ElideLabel(), ElideLabel()
        self.title.setStyleSheet(lab_css(14, 700))
        self.artist.setStyleSheet(lab_css(12, 500, alpha=.62))
        info.addWidget(self.title)
        info.addWidget(self.artist)
        info.addStretch()
        left = self.left = QWidget()
        left.setFixedWidth(300)
        ll = QHBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(12)
        ll.addWidget(self.cover)
        ll.addLayout(info, 1)
        self.heart = MButton("♡", "icon", size=34, tip="В избранное")
        self.heart.clicked.connect(lambda: self.pl.toggle_fav(self.pl.i) if self.pl.i >= 0 else None)
        ll.addWidget(self.heart)
        h.addWidget(left)

        mid = QVBoxLayout()
        mid.setSpacing(0)
        ctr = QHBoxLayout()
        ctr.setSpacing(10)
        ctr.addStretch()
        self.b_shuf = MButton("⇄", "icon", True, 38, "Перемешать")
        self.b_prev = MButton("⏮", "icon", size=40, tip="Назад")
        self.b_play = MButton("▶", "primary", size=48)
        self.b_play.setFixedWidth(48)
        self.b_next = MButton("⏭", "icon", size=40, tip="Вперёд")
        self.b_rep = MButton("↻", "icon", True, 38, "Повтор")
        for b in (self.b_shuf, self.b_prev, self.b_play, self.b_next, self.b_rep):
            ctr.addWidget(b)
        ctr.addStretch()
        mid.addLayout(ctr)
        prog = QHBoxLayout()
        prog.setSpacing(10)
        self.t0, self.t1 = label("0:00", 11, 500, .6), label("0:00", 11, 500, .6)
        self.t0.setFixedWidth(40)
        self.t1.setFixedWidth(40)
        self.t0.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.seek = MSeek(5)
        prog.addWidget(self.t0)
        prog.addWidget(self.seek, 1)
        prog.addWidget(self.t1)
        mid.addLayout(prog)
        h.addLayout(mid, 1)

        right = QHBoxLayout()
        right.setSpacing(6)
        self.b_q = MButton("☰", "icon", True, 36, "Очередь")
        self.b_mini = MButton("▭", "icon", size=36, tip="Мини-плеер (Ctrl+Alt+M)")
        self.b_mute = MButton("🔊", "icon", size=36, tip="Звук")
        self.vol = MSeek(4)
        self.vol.setFixedWidth(96)
        for w in (self.b_q, self.b_mini, self.b_mute, self.vol):
            right.addWidget(w)
        rw = self.rw = QWidget()
        rw.setFixedWidth(280)
        rw.setLayout(right)
        h.addWidget(rw)

        pl, mp = self.pl, self.pl.mp
        self.b_play.clicked.connect(pl.toggle)
        self.b_prev.clicked.connect(lambda: pl.prev())
        self.b_next.clicked.connect(lambda: pl.next())
        self.b_shuf.clicked.connect(lambda c: pl.set_shuffle(c))
        self.b_rep.clicked.connect(lambda: pl.cycle_repeat())
        self.b_mini.clicked.connect(win.mini.toggle)
        self.b_mute.clicked.connect(win.bar.toggle_mute)
        self.seek.moved.connect(lambda v: mp.setPosition(int(v * max(1, mp.duration()))))
        self.vol.moved.connect(lambda v: win.bar.vol.setValue(int(v * 100)))      # громкость применяет общий обработчик
        pl.changed.connect(self.refresh)
        pl.favs.connect(self.refresh_heart)
        pl.modes.connect(self.refresh_modes)
        pl.volume_changed.connect(self.on_volume)
        mp.playbackStateChanged.connect(self.refresh_play)
        mp.positionChanged.connect(self.on_pos)
        mp.durationChanged.connect(lambda _: self.on_pos(mp.position()))
        self.refresh()
        self.refresh_modes()
        self.refresh_play()
        self.on_volume(self.cfg["volume"])

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = self.width()
        wide, mid = w >= 1060, w >= 780
        self.vol.setVisible(wide)
        self.b_mini.setVisible(wide)
        self.b_mute.setVisible(mid)
        self.b_shuf.setVisible(mid)
        self.b_rep.setVisible(mid)
        self.heart.setVisible(mid)
        self.left.setFixedWidth(300 if wide else 230 if mid else 62)
        self.title.setVisible(mid)
        self.artist.setVisible(mid)
        self.rw.setFixedWidth(280 if wide else 90 if mid else 46)
        self.layout().setContentsMargins(30 if mid else 18, 12, 30 if mid else 18, 22)

    def open_full(self):
        self.win.modern.open_full()

    def refresh(self):
        t = self.pl.cur
        self.title.setText(t["title"] if t else "Seasons Desktop")
        self.artist.setText((t["artist"] or "Неизвестный исполнитель") if t else "Выберите музыку")
        self.cover.set_index(self.pl.i if t else None)
        self.refresh_heart()

    def refresh_heart(self):
        fav = self.pl.i >= 0 and self.pl.is_fav(self.pl.i)
        self.heart.setText("♥" if fav else "♡")
        self.heart.setChecked(fav) if self.heart.isCheckable() else None

    def refresh_play(self, *_):
        self.b_play.setText("⏸" if self.pl.mp.playbackState() == PLAYING else "▶")

    def refresh_modes(self):
        self.b_shuf.setChecked(bool(self.cfg["shuffle"]))
        r = self.cfg["repeat"]
        self.b_rep.setChecked(r > 0)
        self.b_rep.setText("↻¹" if r == 2 else "↻")

    def on_pos(self, ms):
        d = self.pl.mp.duration()
        self.seek.set_value(ms / d if d else 0)
        self.t0.setText(fmt_time(ms))
        self.t1.setText(fmt_time(d))

    def on_volume(self, v):
        self.vol.set_value(v / 100)
        self.b_mute.setText("🔇" if v == 0 else "🔉" if v < 40 else "🔊")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(16, 4, -16, -12)
        for i in range(6, 0, -1):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 12))
            p.drawRoundedRect(r.adjusted(-i, -i + 4, i, i + 5), 26 + i, 26 + i)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QColor(22, 28, 48, 232))
        g.setColorAt(1, QColor(12, 16, 30, 242))
        p.setBrush(g)
        p.setPen(white(26))
        p.drawRoundedRect(r, 26, 26)
        gl = QLinearGradient(r.topLeft(), r.topRight())                     # тонкий сезонный блик по верхней кромке
        gl.setColorAt(0, col(T["acc"], 0))
        gl.setColorAt(.5, col(T["acc"], 90))
        gl.setColorAt(1, col(T["acc2"], 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gl)
        p.drawRoundedRect(QRectF(r.left() + 40, r.top(), r.width() - 80, 1.5), 1, 1)


class ModernFullPlayer(FullPlayer):
    """Полноэкранный плеер: фон — размытая обложка с плавной сменой; остальное (текст, управление) общее с Classic."""
    def __init__(self, win):
        super().__init__(win)
        self.bg_old = self.bg_new = None
        self.bg_k = 1.0
        self._bg_key = None
        self._ba = anim(self, 600, QEasingCurve.Type.InOutQuad)
        self._ba.valueChanged.connect(lambda v: (setattr(self, "bg_k", float(v)), self.update()))
        self.pl.changed.connect(self._cover_changed)

    def _blur(self, key):
        pm = self.pl._pm.get(key) if key is not None else None
        if pm is None:
            return None
        small = pm.toImage().scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        return QPixmap.fromImage(small)

    def _cover_changed(self):
        key = self.pl.covers.get(self.pl.i)
        if key == self._bg_key:
            return
        self._bg_key = key
        self.bg_old, self.bg_new = self.bg_new, self._blur(key)
        self._ba.stop()
        self._ba.setStartValue(0.0)
        self._ba.setEndValue(1.0)
        self._ba.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(8, 11, 22))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = self.rect()
        if self.bg_old is not None and self.bg_k < 1:
            p.setOpacity(1 - self.bg_k)
            p.drawPixmap(r, self.bg_old)
        if self.bg_new is not None:
            p.setOpacity(self.bg_k if self.bg_old is not None else 1.0)
            p.drawPixmap(r, self.bg_new)
        p.setOpacity(1.0)
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0, QColor(6, 9, 20, 120))
        g.setColorAt(.55, QColor(6, 9, 20, 170))
        g.setColorAt(1, QColor(4, 6, 14, 235))
        p.fillRect(r, g)
