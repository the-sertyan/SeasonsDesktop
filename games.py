"""Игры: загрузка библиотеки Steam, обложки, отслеживание запущенной игры."""
import os, sys, time, urllib.request
from datetime import date
from PySide6.QtCore import Qt, QObject, QThread, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
import steam
from core import APP

CDN = "https://cdn.cloudflare.steamstatic.com/steam/apps/{}/{}"


def cache_dir():
    d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP, "covers")
    os.makedirs(d, exist_ok=True)
    return d


def fetch_cover(sp, aid):
    """Обложка из кэша Steam или из CDN (с сохранением в свой кэш)."""
    p = steam.local_cover(sp, aid) if sp else ""
    if p:
        img = QImage(p)
        if not img.isNull():
            return img
    mine = os.path.join(cache_dir(), f"{aid}.jpg")
    if not os.path.isfile(mine):
        for name in ("library_600x900.jpg", "header.jpg"):
            try:
                req = urllib.request.Request(CDN.format(aid, name), headers={"User-Agent": "SeasonsDesktop"})
                with urllib.request.urlopen(req, timeout=6) as r:
                    data = r.read()
                with open(mine, "wb") as f:
                    f.write(data)
                break
            except Exception:
                continue
    img = QImage(mine) if os.path.isfile(mine) else QImage()
    return img if not img.isNull() else None


class GamesLoader(QThread):
    done, cover = Signal(object), Signal(str, object)

    def __init__(self, sp):
        super().__init__()
        self.sp = sp

    def run(self):
        games = steam.installed_games(self.sp)
        self.done.emit(games)
        for g in sorted(games, key=lambda g: -g["last"])[:90]:
            img = fetch_cover(self.sp, g["appid"])
            if img is not None:
                if img.width() > 400:
                    img = img.scaledToWidth(400, Qt.TransformationMode.SmoothTransformation)
                self.cover.emit(g["appid"], img)


class GameLib(QObject):
    loaded, ready = Signal(), Signal(str)

    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.games, self.names, self.pm, self.steam, self.th = cfg, [], {}, {}, "", None

    def load(self):
        self.steam = steam.steam_path()
        self.th = GamesLoader(self.steam)
        self.th.done.connect(self._done)
        self.th.cover.connect(self._cover)
        self.th.start()

    def _done(self, games):
        self.games = games
        self.names = {g["appid"]: g["name"] for g in games}
        self.loaded.emit()

    def _cover(self, aid, img):
        self.pm[aid] = QPixmap.fromImage(img)
        self.ready.emit(aid)

    def shutdown(self):
        if self.th and self.th.isRunning():
            self.th.wait(2000)


def running_exes():
    """Имена запущенных процессов (быстро, через ToolHelp32)."""
    if sys.platform != "win32":
        return set()
    try:
        import ctypes
        from ctypes import wintypes

        class PE(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                        ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]
        k = ctypes.windll.kernel32
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PE)]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        snap = k.CreateToolhelp32Snapshot(2, 0)
        pe, out = PE(), set()
        pe.dwSize = ctypes.sizeof(PE)
        ok = k.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            out.add(pe.szExeFile.lower())
            ok = k.Process32NextW(snap, ctypes.byref(pe))
        k.CloseHandle(snap)
        return out
    except Exception:
        return set()


class GameWatcher(QObject):
    """Следит за запуском игр (Steam + свои .exe), считает время сессий."""
    started, ended, reminder = Signal(str), Signal(str, int), Signal(str, int)

    def __init__(self, cfg, lib):
        super().__init__()
        self.cfg, self.lib = cfg, lib
        self.name, self.t0, self.rem, self.appid = None, 0.0, 0, ""
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(3000)

    def elapsed(self):
        return int(time.time() - self.t0) if self.name else 0

    def poll(self):
        name, a = None, steam.running_appid()
        if a:
            name = self.lib.names.get(str(a)) or f"Steam #{a}"
        elif self.cfg["games"]:
            exes = running_exes()
            for g in self.cfg["games"]:
                if os.path.basename(g["exe"]).lower() in exes:
                    name = g["name"]
                    break
        now = time.time()
        if name and name != self.name:
            if self.name:
                self._end(now)
            self.name, self.t0, self.rem, self.appid = name, now, 0, (str(a) if a else "")
            self.started.emit(name)
        elif not name and self.name:
            self._end(now)
        elif name and self.cfg["break_min"]:
            n = int((now - self.t0) // 60) // self.cfg["break_min"]
            if n > self.rem:
                self.rem = n
                self.reminder.emit(name, int((now - self.t0) // 60))

    def _end(self, now):
        sec, name = int(now - self.t0), self.name
        self.name = None
        if sec >= 5:
            gs, gd, day = self.cfg["game_stats"], self.cfg["game_day"], date.today().isoformat()
            gs[name] = gs.get(name, 0) + sec
            gd[day] = gd.get(day, 0) + sec
            for k in sorted(gd)[:-30]:
                del gd[k]
            self.cfg.save()
        self.ended.emit(name, sec)
