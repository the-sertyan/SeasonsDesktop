"""Прозрачное click-through окно поверх рабочего стола: частицы, сугробы, трактор."""
import math, random, time
from PySide6.QtCore import Qt, QTimer, QPointF, QRectF
from PySide6.QtGui import QPainter, QColor, QPen, QPainterPath
from PySide6.QtWidgets import QWidget
from core import effect_season, fullscreen_app_active

CELL = 8
LEAF = [QColor(214, 90, 30, 235), QColor(232, 150, 40, 235),
        QColor(176, 52, 32, 235), QColor(224, 190, 60, 235)]
DENSITY = {"winter": 5, "autumn": 0.7, "spring": 4, "summer": 1.4}
NOPEN = Qt.PenStyle.NoPen


def paint_tractor(p, color, ang):
    """Рисует трактор (смотрит вправо), точка (0,0) — земля под центром."""
    c = QColor(color)
    p.setPen(NOPEN)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(-5, -42, 52, 22), 5, 5)
    p.setBrush(c.darker(118))
    p.drawRoundedRect(QRectF(-46, -66, 40, 44), 6, 6)
    p.setBrush(QColor(170, 215, 245))
    p.drawRoundedRect(QRectF(-41, -61, 30, 20), 3, 3)
    p.setBrush(QColor(255, 236, 150))
    p.drawEllipse(QPointF(46, -32), 3.5, 3.5)
    p.setBrush(QColor(40, 40, 44))
    p.drawRect(QRectF(32, -56, 5, 16))
    p.setBrush(QColor(242, 192, 50))
    p.drawRoundedRect(QRectF(52, -36, 7, 36), 3, 3)
    p.setPen(QPen(QColor(120, 120, 125), 4))
    p.drawLine(QPointF(44, -26), QPointF(54, -14))
    for cx, cy, r in ((-28, -20, 20), (28, -11, 11)):
        p.setPen(NOPEN)
        p.setBrush(QColor(28, 28, 32))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.save()
        p.translate(cx, cy)
        p.rotate(ang)
        p.setPen(QPen(QColor(150, 150, 155), 3))
        p.drawLine(QPointF(-r * .7, 0), QPointF(r * .7, 0))
        p.drawLine(QPointF(0, -r * .7), QPointF(0, r * .7))
        p.restore()


class P:
    __slots__ = ("x", "y", "s", "ph", "r", "vr", "c")


class Overlay(QWidget):
    def __init__(self, cfg, screen, saver=False, season=None, dim=0):
        super().__init__()
        self.cfg = cfg
        self.saver, self.force_season, self.dim, self.suspend = saver, season, dim, False
        F, A = Qt.WindowType, Qt.WidgetAttribute
        flags = F.FramelessWindowHint | F.WindowStaysOnTopHint | F.Tool | F.NoDropShadowWindowHint
        self.setWindowFlags(flags if saver else flags | F.WindowTransparentForInput)
        self.setAttribute(A.WA_TranslucentBackground)
        self.setAttribute(A.WA_ShowWithoutActivating)
        g = screen.geometry() if saver else screen.availableGeometry()   # без панели задач
        self.setGeometry(g)
        self.W, self.H = g.width(), g.height()
        self.pile = [0.0] * (self.W // CELL + 2)
        self.pile_season = None
        self.season = None
        self.parts, self.splash, self.smoke = [], [], []
        self.tractor = None                     # [x, направление]
        self.call = False
        self.game = False
        self.slant = -0.11
        self.t = self.tr_last = self.smoke_at = 0.0
        self.fs, self.fs_at, self.cur_fps, self.cur_op = False, 0.0, 0, -1
        self.last = time.perf_counter()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(33)

    def call_tractor(self):
        self.call = True

    # ---------- частицы ----------
    def target(self):
        return int(self.cfg["density"] * DENSITY[self.season])

    def spawn(self, top):
        p, s = P(), self.season
        p.x = random.uniform(-50, self.W + 50)
        p.y = random.uniform(-40, -5) if top and s != "summer" else random.uniform(0, self.H)
        p.ph = random.uniform(0, 6.28)
        p.r, p.vr = random.uniform(0, 360), random.uniform(-120, 120)
        p.c = random.randrange(len(LEAF))
        lo, hi = {"winter": (1.2, 3.6), "autumn": (6, 10), "spring": (0.8, 1.4),
                  "summer": (1.5, 3.2)}[s]
        p.s = random.uniform(lo, hi)
        return p

    def respawn(self, p):
        p.x = random.uniform(-150, self.W + 250)
        p.y = random.uniform(-40, -5)

    def land(self, x, amt):
        if self.pile_season != self.season:
            return
        cap, c = self.cfg["pile_max"], int(x) // CELL
        for d, w in ((0, 1), (-1, .6), (1, .6), (-2, .3), (2, .3)):
            i = c + d
            if 0 <= i < len(self.pile):
                self.pile[i] = min(cap, self.pile[i] + amt * w)

    # ---------- сугробы и трактор ----------
    def update_pile(self, dt):
        cfg, s = self.cfg, self.season
        want = s if s in ("winter", "autumn") else None
        if self.pile_season != want:            # смена сезона: старое тает
            if max(self.pile) <= 0.3:
                self.pile = [0.0] * len(self.pile)
                self.pile_season = want
            else:
                self.pile = [max(0.0, h - 25 * dt) for h in self.pile]
            self.tractor, self.call = None, False
            return
        if not (want and cfg["tractor"]):
            self.tractor, self.call = None, False
            return
        sz = cfg["tractor_size"] / 100
        tr = self.tractor
        if tr is None:
            mode = cfg["tractor_mode"]
            if self.call or (mode == "auto" and max(self.pile) > 10) or \
                    (mode == "patrol" and self.t - self.tr_last > 18):
                d = random.choice((-1, 1))
                self.tractor = [-120 * sz if d > 0 else self.W + 120 * sz, d]
                self.call = False
            return
        self.call = False
        tr[0] += tr[1] * 90 * cfg["tractor_speed"] / 100 * dt
        a = max(0, int((tr[0] - 60 * sz) // CELL))
        b = min(len(self.pile), int((tr[0] + 70 * sz) // CELL) + 1)
        for i in range(a, b):
            self.pile[i] = 0.0
        if tr[0] < -130 * sz or tr[0] > self.W + 130 * sz:
            self.tractor, self.tr_last = None, self.t

    def update_smoke(self, dt):
        tr, sz = self.tractor, self.cfg["tractor_size"] / 100
        if tr and self.cfg["tractor_smoke"]:
            self.smoke_at -= dt
            if self.smoke_at <= 0 and len(self.smoke) < 40:
                self.smoke_at = 0.1
                self.smoke.append([tr[0] + tr[1] * 34 * sz, self.H - 62 * sz, 0.0, -tr[1] * 12])
        for s in self.smoke:
            s[2] += dt
            s[1] -= 22 * dt
            s[0] += s[3] * dt
        self.smoke = [s for s in self.smoke if s[2] < 1.3]

    # ---------- такт ----------
    def tick(self):
        now = time.perf_counter()
        dt, self.last = min(now - self.last, 0.1), now
        cfg = self.cfg
        if cfg["pause_fs"]:
            if now - self.fs_at > 2:
                self.fs_at, self.fs = now, fullscreen_app_active()
        else:
            self.fs = False
        if not self.saver and (not cfg["effects"] or self.fs or self.suspend or
                               (self.game and cfg["game_hide_fx"])):
            if self.isVisible():
                self.hide()
            self.timer.setInterval(500)
            self.cur_fps = 0
            return
        if self.cur_fps != cfg["fps"]:
            self.cur_fps = cfg["fps"]
            self.timer.setInterval(1000 // max(10, cfg["fps"]))
        if not self.saver and cfg["opacity"] != self.cur_op:
            self.cur_op = cfg["opacity"]
            self.setWindowOpacity(self.cur_op / 100)
        if not self.isVisible():
            self.show()
        self.t += dt
        s = self.force_season or effect_season(cfg)
        if s != self.season:
            self.season = s
            self.splash.clear()
            self.parts = [self.spawn(False) for _ in range(self.target())]
        k = max(0.1, cfg["speed"] / 50)
        wind = (cfg["wind"] - 50) * 1.6
        self.slant = (-70 + wind * 1.5) / 620
        self.update_pile(dt)
        self.update_smoke(dt)
        n = self.target()
        del self.parts[n:]
        for _ in range(min(6, n - len(self.parts))):
            self.parts.append(self.spawn(True))

        H, W, t, pile = self.H, self.W, self.t, self.pile
        last = len(pile) - 1
        for p in self.parts:
            if s == "winter":
                p.y += (35 + p.s * 18) * k * dt
                p.x += (math.sin(t * .8 + p.ph) * 22 + wind) * k * dt
                if p.y >= H - pile[min(max(int(p.x) // CELL, 0), last)]:
                    self.land(p.x, .5 + p.s * .1)
                    self.respawn(p)
            elif s == "autumn":
                p.y += (40 + p.s * 5) * k * dt
                p.x += (math.sin(t * 1.3 + p.ph) * 45 + 10 + wind) * k * dt
                p.r += p.vr * k * dt
                if p.y >= H - pile[min(max(int(p.x) // CELL, 0), last)]:
                    self.land(p.x, 2.2)
                    self.respawn(p)
            elif s == "spring":
                p.y += (520 + p.s * 120) * k * dt
                p.x += (-70 + wind * 1.5) * k * dt
                if p.y >= H - random.uniform(0, 6):
                    if len(self.splash) < 120:
                        self.splash.append([p.x, H - 2, 0.0])
                    self.respawn(p)
            else:
                p.x += (math.sin(t * .5 + p.ph) * 14 + 6 + wind * .5) * k * dt
                p.y += (math.cos(t * .4 + p.ph) * 10 - 5) * k * dt
                p.y = H + 20 if p.y < -20 else -20 if p.y > H + 20 else p.y
            if s != "spring":
                p.x = -60 if p.x > W + 60 else W + 60 if p.x < -60 else p.x
            elif p.x < -300 or p.x > W + 400:
                self.respawn(p)
            if s == "summer":
                p.x = -20 if p.x > W + 20 else W + 20 if p.x < -20 else p.x
        if s == "spring":
            for sp in self.splash:
                sp[2] += dt
            self.splash = [sp for sp in self.splash if sp[2] < .35]
        self.update()

    # ---------- рисование ----------
    def paintEvent(self, _):
        s = self.season
        if not s:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(NOPEN)
        W, H = self.W, self.H
        if self.saver and self.dim:
            p.fillRect(0, 0, W, H, QColor(0, 0, 0, int(self.dim * 2.55)))
        if s == "summer":
            for q in self.parts:
                a = int(110 + 90 * math.sin(self.t * 1.5 + q.ph))
                p.setBrush(QColor(255, 226, 120, a // 4))
                p.drawEllipse(QPointF(q.x, q.y), q.s * 3, q.s * 3)
                p.setBrush(QColor(255, 240, 170, a))
                p.drawEllipse(QPointF(q.x, q.y), q.s, q.s)
        elif s == "winter":
            for q in self.parts:
                p.setBrush(QColor(255, 255, 255, int(130 + q.s * 35)))
                p.drawEllipse(QPointF(q.x, q.y), q.s, q.s)
        elif s == "autumn":
            for q in self.parts:
                p.save()
                p.translate(q.x, q.y)
                p.rotate(q.r)
                p.setBrush(LEAF[q.c])
                p.drawEllipse(QRectF(-q.s, -q.s * .5, q.s * 2, q.s))
                p.restore()
        else:
            p.setPen(QPen(QColor(150, 195, 255, 140), 1.3))
            for q in self.parts:
                L = q.s * 15
                p.drawLine(QPointF(q.x, q.y), QPointF(q.x + L * self.slant, q.y + L))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for x, y, age in self.splash:
                p.setPen(QPen(QColor(170, 210, 255, int(160 * (1 - age / .35))), 1.2))
                r = 2 + age * 18
                p.drawEllipse(QRectF(x - r, y - r * .4, r * 2, r * .8))
            p.setPen(NOPEN)

        if max(self.pile) >= 0.5:
            path = QPainterPath()
            path.moveTo(0, H)
            for i, h in enumerate(self.pile):
                path.lineTo(i * CELL, H - h)
            path.lineTo(W, H)
            path.closeSubpath()
            p.setPen(NOPEN)
            p.setBrush(QColor(246, 250, 255, 240) if self.pile_season == "winter"
                       else QColor(168, 94, 34, 235))
            p.drawPath(path)
        if self.tractor:
            x, d = self.tractor
            sz = self.cfg["tractor_size"] / 100
            p.save()
            p.translate(x, H)
            if d < 0:
                p.scale(-1, 1)
            p.scale(sz, sz)
            paint_tractor(p, self.cfg["tractor_color"], x * 3 / sz)
            p.restore()
        sz = self.cfg["tractor_size"] / 100
        p.setPen(NOPEN)
        for x, y, age, _dx in self.smoke:
            p.setBrush(QColor(120, 120, 125, int(120 * (1 - age / 1.3))))
            r = (4 + age * 9) * sz
            p.drawEllipse(QPointF(x, y), r, r)
