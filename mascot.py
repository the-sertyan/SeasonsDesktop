"""Маскот в сайдбаре: реагирует на время суток, погоду, музыку и долгую работу."""
import math, random, time
from datetime import date, datetime
from PySide6.QtCore import Qt, QTimer, QRectF
from PySide6.QtGui import QPainter, QFont, QColor
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QWidget
from core import current_season
from weather import describe

AL = Qt.AlignmentFlag
EMO = {"winter": "⛄", "autumn": "🎃", "spring": "🌷", "summer": "🌻"}


class Mascot(QWidget):
    """Машина состояний: night / morning / day / evening / rain / snow / tired (+ музыка поверх)."""
    def __init__(self, win):
        super().__init__()
        self.win, self.cfg, self.t = win, win.cfg, 0.0
        self.state, self.last_change, self.cooldown, self._sun = "day", 0.0, 300.0, None
        self.music, self.yawn_at = False, time.time() + 20
        self.setFixedHeight(96)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.step)
        self.timer.start(50)

    def sun_times(self):
        today = date.today()
        if self._sun and self._sun[0] == today:
            return self._sun[1]
        res, g = (7.0, 19.0), self.cfg["geo"]
        if g:
            try:
                from astral import LocationInfo
                from astral.sun import sun
                s = sun(LocationInfo("c", "c", "UTC", g["lat"], g["lon"]).observer, date=today,
                        tzinfo=datetime.now().astimezone().tzinfo)
                res = (s["sunrise"].hour + s["sunrise"].minute / 60, s["sunset"].hour + s["sunset"].minute / 60)
            except Exception:
                pass
        self._sun = (today, res)
        return res

    def target(self):
        if self.win.activity.cont >= self.cfg["tired_h"] * 3600:
            return "tired"
        n = datetime.now()
        h, (sr, ss) = n.hour + n.minute / 60, self.sun_times()
        if h < sr - .5 or h > ss + 1:
            return "night"
        d = self.win.weather.data
        if d and "error" not in d:
            kind = describe(d["code"], d["day"])[2]
            if kind in ("rain", "storm"):
                return "rain"
            if kind == "snow":
                return "snow"
        return "morning" if h < sr + 3 else "evening" if h > ss - 2 else "day"

    def step(self):
        if not self.isVisible():
            return
        self.t += .05
        self.music = self.win.player.mp.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        if self.cfg["mascot_live"] and int(self.t * 20) % 100 == 0:       # раз в 5 с
            tgt, now = self.target(), time.time()
            # смена настроения — не чаще раз в 5–10 минут (музыка реагирует мгновенно)
            if tgt != self.state and now - self.last_change >= self.cooldown:
                self.state, self.last_change, self.cooldown = tgt, now, random.uniform(300, 600)
        self.update()

    def _txt(self, p, s, x, y, size, alpha=1.0):
        p.save()
        p.setOpacity(alpha)
        p.setFont(QFont("Segoe UI Emoji", size))
        p.drawText(QRectF(x - 30, y - 22, 60, 44), AL.AlignCenter, s)
        p.restore()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, t = self.width(), self.height(), self.t
        emo = EMO[current_season(self.cfg)]
        if not self.cfg["mascot_live"]:
            self._txt(p, emo, w / 2, h / 2 + math.sin(t * 2.2) * 4, 34)
            return
        st, cx, cy = self.state, w / 2, h / 2 + 4
        bob, ang, sy, op = math.sin(t * 2.2) * 4, 0.0, 1.0, 1.0
        if self.music:                                          # танцует
            bob, ang = math.sin(t * 7) * 5, math.sin(t * 5) * 10
        elif st == "night":
            bob, op = math.sin(t) * 2, .8
        elif st == "tired":
            bob, ang = math.sin(t * 1.2) * 2, 8 + math.sin(t) * 2
        elif st == "morning":
            sy = 1 + .06 * math.sin(t * 1.5)                     # потягивается
        p.save()
        p.translate(cx, cy + bob)
        p.rotate(ang)
        p.scale(1, sy)
        p.setOpacity(op)
        p.setFont(QFont("Segoe UI Emoji", 34))
        p.drawText(QRectF(-40, -28, 80, 56), AL.AlignCenter, emo)
        p.restore()
        if st == "night":
            self._txt(p, "🌙", cx + 52, 20, 16)
            z = (t * 12) % 36
            self._txt(p, "💤", cx + 38, cy - 10 - z, 12, 1 - z / 36)
        elif st == "morning":
            self._txt(p, "🌅", cx - 54, 20, 16)
        elif st == "day" and not self.music:
            self._txt(p, "✨", cx + 50, 20 + math.sin(t * 2) * 3, 14, .6 + .4 * math.sin(t * 3))
        elif st == "evening":
            self._txt(p, "🌇", cx - 54, 20, 16)
        elif st == "rain":
            self._txt(p, "☂️", cx + 48, 22, 16)
            p.setPen(QColor(120, 170, 255, 190))
            for k in range(8):
                x, y = (cx - 50 + k * 14) % w, (t * 90 + k * 31) % h
                p.drawLine(int(x), int(y), int(x - 2), int(y + 8))
        elif st == "snow":
            for k in range(4):
                self._txt(p, "❄", (cx - 48 + k * 32 + math.sin(t + k) * 6), (t * 22 + k * 24) % h, 9, .8)
        elif st == "tired":
            if time.time() > self.yawn_at:
                self._txt(p, "🥱", cx + 46, 22, 18 + int(2 * math.sin(t * 4)))
                if time.time() > self.yawn_at + 3:
                    self.yawn_at = time.time() + 20
            else:
                self._txt(p, "😪", cx + 46, 22, 12, .7)
        if self.music:
            for k in range(3):
                ph = (t * .9 + k / 3) % 1
                self._txt(p, "♪♫♬"[k], cx - 36 + k * 36 + math.sin(t * 2 + k) * 6, cy - 4 - ph * 44, 12, 1 - ph)
