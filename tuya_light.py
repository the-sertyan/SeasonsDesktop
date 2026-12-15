"""Подсветка Tuya / Smart Life (LED-лента по локальной сети): цвет ленты подстраивается под обложку играющего трека.
Работает напрямую по Wi-Fi через tinytuya, без облака. Фоновый поток, связь восстанавливается сама."""
import json, math, queue, threading, time
from PySide6.QtCore import QObject, QTimer, Signal
from core import current_season
from player import PLAYING

# цвета сезонов (оттенок 0–360, насыщенность 0–1000): когда у трека нет обложки
SEASON_COLOR = {"winter": (205, 700), "spring": (130, 800), "summer": (42, 900), "autumn": (24, 950)}
STATUS_TEXT = {"off": "выключено", "nocfg": "не настроено", "nolib": "не установлена библиотека tinytuya",
               "wait": "нет связи с лентой", "ok": "подключено"}


def vivid_color(img):
    """Самый «живой» цвет обложки (оттенок 0–360, насыщенность 0–1000). Серые и тёмные пиксели не учитываются:
    средний цвет обычно получается тусклым, а ленте нужен яркий."""
    from PySide6.QtCore import Qt
    small = img.scaled(48, 48, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    bins = [[0.0, 0.0, 0.0, 0.0] for _ in range(24)]        # вес, sin, cos, сумма насыщенности*вес
    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixelColor(x, y)
            h, s, v = c.hueF(), c.saturationF(), c.valueF()
            if h < 0 or s < 0.25 or v < 0.25:
                continue
            w = s * s * v
            b = bins[int(h * 24) % 24]
            a = h * 2 * math.pi
            b[0] += w
            b[1] += math.sin(a) * w
            b[2] += math.cos(a) * w
            b[3] += s * w
    top = max(bins, key=lambda b: b[0])
    if top[0] <= 0:
        return 0, 0                                         # серая обложка → тёплый белый
    hue = (math.degrees(math.atan2(top[1], top[2])) + 360) % 360
    sat = min(1.0, max(0.65, top[3] / top[0] * 1.15))
    return int(hue), int(sat * 1000)


def parse_devices(path):
    """devices.json из мастера tinytuya → список лент {name, id, ip, key, ver}."""
    data = json.load(open(path, encoding="utf-8"))
    out = []
    for d in data:
        codes = {str(m.get("code")) for m in (d.get("mapping") or {}).values()}
        if d.get("id") and d.get("key") and ("colour_data" in codes or "colour" in "".join(codes)):
            out.append({"name": d.get("name") or d["id"], "id": d["id"], "ip": d.get("ip", ""), "key": d["key"],
                        "ver": float(d.get("version") or 0)})
    return out


def hexcol(h, s, v):
    return f"{int(h) % 360:04x}{int(max(0, min(1000, s))):04x}{int(max(10, min(1000, v))):04x}"


class LightSync(QObject):
    status = Signal(str)

    def __init__(self, win):
        super().__init__(win)
        self.win, self.cfg, self.pl = win, win.cfg, win.player
        self.q, self.thread, self.state = queue.Queue(), None, "off"
        self.cc, self.off_sent = {}, False
        self.dbt = QTimer(self)
        self.dbt.setSingleShot(True)
        self.dbt.timeout.connect(self.apply)
        self.offt = QTimer(self)
        self.offt.setSingleShot(True)
        self.offt.timeout.connect(self._turn_off)
        self.pl.changed.connect(self.refresh)
        self.pl.mp.playbackStateChanged.connect(self.refresh)

    # ---------- состояние → команды ----------
    def refresh(self, *_):
        self.dbt.start(250)                                  # быстрая смена треков не дёргает ленту

    def configured(self):
        return all(self.cfg[k] for k in ("light_id", "light_ip", "light_key"))

    def color_for(self, i):
        key = self.pl.covers.get(i)
        pm = self.pl._pm.get(key) if key is not None else None
        if pm is None:
            return SEASON_COLOR[current_season(self.cfg)]
        if key not in self.cc:
            self.cc[key] = vivid_color(pm.toImage())
        return self.cc[key]

    def brightness(self):
        v = self.cfg["light_bright"] * 10
        if self.cfg["light_mode"] == "time":
            h = time.localtime().tm_hour
            v *= 1.0 if 6 <= h < 18 else 0.6 if 18 <= h < 23 else 0.25
        return v

    def apply(self):
        if not self.cfg["light_on"]:
            self._st("off")
            return
        if not self.configured():
            self._st("nocfg")
            return
        self.start()
        if self.pl.i < 0:
            return                                           # ничего ещё не играло: ленту не трогаем
        playing = self.pl.mp.playbackState() == PLAYING
        h, s = self.color_for(self.pl.i)
        v = self.brightness()
        if playing:
            self.offt.stop()
            self.off_sent = False
        else:
            if self.off_sent:
                return                                       # уже выключили по таймеру — не включаем заново
            if self.cfg["light_pause_dim"]:
                v *= 0.3
            mins = self.cfg["light_off_min"]
            if mins > 0 and not self.offt.isActive():
                self.offt.start(int(mins * 60000))
        self.q.put(("set", h, s, v))

    def _turn_off(self):
        if self.pl.mp.playbackState() != PLAYING:
            self.off_sent = True
            self.q.put(("off",))

    def test(self):
        self.start()
        self.q.put(("blink",))
        QTimer.singleShot(3500, self.apply)

    def stop(self):
        self.q.put(("quit",))                                # при закрытии ленту не трогаем: цвет остаётся как был

    # ---------- фоновый поток ----------
    def start(self):
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def _st(self, s):
        if s != self.state:
            self.state = s
            self.status.emit(s)

    def _connect(self):
        import tinytuya
        c, saved = self.cfg, float(self.cfg["light_ver"] or 0)
        for ver in dict.fromkeys(([saved] if saved else []) + [3.5, 3.4, 3.3]):
            d = tinytuya.BulbDevice(c["light_id"], c["light_ip"].strip(), c["light_key"])
            d.set_version(ver)
            d.set_socketPersistent(True)
            try:
                d.set_socketTimeout(3)
            except Exception:
                pass
            st = d.status()
            if isinstance(st, dict) and "dps" in st and "Error" not in st:
                if ver != saved:
                    c["light_ver"] = ver
                    c.save()
                return d
        return None

    def _run(self):
        try:
            import tinytuya  # noqa: F401  (проверка наличия; сборка PyInstaller подхватывает модуль)
        except Exception:
            self._st("nolib")
            return
        d, cur, last = None, None, None
        while True:
            try:
                cmd = self.q.get(timeout=2)
            except queue.Empty:
                cmd = None
            while cmd and cmd[0] == "set":                               # накопившиеся команды: берём последнюю
                try:
                    nxt = self.q.get_nowait()
                except queue.Empty:
                    break
                cmd = nxt
                if nxt[0] != "set":
                    break
            if cmd and cmd[0] == "quit":
                return
            if cmd and cmd[0] == "set":
                last = cmd
            if d is None:
                if not self.configured() or not self.cfg["light_on"]:
                    continue
                try:
                    d = self._connect()
                except Exception:
                    d = None
                if d is None:
                    self._st("wait")
                    time.sleep(3)
                    continue
                self._st("ok")
                cur = None
                if last:
                    cmd = last                                           # после восстановления связи повторяем последнее
            try:
                if cmd and cmd[0] == "set":
                    cur = self._fade(d, cur, cmd[1], cmd[2], cmd[3])
                elif cmd and cmd[0] == "off":
                    self._send(d, {"20": False})
                    cur = None
                elif cmd and cmd[0] == "blink":
                    for h in (0, 120, 240):
                        self._send(d, {"20": True, "21": "colour", "24": hexcol(h, 1000, 800)})
                        time.sleep(0.8)
                    cur = None
            except Exception:
                d, cur = None, None
                self._st("wait")

    def _send(self, d, dps, nowait=False):
        r = d.set_multiple_values(dps, nowait=nowait)
        if isinstance(r, dict) and r.get("Error"):
            raise OSError(r["Error"])

    def _fade(self, d, cur, h, s, v):
        """Плавный переход к новому цвету (по кратчайшей дуге оттенка); яркость и насыщенность — линейно."""
        steps = 6 if cur else 1
        for k in range(1, steps + 1):
            t = k / steps
            if cur:
                dh = ((h - cur[0] + 540) % 360) - 180
                ch, cs, cv = (cur[0] + dh * t) % 360, cur[1] + (s - cur[1]) * t, cur[2] + (v - cur[2]) * t
            else:
                ch, cs, cv = h, s, v
            dps = {"24": hexcol(ch, cs, cv)}
            if k == 1:
                dps.update({"20": True, "21": "colour"})
            self._send(d, dps, nowait=(k < steps))
            if k < steps:
                time.sleep(0.15)
                if not self.q.empty():                               # пришла новая команда — переходим сразу к ней
                    return (ch, cs, cv)
        return (h, s, v)
