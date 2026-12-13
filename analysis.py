"""Фоновый анализ треков: громкость (для выравнивания) и «энергичность» (для режимов «Моей волны»).
Читается кусок до 45 секунд из середины трека. Результат кешируется в SQLite."""
import math, os, threading, time
from collections import deque
from PySide6.QtCore import QThread, Signal, QObject


def analyze_file(path):
    """→ (rms_db, energy 0..1) или None, если формат не читается (m4a/aac и т.п.)."""
    import numpy as np
    import soundfile as sf
    with sf.SoundFile(path) as f:
        n, sr = f.frames, f.samplerate
        if n < sr * 3:
            return None
        f.seek(int(n * 0.3) if n > sr * 60 else 0)
        x = f.read(min(sr * 45, n - f.tell()), dtype="float32", always_2d=True).mean(axis=1)
    if len(x) < sr:
        return None
    rms = float(np.sqrt(np.mean(x * x)) + 1e-9)
    rms_db = 20 * math.log10(rms)
    seg = x[: len(x) // 8192 * 8192].reshape(-1, 8192)[::4]
    if len(seg) == 0:
        return rms_db, 0.5
    mag = np.abs(np.fft.rfft(seg * np.hanning(8192), axis=1)).mean(axis=0)
    freqs = np.fft.rfftfreq(8192, 1 / sr)
    cent = float((freqs * mag).sum() / (mag.sum() + 1e-9))
    loud = min(1.0, max(0.0, (rms_db + 32) / 20))
    bright = min(1.0, max(0.0, (cent - 500) / 3500))
    return rms_db, 0.65 * loud + 0.35 * bright


class Worker(QThread):
    done = Signal(str, float, object)

    def __init__(self):
        super().__init__()
        self.urgent, self.bg, self.lock, self.known, self.stop = deque(), deque(), threading.Lock(), {}, False

    def push(self, paths, urgent):
        with self.lock:
            (self.urgent if urgent else self.bg).extend(paths)

    def run(self):
        self.setPriority(QThread.Priority.LowestPriority)
        while not self.stop:
            with self.lock:
                path, urgent = (self.urgent.popleft(), True) if self.urgent else \
                               ((self.bg.popleft(), False) if self.bg else (None, False))
            if path is None:
                time.sleep(0.4)
                continue
            try:
                mt = os.path.getmtime(path)
            except OSError:
                continue
            if self.known.get(path) == mt:
                continue
            try:
                res = analyze_file(path)
            except Exception:
                res = None
            self.known[path] = mt
            self.done.emit(path, mt, res)
            if not urgent:
                time.sleep(0.05)


class Analyzer(QObject):
    done = Signal(str)

    def __init__(self, db):
        super().__init__()
        self.db, self.feat = db, {}
        self.w = Worker()
        for path, mt, rms, en in db.an_all():
            self.feat[path] = (rms, en)
            self.w.known[path] = mt
        self.w.done.connect(self._got)
        self.w.start()

    def _got(self, path, mt, res):
        rms, en = res if res else (None, None)
        self.feat[path] = (rms, en)
        self.db.an_put(path, mt, rms, en)
        self.done.emit(path)

    def request(self, paths, urgent=False):
        self.w.push(list(paths), urgent)

    def stop(self):
        self.w.stop = True
        self.w.wait(2000)
