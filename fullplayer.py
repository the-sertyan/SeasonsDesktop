"""Полноэкранный плеер: большая обложка, название и синхронный текст песни."""
from PySide6.QtCore import Qt, QPropertyAnimation, QEasingCurve, QPoint
from PySide6.QtGui import QPainter, QColor, QLinearGradient
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QBoxLayout, QLabel
from widgets import Cover, ElideLabel, tool, PAL
from player_ui import Transport, CollapseBtn
from lyrics import LyricsView


class FullPlayer(QWidget):
    def __init__(self, win):
        super().__init__(win)
        self.win, pl = win, win.player
        self.pl, self.portrait = pl, None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.hide()
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 18, 28, 18)
        v.setSpacing(10)
        top = QHBoxLayout()
        self.cap = QLabel("")
        self.cap.setStyleSheet("color:#ffffffaa;font-weight:700;letter-spacing:1px;background:transparent")
        self.lbtn = tool("📝  Текст", "chip", True, tip="Показать или скрыть текст песни")
        self.lbtn.setFixedHeight(40)
        self.lbtn.setChecked(bool(win.cfg["lyrics_show"]))
        self.lbtn.toggled.connect(self.set_lyrics)
        self.down = CollapseBtn()                       # справа сверху
        self.down.clicked.connect(self.close_)
        gap = QWidget()
        gap.setFixedWidth(self.lbtn.sizeHint().width() + 44 + 8)     # чтобы подпись была по центру
        top.addWidget(gap)
        top.addStretch()
        top.addWidget(self.cap)
        top.addStretch()
        top.addWidget(self.lbtn)
        top.addWidget(self.down)
        v.addLayout(top)
        self.body = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.body.setSpacing(36)
        left = QVBoxLayout()
        left.addStretch()
        cv = Cover(pl, 330, 26)
        left.addWidget(cv, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title, self.artist = ElideLabel(), ElideLabel()
        self.title.setStyleSheet("font-size:26px;font-weight:800;color:#fff;background:transparent")
        self.artist.setStyleSheet("font-size:16px;color:#ffffffb0;background:transparent")
        left.addSpacing(8)
        left.addWidget(self.title)
        left.addWidget(self.artist)
        left.addStretch()
        self.left = QWidget()
        self.left.setFixedWidth(360)
        self.left.setLayout(left)
        self.lyr = LyricsView(pl, win.lyrics)
        self.lyr.seek.connect(pl.mp.setPosition)
        self.body.addStretch(0)                         # раздвигаются, когда текст скрыт: трек по центру
        self.body.addWidget(self.left)
        self.body.addWidget(self.lyr, 1)
        self.body.addStretch(0)
        v.addLayout(self.body, 1)
        tr = Transport(pl, win.cfg)
        tr.setMaximumWidth(760)
        v.addWidget(tr, 0, Qt.AlignmentFlag.AlignHCenter)
        for s in (pl.changed, pl.modes):
            s.connect(self.refresh)
        self.anim = QPropertyAnimation(self, b"pos", self)
        self.anim.setDuration(260)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.finished.connect(self._done)
        self.set_lyrics(self.lbtn.isChecked(), save=False)
        self.refresh()

    def set_lyrics(self, on, save=True):
        """Текст включён: данные трека слева, текст справа. Выключен: данные трека по центру."""
        self.lyr.setVisible(on)
        self.body.setStretch(0, 0 if on else 1)
        self.body.setStretch(2, 1 if on else 0)
        self.body.setStretch(3, 0 if on else 1)
        al = Qt.AlignmentFlag.AlignLeft if on else Qt.AlignmentFlag.AlignHCenter
        self.title.setAlignment(al | Qt.AlignmentFlag.AlignVCenter)
        self.artist.setAlignment(al | Qt.AlignmentFlag.AlignVCenter)
        if save:
            self.win.cfg["lyrics_show"] = bool(on)
            self.win.cfg.save()

    def refresh(self, *_):
        t = self.pl.cur
        self.title.setText(t["title"] if t else "Ничего не играет")
        self.artist.setText((t["artist"] or "Неизвестный исполнитель") if t else "")
        self.cap.setText(self.pl.wave.label().upper() if self.pl.wave else "СЕЙЧАС ИГРАЕТ")
        self.update()

    def set_portrait(self, on):
        if on != self.portrait:
            self.portrait = on
            self.body.setDirection(QBoxLayout.Direction.TopToBottom if on else QBoxLayout.Direction.LeftToRight)
            self.left.setFixedWidth(16777215) if on else self.left.setFixedWidth(360)
            self.lyr.setMinimumHeight(180 if on else 0)

    def open(self):
        self.setGeometry(self.win.rect())
        self.set_portrait(self.win.width() < 960 or self.win.height() > self.win.width() * 1.15)
        self.show()
        self.raise_()
        self.setFocus()
        self.anim.stop()
        self.anim.setStartValue(QPoint(0, self.height()))
        self.anim.setEndValue(QPoint(0, 0))
        self._closing = False
        self.anim.start()

    def close_(self):
        self._closing = True
        self.anim.stop()
        self.anim.setStartValue(self.pos())
        self.anim.setEndValue(QPoint(0, self.height()))
        self.anim.start()

    def _done(self):
        if getattr(self, "_closing", False):
            self.hide()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close_()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        t = self.pl.tint(self.pl.i) if self.pl.i >= 0 else None
        c = QColor(t) if t else QColor(PAL["accent"])
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0, QColor((c.red() * 6 + 18) // 8, (c.green() * 6 + 20) // 8, (c.blue() * 6 + 30) // 8))
        g.setColorAt(1, QColor(10, 12, 20))
        p.fillRect(self.rect(), g)
