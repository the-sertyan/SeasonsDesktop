"""Конфиг, сезоны, автозапуск, вспомогательные функции."""
import copy, json, os, sys
from datetime import date

APP = "SeasonsDesktop"
SEASONS = {"winter": "Зима", "autumn": "Осень", "spring": "Весна", "summer": "Лето"}
THEMES = {"Сезонная": "seasonal", "Discord": "discord", "Spotify": "spotify", "Светлая": "light"}
TRACTOR_COLORS = ["#de4830", "#3f9b4b", "#2f6fd0", "#e8b923", "#f07a1c", "#8e5bd6"]
DEFAULTS = {
    "season": "auto", "effects": True, "density": 50, "speed": 50, "wind": 50,
    "opacity": 100, "pile_max": 44, "fps": 30, "pause_fs": True, "theme": "seasonal",
    "tractor": True, "tractor_size": 100, "tractor_speed": 100, "tractor_color": "#de4830",
    "tractor_mode": "auto", "tractor_smoke": True,
    "volume": 60, "music_dir": "", "autoplay": False, "resume": True, "shuffle": False,
    "repeat": 0, "fade": True, "audio_device": "", "autostart": False,
    "favs": [], "last_track": "", "stats": {},
    "city": "Lelystad", "units": "c", "weather_fx": False, "hotkeys": False,
    "game_mode": True, "game_music": "duck", "game_hide_fx": True, "break_min": 0,
    "discord": False, "discord_app_id": "", "discord_game": True, "discord_image": "", "ui_mode": "classic", "ui_games_view": "grid", "light_on": False, "light_sync": "parallel", "light_devices": [], "light_id": "", "light_ip": "", "light_key": "", "light_ver": 0.0, "light_bright": 100, "light_mode": "fixed", "light_pause_dim": True, "light_off_min": 5, "lyrics_show": True, "normalize": True, "crossfade": 0, "tod": {}, "excluded": [], "last_version": "", "auto_update": True, "update_checked": 0, "update_skip": "", "discord_mode": "both", "notify_track": True, "lyrics_online": True, "plays": {}, "skips": {}, "discord_cover": True, "discord_buttons": True, "discord_pause": True,
    "games": [], "game_stats": {}, "game_day": {},
    # --- мини-плеер, хоткеи, очередь ---
    "hotkey_map": {}, "mini_opacity": 100, "mini_click": False, "mini_scale": 100,
    "mini_magnet": True, "restore_queue": False,
    # --- окна ---
    "remember_geom": True, "geom": {}, "geo": {},
    # --- виджеты рабочего стола (по умолчанию всё выключено) ---
    "w_edit": False, "w_clock": False, "w_clock_mode": "clock_date", "w_clock_cd": 25,
    "w_weather": False, "w_rates": False, "w_stocks": False, "w_sys": False,
    "w_net": False, "w_time": False,
    "rates_base": "EUR", "rates_list": "USD,GBP,PLN", "stocks_list": "AAPL,NVDA,TSLA",
    "mascot_live": False, "tired_h": 3,
    # --- учёт времени (локально) ---
    "track_time": False, "idle_min": 5, "browser_work": False,
    "work_apps": "winword.exe,excel.exe,powerpnt.exe,code.exe,devenv.exe,pycharm64.exe,outlook.exe,notepad++.exe",
    # --- скринсейвер ---
    "saver": False, "saver_min": 10, "saver_mode": "current", "saver_season": "winter", "saver_dim": 60,
}
EFFECT = {"force": None}                        # погодный режим эффектов (rain/snow)


class Config(dict):
    def __init__(self):
        super().__init__(copy.deepcopy(DEFAULTS))
        d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP)
        os.makedirs(d, exist_ok=True)
        self.path = os.path.join(d, "config.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
        except Exception:
            pass

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(dict(self), f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    def reset(self):
        # данные, а не настройки: избранное, статистика, игры, подключённые устройства подсветки и то,
        # чему научилась «Моя волна» (прослушивания, пропуски, исключённые исполнители)
        keep = {k: self[k] for k in ("favs", "stats", "music_dir", "last_track", "games",
                                     "game_stats", "game_day", "city", "geom", "geo", "hotkey_map",
                                     "light_devices", "light_id", "light_ip", "light_key", "light_ver",
                                     "plays", "skips", "tod", "excluded", "ui_mode")}
        self.clear()
        self.update(copy.deepcopy(DEFAULTS))
        self.update(keep)
        self.save()


def current_season(cfg):
    if cfg["season"] in SEASONS:
        return cfg["season"]
    m = date.today().month
    return "winter" if m in (12, 1, 2) else "spring" if m in (3, 4, 5) else \
        "summer" if m in (6, 7, 8) else "autumn"


def effect_season(cfg):
    """Сезон для эффектов на рабочем столе (с учётом реальной погоды)."""
    if cfg["weather_fx"] and EFFECT["force"]:
        return EFFECT["force"]
    return current_season(cfg)


def next_season(today=None):
    """(ключ следующего сезона, дней до него) по календарю."""
    t = today or date.today()
    best = None
    for m, k in ((3, "spring"), (6, "summer"), (9, "autumn"), (12, "winter")):
        d = date(t.year, m, 1)
        if d <= t:
            d = date(t.year + 1, m, 1)
        if best is None or d < best[0]:
            best = (d, k)
    return best[1], (best[0] - t).days


def fmt_time(ms):
    s = int(ms // 1000)
    return f"{s // 60}:{s % 60:02d}"


def fmt_long(sec):
    m = int(sec // 60)
    return f"{m // 60} ч {m % 60:02d} мин" if m >= 60 else f"{m} мин"


def fullscreen_app_active():
    """True, если на переднем плане полноэкранное приложение (игра, видео)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        h = u.GetForegroundWindow()
        if not h:
            return False
        cls = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, cls, 64)
        if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return False
        r = wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        return (r.left <= 0 and r.top <= 0 and
                r.right >= u.GetSystemMetrics(0) and r.bottom >= u.GetSystemMetrics(1))
    except Exception:
        return False


def set_autostart(on):
    try:
        import winreg
    except ImportError:
        return
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                         r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                         winreg.KEY_SET_VALUE)
    try:
        if on:
            if getattr(sys, "frozen", False):
                cmd = f'"{sys.executable}" --minimized'
            else:
                py = sys.executable.replace("python.exe", "pythonw.exe")
                cmd = f'"{py}" "{os.path.abspath(sys.argv[0])}" --minimized'
            winreg.SetValueEx(key, APP, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, APP)
            except FileNotFoundError:
                pass
    finally:
        winreg.CloseKey(key)
