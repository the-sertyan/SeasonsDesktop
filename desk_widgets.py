"""Виджеты рабочего стола: часы/секундомер, погода, валюты, акции, системный монитор, сеть, учёт времени.
Все — перетаскиваемые (режим перемещения или зажатые Ctrl+Alt), по умолчанию click-through:
клики проходят насквозь везде, кроме интерактивных зон самих виджетов."""
import time
from collections import deque
from datetime import datetime
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QRect, QObject
from PySide6.QtGui import QPainter, QColor, QPen, QPainterPath, QFont, QCursor, QGuiApplication
from PySide6.QtWidgets import QWidget
from core import current_season, fmt_long
from widgets import PAL
from winutil import set_click_through, ctrl_alt, snap_delta, save_geom, restore_geom, clamp_visible
from weather import describe
from activity import CATS

AL, NOPEN = Qt.AlignmentFlag, Qt.PenStyle.NoPen
FONTS = {"winter": "Segoe UI Light", "autumn": "Georgia", "spring": "Segoe UI Semilight",
         "summer": "Segoe UI Semibold"}
DECOR = {"winter": "❄", "autumn": "🍂", "spring": "🌷", "summer": "🌻"}
WD = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MON = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
       "октября", "ноября", "декабря"]


def txt(p, x, y, s, px=14, col=None, bold=False, fam=None, w=400, align=AL.AlignLeft):
    f = QFont(fam or "Segoe UI")
    f.setPixelSize(px)
    f.setBold(bold)
    p.setFont(f)
    p.setPen(col or QColor(PAL["text"]))
    p.drawText(QRectF(x, y, w, px * 1.7), align | AL.AlignVCenter, s)


def muted():
    return QColor(PAL["muted"])


def bar(p, x, y, w, h, frac, col):
    bg = QColor(PAL["muted"])
    bg.setAlpha(60)
    p.setPen(NOPEN)
    p.setBrush(bg)
    p.drawRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)
    if frac and frac > 0:
        p.setBrush(col)
        p.drawRoundedRect(QRectF(x, y, max(h, w * min(1.0, frac)), h), h / 2, h / 2)


def heat(f):
    return QColor("#ef5350") if f > .85 else QColor("#ffa726") if f > .6 else QColor(PAL["accent"])


def fmt_speed(b):
    return f"{b / 1048576:.1f} МБ/с" if b >= 1048576 else f"{b / 1024:.0f} КБ/с"


class DeskWidget(QWidget):
    key, size0, size1, interval = "", (250, 120), None, 1000

    def __init__(self, win):
        super().__init__()
        F = Qt.WindowType
        self.setWindowFlags(F.Tool | F.FramelessWindowHint | F.WindowStaysOnTopHint | F.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.win, self.cfg = win, win.cfg
        self.expanded, self.edit, self._drag, self._ct = False, False, None, None
        self.setFixedSize(*self.size0)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(self.interval)

    # ---- переопределяется в потомках ----
    def tick(self):
        pass

    def body(self, p, w, h):
        pass

    def zones(self):
        return []

    def on_click(self, pt):
        pass

    def refresh_layout(self):
        pass

    def dispose(self):
        self.timer.stop()

    # ---- общее ----
    def _tick(self):
        if self.isVisible():
            self.tick()
            self.update()

    def set_expanded(self, v):
        self.expanded = v
        self.setFixedSize(*(self.size1 if v and self.size1 else self.size0))
        clamp_visible(self)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        path = QPainterPath()
        path.addRoundedRect(QRectF(.5, .5, w - 1, h - 1), 20, 20)
        bg = QColor(PAL["panel"])
        bg.setAlpha(218)
        p.fillPath(path, bg)
        p.setPen(QPen(QColor(255, 255, 255, 36) if not PAL["light"] else QColor(0, 0, 0, 36), 1))
        p.drawPath(path)
        p.setFont(QFont("Segoe UI Emoji", 10))
        p.setPen(QColor(255, 255, 255, 160))
        p.drawText(QRectF(w - 34, 6, 26, 22), AL.AlignCenter, DECOR[current_season(self.cfg)])
        self.body(p, w, h)
        if self.edit:
            acc = QColor(PAL["accent"])
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(acc, 2, Qt.PenStyle.DashLine))
            p.drawPath(path)
            txt(p, 12, h - 22, "✥ перетащите", 11, acc, True)

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.edit or ctrl_alt():
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
        else:
            self.on_click(e.position())
            self.update()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            new = e.globalPosition().toPoint() - self._drag
            dx, dy = snap_delta(QRect(new, self.size()), 0, 20)     # магнит к краям
            self.move(new.x() + dx, new.y() + dy)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.win.widgets.save_one(self)


# ======================= часы / секундомер / таймер =======================
class ClockWidget(DeskWidget):
    key, size0 = "w_clock", (280, 140)

    def __init__(self, win):
        super().__init__(win)
        self.sw_acc, self.sw_t0, self.cd_left, self.cd_t0 = 0.0, None, None, None
        self.mode = None

    def _mode(self):
        m = self.cfg["w_clock_mode"]
        if m != self.mode:
            self.mode, self.sw_acc, self.sw_t0 = m, 0.0, None
            self.cd_left, self.cd_t0 = self.cfg["w_clock_cd"] * 60.0, None
        return m

    def running(self):
        return self.sw_t0 is not None or self.cd_t0 is not None

    def sw_value(self):
        return self.sw_acc + (time.time() - self.sw_t0 if self.sw_t0 else 0)

    def cd_value(self):
        return max(0.0, self.cd_left - (time.time() - self.cd_t0 if self.cd_t0 else 0))

    def toggle(self):
        m = self._mode()
        if m == "stopwatch":
            if self.sw_t0:
                self.sw_acc, self.sw_t0 = self.sw_value(), None
            else:
                self.sw_t0 = time.time()
        elif m == "countdown":
            if self.cd_t0:
                self.cd_left, self.cd_t0 = self.cd_value(), None
            else:
                if self.cd_left <= 0:
                    self.cd_left = self.cfg["w_clock_cd"] * 60.0
                self.cd_t0 = time.time()

    def reset(self):
        self.sw_acc, self.sw_t0, self.cd_t0 = 0.0, None, None
        self.cd_left = self.cfg["w_clock_cd"] * 60.0

    def refresh_layout(self):
        self.mode = None
        self._mode()

    def tick(self):
        self._mode()
        self.timer.setInterval(100 if self.running() else 1000)
        if self.cd_t0 and self.cd_value() <= 0:
            self.cd_left, self.cd_t0 = 0.0, None
            self.win.toast.emit("Таймер ⏰", "Время вышло!")

    def zones(self):
        if self._mode() in ("stopwatch", "countdown"):
            return [QRectF(self.width() - 128, self.height() - 44, 58, 32), QRectF(self.width() - 66, self.height() - 44, 54, 32)]
        return []

    def on_click(self, pt):
        z = self.zones()
        if z and z[0].contains(pt):
            self.toggle()
        elif len(z) > 1 and z[1].contains(pt):
            self.reset()

    def body(self, p, w, h):
        m, fam, acc = self._mode(), FONTS[current_season(self.cfg)], QColor(PAL["accent"])
        now = datetime.now()
        if m in ("clock", "clock_date"):
            txt(p, 18, 10 if m == "clock" else 6, now.strftime("%H:%M"), 62 if m == "clock" else 54, fam=fam, w=w - 30)
            txt(p, w - 70, 30 if m == "clock" else 24, now.strftime(":%S"), 20, acc, True, w=60)
            if m == "clock_date":
                txt(p, 20, h - 44, f"{WD[now.weekday()].capitalize()}, {now.day} {MON[now.month - 1]}", 16, muted(), w=w - 30)
        else:
            v = self.sw_value() if m == "stopwatch" else self.cd_value()
            mm, ss = divmod(int(v), 60)
            s = f"{mm:02d}:{ss:02d}" + (f".{int(v * 10) % 10}" if m == "stopwatch" else "")
            txt(p, 18, 8, s, 54, fam=fam, w=w - 30)
            txt(p, 20, 78, "Секундомер" if m == "stopwatch" else "Обратный отсчёт", 13, muted(), w=150)
            z = self.zones()
            for r, label in zip(z, ("⏸" if self.running() else "▶", "⟲")):
                p.setPen(NOPEN)
                p.setBrush(acc if label != "⟲" else QColor(255, 255, 255, 30))
                p.drawRoundedRect(r, 14, 14)
                p.setPen(QColor(PAL["on"]) if label != "⟲" else QColor(PAL["text"]))
                p.setFont(QFont("Segoe UI Symbol", 12))
                p.drawText(r, AL.AlignCenter, label)


# ======================= погода =======================
class WeatherTile(DeskWidget):
    key, size0, size1, interval = "w_weather", (260, 104), (260, 244), 5000

    def zones(self):
        return [QRectF(0, 0, self.width(), self.height())]

    def on_click(self, pt):
        self.set_expanded(not self.expanded)

    def body(self, p, w, h):
        d = self.win.weather.data
        if not d or "error" in d:
            txt(p, 18, 16, "Погода", 16, bold=True)
            txt(p, 18, 44, (d or {}).get("error", "загрузка…"), 12, muted(), w=w - 30)
            return
        text, emo, _ = describe(d["code"], d["day"])
        p.setFont(QFont("Segoe UI Emoji", 28))
        p.setPen(QColor(PAL["text"]))
        p.drawText(QRectF(10, 12, 64, 56), AL.AlignCenter, emo)
        txt(p, 78, 8, f"{d['temp']}{d['unit']}", 36, bold=True, w=120)
        txt(p, 80, 50, text, 13, w=w - 90)
        txt(p, 80, 68, d["city"].upper(), 10, muted(), True, w=w - 90)
        if self.expanded:
            txt(p, 18, 100, f"Ощущается {d['feels']}{d['unit']}", 12, muted(), w=w - 30)
            txt(p, 18, 120, f"💧 {d['hum']}%    💨 {d['wind']} км/ч", 12, muted(), w=w - 30)
            for i, (day, code, hi, lo) in enumerate(d["daily"][1:5]):
                y = 150 + i * 22
                txt(p, 18, y, datetime.strptime(day, "%Y-%m-%d").strftime("%d.%m"), 12, muted(), w=50)
                txt(p, 70, y - 2, describe(code)[1], 14, w=30)
                txt(p, 110, y, f"{hi}° / {lo}°", 12, w=90)


# ======================= курсы валют и акции =======================
class RatesTile(DeskWidget):
    key, size0, size1, interval = "w_rates", (260, 100), (260, 200), 4000

    def __init__(self, win):
        super().__init__(win)
        self.refresh_layout()

    def codes(self):
        return [c.strip().upper() for c in self.cfg["rates_list"].split(",") if c.strip()][:3]

    def refresh_layout(self):
        n = max(1, len(self.codes()))
        self.size0, self.size1 = (260, 50 + n * 26), (260, 50 + n * 26 + 30 + n * 20)
        self.setFixedSize(*(self.size1 if self.expanded else self.size0))
        self.win.finance.refresh()

    def zones(self):
        return [QRectF(0, 0, self.width(), self.height())]

    def on_click(self, pt):
        self.set_expanded(not self.expanded)

    def body(self, p, w, h):
        f = self.win.finance
        base = self.cfg["rates_base"].strip().upper() or "EUR"
        txt(p, 18, 10, f"Курс · 1 {base} =", 13, muted(), True, w=w - 60)
        r = f.rates.get("r") if f.rates.get("base") == base else None
        for i, c in enumerate(self.codes()):
            v = r.get(c) if r else None
            y = 38 + i * 26
            txt(p, 18, y, c, 16, bold=True, w=60)
            txt(p, 90, y, f"{v:.4f}" if v else "—", 18, w=w - 110, align=AL.AlignRight)
        if self.expanded:
            y0 = 38 + len(self.codes()) * 26 + 8
            st = f.stamp.get("rates")
            txt(p, 18, y0, "Обновлено " + (datetime.fromtimestamp(st).strftime("%H:%M") if st else "из кэша"), 11, muted(), w=w - 30)
            for i, c in enumerate(self.codes()):
                v = r.get(c) if r else None
                txt(p, 18, y0 + 24 + i * 20, f"1 {c} = {1 / v:.4f} {base}" if v else f"1 {c} = —", 12, muted(), w=w - 30)


class StocksTile(DeskWidget):
    key, size0, size1, interval = "w_stocks", (260, 100), (260, 200), 4000

    def __init__(self, win):
        super().__init__(win)
        self.refresh_layout()

    def refresh_layout(self):
        n = max(1, min(3, len([s for s in self.cfg["stocks_list"].split(",") if s.strip()])))
        self.size0, self.size1 = (260, 50 + n * 26), (260, 50 + n * 26 + 8 + n * 20)
        self.setFixedSize(*(self.size1 if self.expanded else self.size0))
        self.win.finance.refresh()

    def zones(self):
        return [QRectF(0, 0, self.width(), self.height())]

    def on_click(self, pt):
        self.set_expanded(not self.expanded)

    def body(self, p, w, h):
        txt(p, 18, 10, "Акции", 13, muted(), True, w=w - 60)
        rows = self.win.finance.stocks or []
        for i, s in enumerate(rows[:3]):
            y = 38 + i * 26
            txt(p, 18, y, s["sym"], 15, bold=True, w=70)
            if s.get("price") is None:
                txt(p, 90, y, "—", 16, muted(), w=w - 110, align=AL.AlignRight)
                continue
            ch = (s["price"] - s["prev"]) / s["prev"] * 100 if s.get("prev") else 0
            txt(p, 80, y, f"{s['price']:.2f}", 15, w=80, align=AL.AlignRight)
            txt(p, 164, y, f"{ch:+.2f}%", 13, QColor("#4caf50") if ch >= 0 else QColor("#ef5350"), True,
                w=w - 180, align=AL.AlignRight)
            if self.expanded:
                txt(p, 18, 38 + len(rows[:3]) * 26 + 8 + i * 20, f"{s['sym']}: день {s.get('lo') or 0:.2f} – {s.get('hi') or 0:.2f}, "
                    f"вчера {s.get('prev') or 0:.2f} {s.get('cur', '')}", 11, muted(), w=w - 30)
        if not rows:
            txt(p, 18, 38, "загрузка…", 13, muted())


# ======================= системный монитор =======================
class SysMonWidget(DeskWidget):
    key, size0, interval = "w_sys", (270, 158), 2000

    def __init__(self, win):
        super().__init__(win)
        from sysinfo import SysSampler
        self.d = {}
        self.sampler = SysSampler()
        self.sampler.data.connect(self._data)
        self.sampler.start()

    def _data(self, d):
        self.d = d
        self.update()

    def dispose(self):
        super().dispose()
        self.sampler.running = False
        self.sampler.wait(3000)

    def body(self, p, w, h):
        d = self.d
        rows = (("CPU", d.get("cpu"), d.get("cpu_t")), ("RAM", d.get("ram"), None),
                ("GPU", d.get("gpu"), d.get("gpu_t")), ("VRAM", d.get("vram"), None))
        for i, (name, v, t) in enumerate(rows):
            y = 12 + i * 34
            txt(p, 18, y, name, 13, muted(), True, w=50)
            bar(p, 70, y + 8, w - 190, 8, (v or 0) / 100, heat((v or 0) / 100))
            txt(p, w - 112, y, f"{v:.0f}%" if v is not None else "н/д", 13, bold=True, w=44, align=AL.AlignRight)
            txt(p, w - 64, y, f"{t:.0f}°C" if t is not None else "—", 12, muted(), w=48, align=AL.AlignRight)


# ======================= сеть =======================
class NetWidget(DeskWidget):
    key, size0, interval = "w_net", (270, 138), 1000

    def __init__(self, win):
        super().__init__(win)
        self.prev, self.down, self.up = None, deque([0.0] * 60, maxlen=60), deque([0.0] * 60, maxlen=60)

    def tick(self):
        try:
            import psutil
            c, now = psutil.net_io_counters(), time.time()
            if self.prev:
                dt = max(now - self.prev[0], .1)
                self.down.append((c.bytes_recv - self.prev[1].bytes_recv) / dt)
                self.up.append((c.bytes_sent - self.prev[1].bytes_sent) / dt)
            self.prev = (now, c)
        except Exception:
            pass

    def body(self, p, w, h):
        acc = QColor(PAL["accent"])
        txt(p, 16, 8, f"↓ {fmt_speed(self.down[-1])}", 15, acc, True, w=130)
        txt(p, 138, 8, f"↑ {fmt_speed(self.up[-1])}", 15, w=120)
        top = max(max(self.down), max(self.up), 20480.0)
        for series, col, wd in ((self.down, acc, 2.2), (self.up, muted(), 1.6)):
            path = QPainterPath()
            for i, v in enumerate(series):
                x, y = 16 + i * (w - 32) / 59, h - 18 - (h - 62) * v / top
                path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(col, wd, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)
        txt(p, 16, h - 18, "последние 60 сек", 10, muted(), w=140)


# ======================= учёт времени =======================
class TimeWidget(DeskWidget):
    key, size0, size1, interval = "w_time", (270, 170), (270, 300), 5000

    def __init__(self, win):
        super().__init__(win)
        self.data = ({}, [])
        self.tick()

    def tick(self):
        if self.cfg["track_time"]:
            self.data = self.win.activity.today()

    def zones(self):
        return [QRectF(0, 0, self.width(), self.height())]

    def on_click(self, pt):
        self.set_expanded(not self.expanded)

    def body(self, p, w, h):
        txt(p, 18, 10, "Сегодня за компьютером", 13, muted(), True, w=w - 50)
        if not self.cfg["track_time"]:
            txt(p, 18, 44, "Учёт времени выключен.", 13, w=w - 30)
            txt(p, 18, 66, "Включите в Настройки → Система.", 12, muted(), w=w - 30)
            return
        tot, top = self.data
        mx = max(list(tot.values()) + [1])
        for i, c in enumerate(("work", "game", "web", "music", "other")):
            y = 36 + i * 25
            v = tot.get(c, 0)
            txt(p, 18, y, CATS[c], 12, muted(), w=70)
            bar(p, 92, y + 7, 90, 7, v / mx, QColor(PAL["accent"]))
            txt(p, 188, y, fmt_long(v) if v else "—", 12, bold=True, w=70, align=AL.AlignRight)
        if self.expanded:
            txt(p, 18, 170, "Чаще всего", 12, muted(), True, w=w - 30)
            for i, (app, cat, s) in enumerate(top[:5]):
                txt(p, 18, 194 + i * 20, app.replace(".exe", ""), 12, w=140)
                txt(p, 160, 194 + i * 20, fmt_long(s), 12, muted(), w=92, align=AL.AlignRight)


# ======================= менеджер =======================
KINDS = {"w_clock": ClockWidget, "w_weather": WeatherTile, "w_rates": RatesTile, "w_stocks": StocksTile,
         "w_sys": SysMonWidget, "w_net": NetWidget, "w_time": TimeWidget}


class WidgetManager(QObject):
    def __init__(self, win):
        super().__init__()
        self.win, self.cfg, self.w = win, win.cfg, {}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)

    def apply(self):
        """Создаёт/убирает виджеты по настройкам, ставит режим перемещения."""
        for key, cls in KINDS.items():
            if self.cfg[key] and key not in self.w:
                w = cls(self.win)
                self.w[key] = w
                self.place(w, key)
                w.show()
            elif not self.cfg[key] and key in self.w:
                w = self.w.pop(key)
                self.save_one(w)
                w.dispose()
                w.close()
                w.deleteLater()
        for w in self.w.values():
            w.edit = self.cfg["w_edit"]
            w.refresh_layout()
            w.update()
        if self.w:
            self.timer.start(60)
        else:
            self.timer.stop()

    def place(self, w, key):
        if restore_geom(w, self.cfg, "w:" + key, size=False):
            return
        a = QGuiApplication.primaryScreen().availableGeometry()
        y = a.top() + 24 + sum(o.height() + 14 for o in self.w.values() if o is not w)
        w.move(a.right() - w.width() - 24, min(y, a.bottom() - w.height() - 10))

    def save_one(self, w):
        if self.cfg["remember_geom"]:
            save_geom(w, self.cfg, "w:" + w.key)

    def save_all(self):
        for w in self.w.values():
            self.save_one(w)

    def stopwatch_toggle(self):
        c = self.w.get("w_clock")
        if c:
            c.toggle()

    def poll(self):
        """Click-through везде, кроме интерактивных зон; Ctrl+Alt или режим перемещения — всё кликабельно."""
        cur, free = QCursor.pos(), self.cfg["w_edit"] or ctrl_alt()
        for w in self.w.values():
            if not w.isVisible():
                continue
            inter = free
            if not inter:
                loc = w.mapFromGlobal(cur)
                inter = w.rect().contains(loc) and any(z.contains(QPointF(loc)) for z in w.zones())
            if (not inter) != w._ct:
                w._ct = not inter
                set_click_through(w, not inter)
            if inter and w.rect().contains(w.mapFromGlobal(cur)):
                w.setCursor(Qt.CursorShape.SizeAllCursor if free else Qt.CursorShape.PointingHandCursor)

    def shutdown(self):
        self.save_all()
        for w in self.w.values():
            w.dispose()
