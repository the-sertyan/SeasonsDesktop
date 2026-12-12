"""Аудиоплеер: плейлист, теги, обложки, избранное, статистика, таймер сна."""
import os, random, time, zlib
from datetime import date
from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Signal, Qt, QRectF, QVariantAnimation
from PySide6.QtGui import (QImage, QPixmap, QPainter, QPainterPath, QColor, QLinearGradient,
                           QFont, QBrush)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QMediaDevices
from tags import read_tags, folder_cover

EXT = (".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".wma", ".opus")
PLAYING = QMediaPlayer.PlaybackState.PlayingState


def rounded(pm, size, radius):
    """Квадратная миниатюра со скруглением (HiDPI x2)."""
    px = size * 2
    out = QPixmap(px, px)
    out.setDevicePixelRatio(2)
    out.fill(Qt.GlobalColor.transparent)
    s = pm.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                  Qt.TransformationMode.SmoothTransformation)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(QRectF(0, 0, size, size), s,
                 QRectF((s.width() - px) / 2, (s.height() - px) / 2, px, px))
    p.end()
    return out


def avg_color(img):
    c = img.scaled(1, 1, Qt.AspectRatioMode.IgnoreAspectRatio,
                   Qt.TransformationMode.SmoothTransformation).pixelColor(0, 0)
    return QColor.fromHsl(max(c.hslHue(), 0), min(int(c.hslSaturation() * .9), 210), 95)


class Scanner(QThread):
    got = Signal(int, int, object)

    def __init__(self, paths, gen, start=0):
        super().__init__()
        self.paths, self.gen, self.stop, self.start0 = paths, gen, False, start

    def run(self):
        seen = set()
        for i, path in enumerate(self.paths):
            if self.stop:
                return
            d = read_tags(path)
            data = d.pop("img") or folder_cover(path)
            d["key"], d["img"] = 0, None
            if data:
                key = zlib.crc32(data)
                d["key"] = key
                if key not in seen:
                    seen.add(key)
                    img = QImage.fromData(data)
                    if img.isNull():
                        d["key"] = 0
                    else:
                        if max(img.width(), img.height()) > 360:
                            img = img.scaled(360, 360, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation)
                        d["img"] = img
            self.got.emit(self.gen, self.start0 + i, d)


class Player(QObject):
    loaded, changed, scanned = Signal(), Signal(), Signal()
    meta, favs, tick, modes = Signal(int), Signal(), Signal(), Signal()
    queue_changed, volume_changed = Signal(), Signal(int)

    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.tracks, self.order = cfg, [], []
        self.i, self.fail, self.gen, self.scan = -1, 0, 0, None
        self.covers, self._pm, self._tint, self._thumbs, self._ph = {}, {}, {}, {}, {}
        self.fade, self.sleep_at, self._n, self.duck = None, 0.0, 0, 1.0
        self.queue, self.index, self.extra, self.lib_count = [], {}, [], 0
        self.view, self.shuf, self.sp, self.anchor, self.source = [], [], -1, -1, None
        self.wave, self._heard, self._auto = None, 0, False
        cfg["favs"] = [os.path.normpath(x) for x in cfg["favs"]]
        cfg["last_track"] = os.path.normpath(cfg["last_track"]) if cfg["last_track"] else ""
        self.out = QAudioOutput()
        self.mp = QMediaPlayer()
        self.mp.setAudioOutput(self.out)
        self.apply_volume()
        self.set_device(cfg["audio_device"])
        self.mp.mediaStatusChanged.connect(self._status)
        self.mp.errorOccurred.connect(self._error)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self._tick)
        self.clock.start(1000)

    @property
    def cur(self):
        return self.tracks[self.i] if 0 <= self.i < len(self.tracks) else None

    # ---------- звук ----------
    def apply_volume(self):
        self.out.setVolume((self.cfg["volume"] / 100) ** 2 * self.duck)

    def set_duck(self, f):
        self.duck = f
        self.apply_volume()

    def set_device(self, desc):
        if not desc:
            self.out.setDevice(QMediaDevices.defaultAudioOutput())
            return
        for d in QMediaDevices.audioOutputs():
            if d.description() == desc:
                self.out.setDevice(d)
                return

    def _fade_in(self):
        if self.fade:
            self.fade.stop()
        if not self.cfg["fade"]:
            self.apply_volume()
            return
        a = QVariantAnimation(self)
        a.setDuration(1200)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.valueChanged.connect(
            lambda v: self.out.setVolume((self.cfg["volume"] / 100) ** 2 * self.duck * float(v)))
        a.start()
        self.fade = a

    # ---------- библиотека ----------
    def load(self, folder):
        if self.scan:
            self.scan.stop = True
            self.scan.wait(3000)
        self.gen += 1
        for sc in self.extra:
            sc.stop = True
        self.extra.clear()
        paths = sorted(os.path.normpath(os.path.join(r, f)) for r, _, fs in os.walk(folder)
                       for f in fs if f.lower().endswith(EXT))
        self.tracks = [{"path": p, "title": os.path.splitext(os.path.basename(p))[0],
                        "artist": "", "album": "", "dur": 0} for p in paths]
        for d in (self.covers, self._pm, self._tint, self._thumbs, self._ph):
            d.clear()
        self.order = list(range(len(paths)))
        self.index = {os.path.normcase(t["path"]): i for i, t in enumerate(self.tracks)}
        self.lib_count, self.queue, self.i = len(paths), [], -1
        self.mp.stop()
        self.view, self.source, self.wave = list(self.order), None, None
        self.shuf, self.sp, self.anchor = [], -1, -1
        if self.cfg["shuffle"]:
            self._reshuffle()
        self.loaded.emit()
        self.changed.emit()          # иначе внизу остаётся название трека из старой папки
        if paths:
            self.scan = Scanner(paths, self.gen)
            self.scan.got.connect(self._got)
            self.scan.finished.connect(self.scanned.emit)
            self.scan.start()

    def _got(self, gen, i, d):
        if gen != self.gen or i >= len(self.tracks):
            return
        t = self.tracks[i]
        if d["title"]:
            t["title"] = d["title"]
        t["artist"], t["album"], t["dur"] = d["artist"], d["album"], d["dur"]
        key = d["key"]
        if key:
            if key not in self._pm and d["img"] is not None:
                self._pm[key] = QPixmap.fromImage(d["img"])
                self._tint[key] = avg_color(d["img"])
            if key in self._pm:
                self.covers[i] = key
        for k in [k for k in self._thumbs if k[0] == i]:
            del self._thumbs[k]
        self.meta.emit(i)

    def shutdown(self):
        for sc in [self.scan] + self.extra:
            if sc:
                sc.stop = True
                sc.wait(3000)

    # ---------- обложки ----------
    def base_cover(self, i):
        key = self.covers.get(i)
        if key:
            return self._pm[key]
        k = i if 0 <= i < len(self.tracks) else -1
        if k not in self._ph:
            h = zlib.crc32(self.tracks[k]["path"].encode()) % 360 if k >= 0 else 235
            pm = QPixmap(320, 320)
            g = QLinearGradient(0, 0, 320, 320)
            g.setColorAt(0, QColor.fromHsl(h, 150, 110))
            g.setColorAt(1, QColor.fromHsl((h + 40) % 360, 160, 60))
            p = QPainter(pm)
            p.fillRect(0, 0, 320, 320, QBrush(g))
            p.setPen(QColor(255, 255, 255, 210))
            p.setFont(QFont("Segoe UI Symbol", 110))
            p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "♪")
            p.end()
            self._ph[k] = pm
        return self._ph[k]

    def thumb(self, i, size, radius):
        key = (i, size, radius)
        pm = self._thumbs.get(key)
        if pm is None:
            pm = self._thumbs[key] = rounded(self.base_cover(i), size, radius)
        return pm

    def tint(self, i):
        return self._tint.get(self.covers.get(i))

    # ---------- управление ----------
    def play_index(self, i, from_queue=False):
        """Играть трек, сохраняя очередь: выбранный вручную встаёт сразу после текущего."""
        if not 0 <= i < len(self.tracks):
            return
        self._mark(i, from_queue)
        self._load(i, True)

    def _account(self, new):
        """Считаем прослушивание/пропуск ушедшего трека — на этом учится «Моя волна»."""
        if not 0 <= self.i < len(self.tracks) or new == self.i:
            return
        t, heard = self.tracks[self.i], self._heard
        c = self.cfg
        if heard >= min(30, (t["dur"] or 60000) / 2000):
            c["plays"][t["path"]] = c["plays"].get(t["path"], 0) + 1
            if self.wave:
                self.wave.feedback(self.i, False)
        elif heard < 15 and not self._auto:
            c["skips"][t["path"]] = c["skips"].get(t["path"], 0) + 1
            if self.wave:
                self.wave.feedback(self.i, True)

    def _load(self, i, play):
        self._account(i)
        self._heard, self._auto = 0, False
        self.i = i
        self.cfg["last_track"] = self.tracks[i]["path"]
        self.mp.setSource(QUrl.fromLocalFile(self.tracks[i]["path"]))
        if play:
            self.mp.play()
            self._fade_in()
        self.changed.emit()

    def _mark(self, i, from_queue=False):
        if self.cfg["shuffle"]:
            if 0 <= self.sp < len(self.shuf) and self.shuf[self.sp] == i:
                return
            if i in self.shuf:
                ahead = [j for j in range(self.sp + 1, len(self.shuf)) if self.shuf[j] == i]
                k = ahead[0] if ahead else max(j for j, x in enumerate(self.shuf) if x == i)
                del self.shuf[k]
                if k <= self.sp:
                    self.sp -= 1
            self.sp += 1
            self.shuf.insert(self.sp, i)
        elif not from_queue:
            self.anchor = i

    def _reshuffle(self, first=-1):
        """Новый круг перемешивания: каждый трек ровно один раз."""
        rest = [x for x in dict.fromkeys(self.order) if x != first]
        random.shuffle(rest)
        self.shuf = ([first] if first >= 0 else []) + rest
        self.sp = 0 if first >= 0 else -1

    def set_context(self, items, source=None):
        """Список, по которому идёт воспроизведение (библиотека, плейлист, результат поиска)."""
        items = list(items)
        same = source == self.source
        old, self.order, self.source = set(self.order), items, source
        if self.cfg["shuffle"]:
            if not same:
                self._reshuffle(self.i)
            else:   # тот же список изменился: уже сыгранное не трогаем
                keep = set(items)
                played = self.shuf[:self.sp + 1]
                later = [x for x in self.shuf[self.sp + 1:] if x in keep]
                for x in items:
                    if x not in old and x not in played:
                        later.insert(random.randint(0, len(later)), x)
                self.shuf = played + later
        if self.i >= 0:
            self.anchor = self.i
        self.queue_changed.emit()

    def start(self, i=None):
        """Запуск из списка на экране: он становится очередью."""
        if not self.view:
            return
        # клик по треку в том же списке не перемешивает заново — иначе будут повторы
        self.wave = None
        fresh = i is None or set(self.view) != set(self.order)
        self.order, self.source = list(self.view), None if len(self.view) == self.lib_count else "view"
        if i is None:
            i = random.choice(self.order) if self.cfg["shuffle"] else self.order[0]
        if self.cfg["shuffle"] and fresh:
            self._reshuffle(i)
        self.play_index(i)
        self.queue_changed.emit()

    def _wave_fill(self, need=12):
        have = len(self.shuf) - self.sp - 1
        if self.wave and have < need:
            self.shuf += self.wave.pick(need - have)

    def start_wave(self, mode="mix"):
        from my_wave import Wave
        if not self.tracks:
            return
        self.wave = Wave(self, mode)
        self.cfg["shuffle"] = True
        self.cfg.save()
        self.order, self.source = list(range(self.lib_count)), "wave"
        self.shuf, self.sp = ([self.i], 0) if self.i >= 0 else ([], -1)
        self._wave_fill(min(12, max(2, self.lib_count // 2)))
        self.modes.emit()
        self.queue_changed.emit()
        self.next()

    def upcoming(self, n=30):
        if self.wave:
            self._wave_fill(min(max(12, n), max(2, self.lib_count // 2)))
        if self.cfg["shuffle"]:
            skip = set(self.queue)
            return [x for x in self.shuf[self.sp + 1:] if x not in skip][:n]
        order = self.order or list(range(len(self.tracks)))
        pos = order.index(self.anchor) if self.anchor in order else -1
        return order[pos + 1: pos + 1 + n]

    def prepare(self, i):
        """Выбрать трек без воспроизведения (возобновление после запуска)."""
        if 0 <= i < len(self.tracks):
            self._mark(i)
            self._load(i, False)

    def toggle(self):
        if self.mp.playbackState() == PLAYING:
            self.mp.pause()
        elif self.i < 0:
            self.next()
        else:
            self.mp.play()

    def next(self, auto=False):
        if not self.tracks:
            return
        self._auto = auto
        if auto and self.cfg["repeat"] == 2:
            return self.play_index(self.i, self.i != self.anchor)
        while self.queue:
            i = self.queue.pop(0)
            if 0 <= i < len(self.tracks):
                self.play_index(i, True)
                self.queue_changed.emit()
                return
        up = self.upcoming(1)
        if up:
            return self.play_index(up[0])
        if auto and self.cfg["repeat"] == 0:
            self.mp.stop()
            return
        if self.cfg["shuffle"]:
            self._reshuffle()
            if len(self.shuf) > 1 and self.shuf[0] == self.i:
                self.shuf.append(self.shuf.pop(0))
            if self.shuf:
                self.play_index(self.shuf[0])
        elif self.order:
            self.play_index(self.order[0])

    def prev(self):
        if not self.tracks:
            return
        if self.mp.position() > 3000:
            self.mp.setPosition(0)
            return
        if self.cfg["shuffle"]:
            if self.sp > 0:
                self.sp -= 1
                self._load(self.shuf[self.sp], True)
            else:
                self.mp.setPosition(0)
            return
        order = self.order or list(range(len(self.tracks)))
        if self.i != self.anchor and self.anchor >= 0:   # играл трек из ручной очереди
            return self.play_index(self.anchor)
        pos = order.index(self.i) if self.i in order else 0
        self.play_index(order[pos - 1])

    def set_shuffle(self, on):
        on = bool(on)
        self.wave = None
        if on != bool(self.cfg["shuffle"]):
            self.cfg["shuffle"] = on
            if on:
                self._reshuffle(self.i)
            else:
                self.anchor = self.i
        self.cfg.save()
        self.modes.emit()

    def cycle_repeat(self):
        self.cfg["repeat"] = (self.cfg["repeat"] + 1) % 3
        self.cfg.save()
        self.modes.emit()

    def _status(self, s):
        M = QMediaPlayer.MediaStatus
        if s in (M.LoadedMedia, M.BufferedMedia):
            self.fail = 0
        elif s == M.EndOfMedia:
            self.next(True)

    def _error(self, *_):
        self.fail += 1
        if self.fail < len(self.tracks):        # битый файл — пропускаем
            self.next()

    # ---------- внешние треки и пользовательская очередь ----------
    def ensure(self, path):
        """Индекс трека; файлы вне папки библиотеки добавляются «на лету» (для плейлистов)."""
        path = os.path.normpath(path)
        i = self.index.get(os.path.normcase(path))
        if i is not None:
            return i
        if not os.path.isfile(path):
            return -1
        i = len(self.tracks)
        self.tracks.append({"path": path, "title": os.path.splitext(os.path.basename(path))[0],
                            "artist": "", "album": "", "dur": 0})
        self.index[os.path.normcase(path)] = i
        sc = Scanner([path], self.gen, i)
        sc.got.connect(self._got)
        sc.finished.connect(lambda sc=sc: self.extra.remove(sc) if sc in self.extra else None)
        self.extra.append(sc)
        sc.start()
        return i

    def play_next(self, i):
        """«Играть следующим»: вставляет сразу после текущего."""
        if 0 <= i < len(self.tracks):
            self.queue.insert(0, i)
            self.queue_changed.emit()

    def add_queue(self, i):
        if 0 <= i < len(self.tracks):
            self.queue.append(i)
            self.queue_changed.emit()

    def set_queue(self, items):
        self.queue = [i for i in items if 0 <= i < len(self.tracks)]
        self.queue_changed.emit()

    def play_queue_pos(self, pos):
        if 0 <= pos < len(self.queue):
            i = self.queue.pop(pos)
            self.play_index(i, True)
            self.queue_changed.emit()

    def queue_paths(self):
        return [self.tracks[i]["path"] for i in self.queue if 0 <= i < len(self.tracks)]

    def restore_queue(self, paths):
        self.queue = [i for i in (self.ensure(p) for p in paths) if i >= 0]
        self.queue_changed.emit()

    # ---------- избранное, статистика, сон ----------
    def is_fav(self, i):
        return 0 <= i < len(self.tracks) and self.tracks[i]["path"] in self.cfg["favs"]

    def toggle_fav(self, i):
        if not 0 <= i < len(self.tracks):
            return
        p, f = self.tracks[i]["path"], self.cfg["favs"]
        if p in f:
            f.remove(p)
        else:
            f.append(p)
            if self.wave:
                self.wave.feedback(i, False, liked=True)
        self.cfg.save()
        self.favs.emit()

    def today_sec(self):
        return self.cfg["stats"].get(date.today().isoformat(), 0)

    def set_sleep(self, minutes):
        self.sleep_at = time.time() + minutes * 60 if minutes else 0.0

    def sleep_left(self):
        return max(0, int(self.sleep_at - time.time())) if self.sleep_at else 0

    def _tick(self):
        if self.mp.playbackState() == PLAYING:
            self._heard += 1
            st, day = self.cfg["stats"], date.today().isoformat()
            st[day] = st.get(day, 0) + 1
            for k in sorted(st)[:-30]:
                del st[k]
        if self.sleep_at and time.time() >= self.sleep_at:
            self.sleep_at = 0.0
            self.mp.pause()
        self._n += 1
        if self._n % 30 == 0:
            self.cfg.save()
        self.tick.emit()
