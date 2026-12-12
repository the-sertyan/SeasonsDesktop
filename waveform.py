"""Пики для waveform-прогрессбара: считаются в фоне, кэшируются в SQLite по хэшу файла."""
import hashlib, os
from PySide6.QtCore import QObject, QThread, Signal

N = 800


def file_hash(path):
    """Быстрый хэш: размер + первые и последние 256 КБ."""
    try:
        size = os.path.getsize(path)
        h = hashlib.md5(str(size).encode())
        with open(path, "rb") as f:
            h.update(f.read(262144))
            if size > 524288:
                f.seek(-262144, 2)
                h.update(f.read(262144))
        return h.hexdigest()
    except OSError:
        return ""


class PeakWorker(QThread):
    done = Signal(str, str, object)             # путь, хэш, bytes|None

    def __init__(self, path, h):
        super().__init__()
        self.path, self.h = path, h

    def run(self):
        data = None
        try:
            import numpy as np
            import soundfile as sf
            with sf.SoundFile(self.path) as f:
                hop = max(1, f.frames // N)
                vals = []
                for _ in range(N):
                    blk = f.read(hop, dtype="float32", always_2d=True)
                    if len(blk) == 0:
                        break
                    vals.append(float(np.abs(blk).max()))
            if vals:
                arr = np.array(vals)
                data = (np.clip(arr / max(arr.max(), 1e-6), 0, 1) ** 0.8 * 255).astype("uint8").tobytes()
        except Exception:
            data = None                         # формат не поддержан — будет заглушка
        self.done.emit(self.path, self.h, data)


class PeakService(QObject):
    ready = Signal(str, object)                 # путь, bytes|None

    def __init__(self, db):
        super().__init__()
        self.db, self.worker, self.pending = db, None, None

    def request(self, path):
        h = file_hash(path)
        if not h:
            self.ready.emit(path, None)
            return
        cached = self.db.peaks_get(h)
        if cached is not None:
            self.ready.emit(path, cached or None)
            return
        if self.worker and self.worker.isRunning():
            self.pending = path                 # посчитаем последний запрошенный
            return
        self.worker = PeakWorker(path, h)
        self.worker.done.connect(self._done)
        self.worker.start()

    def _done(self, path, h, data):
        self.db.peaks_put(h, data or b"")
        self.ready.emit(path, data)
        if self.pending:
            p, self.pending = self.pending, None
            self.request(p)

    def shutdown(self):
        if self.worker and self.worker.isRunning():
            self.worker.wait(3000)
