"""Управление RGB-устройствами Tuya / Smart Life по локальной сети."""
import json
import math
import queue
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal
from core import current_season
from player import PLAYING


SEASON_COLOR = {
    "winter": (205, 700),
    "spring": (130, 800),
    "summer": (42, 900),
    "autumn": (24, 950),
}

STATUS_TEXT = {
    "off": "выключено",
    "nocfg": "не настроено",
    "nolib": "не установлена библиотека tinytuya",
    "wait": "нет связи с устройствами",
    "ok": "подключено",
}


def vivid_color(img):
    """Определяет наиболее выразительный цвет обложки."""
    from PySide6.QtCore import Qt

    small = img.scaled(
        48, 48,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    bins = [[0.0, 0.0, 0.0, 0.0] for _ in range(24)]

    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixelColor(x, y)
            h, s, v = c.hueF(), c.saturationF(), c.valueF()

            if h < 0 or s < 0.25 or v < 0.25:
                continue

            weight = s * s * v
            b = bins[int(h * 24) % 24]
            angle = h * 2 * math.pi

            b[0] += weight
            b[1] += math.sin(angle) * weight
            b[2] += math.cos(angle) * weight
            b[3] += s * weight

    top = max(bins, key=lambda b: b[0])

    if top[0] <= 0:
        return 0, 0

    hue = (math.degrees(math.atan2(top[1], top[2])) + 360) % 360
    saturation = min(1.0, max(0.65, top[3] / top[0] * 1.15))

    return int(hue), int(saturation * 1000)


def parse_devices(path):
    """
    Читает devices.json TinyTuya.
    Поддерживает как colour_data, так и colour_data_v2.
    Реле и устройства без RGB DP пропускаются.
    """
    with open(path, encoding="utf-8") as file:
        data = json.load(file)

    result = []

    for device in data:
        codes = {
            str(item.get("code", "")).lower()
            for item in (device.get("mapping") or {}).values()
        }

        has_color = any(
            "colour_data" in code or code == "colour"
            for code in codes
        )

        if not (
            device.get("id")
            and device.get("key")
            and has_color
        ):
            continue

        result.append({
            "name": device.get("name") or device["id"],
            "id": device["id"],
            "ip": device.get("ip", ""),
            "key": device["key"],
            "ver": float(device.get("version") or 0),
            "enabled": True,
        })

    return result


def hexcol(h, s, v):
    """
    Кодировка HSV для DP 24:
    HHHH SSSS VVVV.

    Совместима с текущей LED-лентой и лампами Tuya RGB.
    """
    return (
        f"{int(h) % 360:04x}"
        f"{int(max(0, min(1000, s))):04x}"
        f"{int(max(10, min(1000, v))):04x}"
    )


class LightSync(QObject):
    """Управляет выбранными RGB-устройствами одним общим цветом."""

    status = Signal(str)

    def __init__(self, win):
        super().__init__(win)

        self.win = win
        self.cfg = win.cfg
        self.pl = win.player

        self.q = queue.Queue()
        self.thread = None
        self.state = "off"

        self.cc = {}
        self.off_sent = False

        self.dbt = QTimer(self)
        self.dbt.setSingleShot(True)
        self.dbt.timeout.connect(self.apply)

        self.offt = QTimer(self)
        self.offt.setSingleShot(True)
        self.offt.timeout.connect(self._turn_off)

        self.pl.changed.connect(self.refresh)
        self.pl.mp.playbackStateChanged.connect(self.refresh)

    def refresh(self, *_):
        self.dbt.start(250)

    def devices(self):
        """
        Возвращает отмеченные устройства.
        Старые конфигурации с одиночными light_id/light_ip/light_key
        продолжают работать.
        """
        saved = self.cfg.get("light_devices")

        if saved:
            return [
                dict(device)
                for device in saved
                if (
                    device.get("enabled", True)
                    and device.get("id")
                    and device.get("ip")
                    and device.get("key")
                )
            ]

        if all(
            self.cfg.get(key)
            for key in ("light_id", "light_ip", "light_key")
        ):
            return [{
                "name": "LED-лента",
                "id": self.cfg["light_id"],
                "ip": self.cfg["light_ip"],
                "key": self.cfg["light_key"],
                "ver": self.cfg.get("light_ver", 0),
            }]

        return []

    def configured(self):
        return bool(self.devices())

    def color_for(self, index):
        key = self.pl.covers.get(index)
        pixmap = self.pl._pm.get(key) if key is not None else None

        if pixmap is None:
            return SEASON_COLOR[current_season(self.cfg)]

        if key not in self.cc:
            self.cc[key] = vivid_color(pixmap.toImage())

        return self.cc[key]

    def brightness(self):
        value = self.cfg["light_bright"] * 10

        if self.cfg["light_mode"] == "time":
            hour = time.localtime().tm_hour
            value *= (
                1.0 if 6 <= hour < 18
                else 0.6 if 18 <= hour < 23
                else 0.25
            )

        return value

    def apply(self):
        if not self.cfg["light_on"]:
            self._st("off")
            return

        if not self.configured():
            self._st("nocfg")
            return

        self.start()

        if self.pl.i < 0:
            return

        playing = self.pl.mp.playbackState() == PLAYING
        hue, saturation = self.color_for(self.pl.i)
        value = self.brightness()

        if playing:
            self.offt.stop()
            self.off_sent = False
        else:
            if self.off_sent:
                return

            if self.cfg["light_pause_dim"]:
                value *= 0.3

            minutes = self.cfg["light_off_min"]

            if minutes > 0 and not self.offt.isActive():
                self.offt.start(int(minutes * 60000))

        self.q.put(("set", hue, saturation, value))

    def _turn_off(self):
        if self.pl.mp.playbackState() != PLAYING:
            self.off_sent = True
            self.q.put(("off",))

    def test(self):
        if not self.configured():
            self._st("nocfg")
            return

        self.start()
        self.q.put(("blink",))
        QTimer.singleShot(3500, self.apply)

    def stop(self):
        self.q.put(("quit",))

    def start(self):
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(
                target=self._run,
                daemon=True,
            )
            self.thread.start()

    def _st(self, state):
        if state != self.state:
            self.state = state
            self.status.emit(state)

    def _connect_one(self, cfg):
        import tinytuya

        saved_version = float(cfg.get("ver") or 0)
        versions = list(dict.fromkeys(
            ([saved_version] if saved_version else [])
            + [3.5, 3.4, 3.3]
        ))

        for version in versions:
            device = tinytuya.BulbDevice(
                cfg["id"],
                cfg["ip"].strip(),
                cfg["key"],
            )

            device.set_version(version)
            device.set_socketPersistent(True)

            try:
                device.set_socketTimeout(3)
            except Exception:
                pass

            status = device.status()

            if (
                isinstance(status, dict)
                and "dps" in status
                and "Error" not in status
            ):
                if version != saved_version:
                    cfg["ver"] = version
                    self._save_versions(cfg)

                return device

        return None

    def _save_versions(self, changed):
        items = self.cfg.get("light_devices") or []

        for item in items:
            if item.get("id") == changed.get("id"):
                item["ver"] = changed.get("ver", 0)

        self.cfg["light_devices"] = items
        self.cfg.save()

    def _run(self):
        try:
            import tinytuya  # noqa: F401
        except Exception:
            self._st("nolib")
            return

        connected = {}
        currents = {}

        while True:
            try:
                cmd = self.q.get(timeout=2)
            except queue.Empty:
                cmd = None

            if cmd and cmd[0] == "quit":
                return

            # Если накопились команды смены цвета, используем последнюю.
            if cmd and cmd[0] == "set":
                while True:
                    try:
                        nxt = self.q.get_nowait()
                    except queue.Empty:
                        break

                    if nxt[0] == "quit":
                        return

                    if nxt[0] == "set":
                        cmd = nxt

            # Индивидуальное выключение конкретного устройства.
            if cmd and cmd[0] == "device_off":
                all_devices = self.cfg.get("light_devices") or []

                target = next(
                    (
                        item for item in all_devices
                        if item.get("id") == cmd[1]
                    ),
                    None,
                )

                if (
                    target
                    and target.get("ip")
                    and target.get("key")
                ):
                    try:
                        device = (
                            connected.get(cmd[1])
                            or self._connect_one(target)
                        )

                        if device:
                            self._send(device, {"20": False})
                            connected[cmd[1]] = device
                            currents[cmd[1]] = None

                    except Exception:
                        connected.pop(cmd[1], None)
                        self._st("wait")

                continue

            if not self.cfg.get("light_on"):
                continue

            devices = self.devices()

            if not devices:
                self._st("nocfg")
                continue

            good = 0

            for cfg in devices:
                device_id = cfg["id"]
                device = connected.get(device_id)

                try:
                    if device is None:
                        device = self._connect_one(cfg)

                        if device is None:
                            continue

                        connected[device_id] = device
                        currents[device_id] = None

                    if cmd and cmd[0] == "set":
                        currents[device_id] = self._fade(
                            device,
                            currents.get(device_id),
                            cmd[1],
                            cmd[2],
                            cmd[3],
                        )

                    elif cmd and cmd[0] == "off":
                        self._send(device, {"20": False})
                        currents[device_id] = None

                    elif cmd and cmd[0] == "blink":
                        for hue in (0, 120, 240):
                            self._send(device, {
                                "20": True,
                                "21": "colour",
                                "24": hexcol(hue, 1000, 800),
                            })
                            time.sleep(0.35)

                        currents[device_id] = None

                    good += 1

                except Exception:
                    connected.pop(device_id, None)
                    currents[device_id] = None

            if good == len(devices):
                self._st("ok")
            else:
                self._st("wait")
                time.sleep(1.5)

    def _send(self, device, dps, nowait=False):
        result = device.set_multiple_values(
            dps,
            nowait=nowait,
        )

        if isinstance(result, dict) and result.get("Error"):
            raise OSError(result["Error"])

    def _fade(self, device, current, hue, saturation, value):
        """Плавно меняет цвет по кратчайшей дуге оттенка."""
        steps = 6 if current else 1

        for step in range(1, steps + 1):
            t = step / steps

            if current:
                dh = ((hue - current[0] + 540) % 360) - 180

                ch = (current[0] + dh * t) % 360
                cs = current[1] + (saturation - current[1]) * t
                cv = current[2] + (value - current[2]) * t
            else:
                ch, cs, cv = hue, saturation, value

            # DP 24 одинаков для LED-ленты и RGB-ламп.
            dps = {"24": hexcol(ch, cs, cv)}

            if step == 1:
                dps.update({
                    "20": True,
                    "21": "colour",
                })

            self._send(
                device,
                dps,
                nowait=(step < steps),
            )

            if step < steps:
                time.sleep(0.12)

                if not self.q.empty():
                    return ch, cs, cv

        return hue, saturation, value