"""Погода (Open-Meteo, без ключей) и связь погоды с эффектами рабочего стола."""
import json, urllib.parse, urllib.request
from PySide6.QtCore import QObject, QThread, QTimer, Signal
from core import EFFECT

# WMO-код -> (описание, эмодзи, тип фона)
def describe(code, day=True):
    if code == 0:
        return ("Ясно", "☀️" if day else "🌙", "clear" if day else "night")
    if code == 1:
        return ("Преимущественно ясно", "🌤️" if day else "🌙", "clear" if day else "night")
    if code == 2:
        return ("Переменная облачность", "⛅" if day else "☁️", "cloud")
    if code == 3:
        return ("Пасмурно", "☁️", "cloud")
    if code in (45, 48):
        return ("Туман", "🌫️", "fog")
    if 51 <= code <= 57:
        return ("Морось", "🌦️", "rain")
    if 61 <= code <= 67:
        return ("Дождь", "🌧️", "rain")
    if 71 <= code <= 77:
        return ("Снег", "🌨️", "snow")
    if 80 <= code <= 82:
        return ("Ливень", "🌧️", "rain")
    if code in (85, 86):
        return ("Снегопад", "❄️", "snow")
    if code >= 95:
        return ("Гроза", "⛈️", "storm")
    return ("—", "🌡️", "cloud")


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "SeasonsDesktop"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


class WeatherWorker(QThread):
    done = Signal(object)

    def __init__(self, city, units):
        super().__init__()
        self.city, self.units = city.strip(), units

    def run(self):
        try:
            if not self.city:
                raise ValueError("Город не указан (Настройки → Погода)")
            g = _get("https://geocoding-api.open-meteo.com/v1/search?" +
                     urllib.parse.urlencode({"name": self.city, "count": 1, "language": "ru"}))
            if not g.get("results"):
                raise ValueError(f"Город «{self.city}» не найден")
            r = g["results"][0]
            q = urllib.parse.urlencode({
                "latitude": r["latitude"], "longitude": r["longitude"], "timezone": "auto",
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code,is_day",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min", "forecast_days": 5,
                "temperature_unit": "fahrenheit" if self.units == "f" else "celsius"})
            w = _get("https://api.open-meteo.com/v1/forecast?" + q)
            c, d = w["current"], w["daily"]
            out = {"city": r["name"], "country": r.get("country", ""), "lat": r["latitude"],
                   "lon": r["longitude"], "temp": round(c["temperature_2m"]),
                   "feels": round(c["apparent_temperature"]), "hum": c["relative_humidity_2m"],
                   "wind": round(c["wind_speed_10m"]), "code": c["weather_code"], "day": bool(c["is_day"]),
                   "unit": "°F" if self.units == "f" else "°C",
                   "daily": [(d["time"][i], d["weather_code"][i], round(d["temperature_2m_max"][i]),
                              round(d["temperature_2m_min"][i])) for i in range(len(d["time"]))]}
        except Exception as e:
            out = {"error": str(e) or "нет соединения"}
        self.done.emit(out)


class WeatherService(QObject):
    updated = Signal(object)

    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.data, self.worker = cfg, None, None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(15 * 60 * 1000)
        QTimer.singleShot(1500, self.refresh)

    def refresh(self):
        if self.worker and self.worker.isRunning():
            return
        self.worker = WeatherWorker(self.cfg["city"], self.cfg["units"])
        self.worker.done.connect(self._done)
        self.worker.start()

    def _done(self, d):
        self.data = d
        if "error" not in d:
            self.cfg["geo"] = {"lat": d["lat"], "lon": d["lon"]}        # для расчёта рассвета/заката
            kind = describe(d["code"])[2]
            EFFECT["force"] = "spring" if kind in ("rain", "storm") else "winter" if kind == "snow" else None
        self.updated.emit(d)

    def shutdown(self):
        if self.worker and self.worker.isRunning():
            self.worker.wait(3000)
