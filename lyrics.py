"""Тексты песен из LRCLIB (открытый сервис, без ключей): синхронные подсвечиваются по ходу трека."""
import hashlib, json, os, re, threading, urllib.parse, urllib.request
from bisect import bisect_right
from PySide6.QtCore import QObject, Signal, QTimer, Qt, QRectF
from PySide6.QtGui import QPainter, QColor, QFont, QFontMetricsF
from PySide6.QtWidgets import QWidget
from db import db_path

TS = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def parse_lrc(text):
    out = []
    for raw in (text or "").splitlines():
        body = TS.sub("", raw).strip()
        out += [(int((int(m) * 60 + float(s)) * 1000), body) for m, s in TS.findall(raw)]
    return sorted(out)


class LyricsService(QObject):
    ready = Signal(str)                                  # path трека, для которого текст обновился

    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.mem, self.busy = cfg, {}, set()
        self.dir = os.path.join(os.path.dirname(db_path()), "lyrics")

    def _file(self, path):
        return os.path.join(self.dir, hashlib.md5(path.encode("utf-8")).hexdigest() + ".json")

    def get(self, t):
        """dict {state: ok|none|off|offline, synced: [...], plain: str} или None, пока грузится."""
        p = t["path"]
        if p in self.mem:
            return self.mem[p]
        try:
            with open(self._file(p), encoding="utf-8") as f:
                self.mem[p] = json.load(f)
            return self.mem[p]
        except Exception:
            pass
        if not self.cfg["lyrics_online"]:
            return {"state": "off", "synced": [], "plain": ""}
        if p not in self.busy:
            self.busy.add(p)
            threading.Thread(target=self._fetch, args=(t,), daemon=True).start()
        return None

    def _fetch(self, t):
        p, res, keep = t["path"], {"state": "none", "synced": [], "plain": ""}, True
        try:
            q = urllib.parse.urlencode({"track_name": t["title"], "artist_name": t["artist"] or ""})
            req = urllib.request.Request("https://lrclib.net/api/search?" + q, headers={"User-Agent": "SeasonsDesktop"})
            with urllib.request.urlopen(req, timeout=7) as r:
                items = json.load(r)
            dur = (t["dur"] or 0) / 1000
            items = [i for i in items if i.get("syncedLyrics") or i.get("plainLyrics")]
            items.sort(key=lambda i: (not i.get("syncedLyrics"), abs((i.get("duration") or 0) - dur) if dur else 0))
            if items and (not dur or abs((items[0].get("duration") or dur) - dur) < 8):
                it = items[0]
                synced = parse_lrc(it.get("syncedLyrics"))
                res = {"state": "ok", "synced": synced, "plain": it.get("plainLyrics") or ""}
        except Exception:
            res, keep = {"state": "offline", "synced": [], "plain": ""}, False     # не кешируем сбой сети
        self.mem[p] = res
        if keep:
            try:
                os.makedirs(self.dir, exist_ok=True)
                with open(self._file(p), "w", encoding="utf-8") as f:
                    json.dump(res, f, ensure_ascii=False)
            except Exception:
                pass
        self.busy.discard(p)
        try:
            self.ready.emit(p)
        except RuntimeError:                              # приложение уже закрылось
            pass


MSG = {"none": "Текст не найден", "off": "Тексты отключены в настройках", "offline": "Нет соединения с LRCLIB"}


class LyricsView(QWidget):
    """Плавно прокручиваемый текст; текущая строка крупная и яркая, клик по строке — перемотка."""
    seek = Signal(int)

    def __init__(self, pl, svc):
        super().__init__()
        self.pl, self.svc = pl, svc
        self.lines, self.synced, self.cur, self.msg = [], False, -1, ""
        self.scroll = self.target = 0.0
        self.pos, self.hold, self._lay = 0, 0.0, (0, [])
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._step)
        pl.changed.connect(self.load)
        pl.mp.positionChanged.connect(self.on_pos)
        svc.ready.connect(lambda p: self.load() if pl.cur and pl.cur["path"] == p else None)
        self.load()

    def load(self):
        t = self.pl.cur
        d = self.svc.get(t) if t else {"state": "none"}
        self.scroll = self.target = 0.0
        self.cur, self._lay = -1, (0, [])
        if d is None:
            self.lines, self.synced, self.msg = [], False, "Ищем текст…"
        elif d.get("synced"):
            self.lines, self.synced, self.msg = d["synced"], True, ""
        elif d.get("plain"):
            self.lines, self.synced, self.msg = [(0, s) for s in d["plain"].splitlines()], False, ""
        else:
            self.lines, self.synced, self.msg = [], False, MSG.get(d.get("state"), "Текст не найден")
        self.on_pos(self.pl.mp.position())
        self.update()

    def on_pos(self, ms):
        self.pos = ms
        if self.synced:
            c = bisect_right([l[0] for l in self.lines], ms + 150) - 1
            if c != self.cur:
                self.cur = c
                self.update()

    def showEvent(self, e):
        self.timer.start(16)

    def hideEvent(self, e):
        self.timer.stop()

    def _font(self):
        f = QFont(self.font())
        f.setPixelSize(max(18, min(34, self.width() // 17)))
        f.setWeight(QFont.Weight.ExtraBold)
        return f

    def _layout(self):
        w = self.width()
        if self._lay[0] != w or len(self._lay[1]) != len(self.lines):
            fm, y, rows = QFontMetricsF(self._font()), 0.0, []
            for _, s in self.lines:
                h = fm.boundingRect(QRectF(0, 0, w - 40, 5000), int(Qt.TextFlag.TextWordWrap), s or " ").height() + 18
                rows.append((y, h))
                y += h
            self._lay = (w, rows)
        return self._lay[1]

    def _step(self):
        rows = self._layout()
        if self.hold > 0:
            self.hold -= 0.016
        elif rows and self.synced and 0 <= self.cur < len(rows):
            y, h = rows[self.cur]
            self.target = y + h / 2 - self.height() / 2
        d = self.target - self.scroll
        if abs(d) > 0.4:
            self.scroll += d * 0.14
            self.update()

    def wheelEvent(self, e):
        rows = self._layout()
        tot = rows[-1][0] + rows[-1][1] if rows else 0
        self.target = max(-self.height() / 3, min(self.target - e.angleDelta().y() * 0.6, tot - self.height() / 2))
        self.hold = 3.0                                  # пользователь листает — не уводим текст назад

    def mousePressEvent(self, e):
        if not self.synced:
            return
        for k, (y, h) in enumerate(self._layout()):
            if y - self.scroll <= e.position().y() <= y - self.scroll + h:
                self.seek.emit(self.lines[k][0])
                self.hold = 0
                break

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self._font())
        W, H = self.width(), self.height()
        if not self.lines:
            p.setPen(QColor(255, 255, 255, 150))
            p.drawText(QRectF(0, 0, W, H), int(Qt.AlignmentFlag.AlignCenter), self.msg)
            return
        for k, (y, h) in enumerate(self._layout()):
            top = y - self.scroll
            if top > H or top + h < 0:
                continue
            near = 1.0 if (not self.synced or k == self.cur) else max(0.28, 0.6 - abs(k - self.cur) * 0.08)
            p.setPen(QColor(255, 255, 255, int(255 * near)))
            p.drawText(QRectF(20, top, W - 40, h), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap), self.lines[k][1])
