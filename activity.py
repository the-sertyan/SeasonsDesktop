"""Учёт времени за ПК: только локально, только имена процессов (заголовки окон не сохраняются)."""
import os, time
from datetime import date
from PySide6.QtCore import QObject, QTimer
from PySide6.QtMultimedia import QMediaPlayer
from winutil import idle_seconds, foreground_process

BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe", "vivaldi.exe"}
CATS = {"work": "Работа", "game": "Игры", "web": "Браузер", "music": "Музыка", "other": "Прочее"}


class ActivityTracker(QObject):
    def __init__(self, win):
        super().__init__()
        self.win, self.cfg, self.db = win, win.cfg, win.db
        self.buf, self.last, self.active_since, self._flush = {}, time.time(), None, time.time()
        self.cont = 0.0                             # непрерывная работа за ПК, сек
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(2000)

    def categorize(self, name, path):
        cfg = self.cfg
        games = {os.path.basename(g["exe"]).lower() for g in cfg["games"]}
        work = {x.strip().lower() for x in cfg["work_apps"].split(",") if x.strip()}
        if name in games or "steamapps" in path.lower().replace("/", "\\"):
            return "game"
        if name in work or (cfg["browser_work"] and name in BROWSERS):
            return "work"
        return "web" if name in BROWSERS else "other"

    def tick(self):
        now = time.time()
        dt, self.last = min(now - self.last, 5.0), now
        cfg = self.cfg
        if not (cfg["track_time"] or cfg["mascot_live"]):
            self.active_since, self.cont = None, 0.0
            return
        day = date.today().isoformat()
        idle = idle_seconds()
        if idle >= cfg["idle_min"] * 60:            # простой не считаем
            self.active_since, self.cont = None, 0.0
        else:
            if idle < 2:
                if self.active_since is None:
                    self.active_since = now
                self.cont = now - self.active_since
            if cfg["track_time"]:
                name, path = foreground_process()
                if name:
                    k = (day, self.categorize(name, path), name)
                    self.buf[k] = self.buf.get(k, 0) + dt
        if cfg["track_time"] and self.win.player.mp.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            k = (day, "music", "Seasons Desktop")
            self.buf[k] = self.buf.get(k, 0) + dt
        if now - self._flush > 30:
            self.flush()

    def flush(self):
        self._flush = time.time()
        if self.buf:
            rows, self.buf = {k: int(v) for k, v in self.buf.items() if int(v) > 0}, {}
            self.db.add_activity(rows)

    def today(self):
        """({категория: сек}, [(app, категория, сек)]) за сегодня, включая несохранённый буфер."""
        day, tot, apps = date.today().isoformat(), {}, {}
        for c, a, s in self.db.activity_day(day):
            tot[c] = tot.get(c, 0) + s
            apps[(a, c)] = apps.get((a, c), 0) + s
        for (d, c, a), s in self.buf.items():
            if d == day:
                tot[c] = tot.get(c, 0) + int(s)
                apps[(a, c)] = apps.get((a, c), 0) + int(s)
        top = sorted(((a, c, s) for (a, c), s in apps.items() if c != "music"), key=lambda x: -x[2])
        return tot, top
