"""Сопряжение и сессии: одноразовый токен (5 мин), сессионные токены в SQLite (только хэши), rate limit."""
import hashlib, hmac, logging, os, re, secrets, sqlite3, threading, time
from logging.handlers import RotatingFileHandler

PAIR_TTL = 300


def get_logger():
    """Локальный лог remote.log: включение/выключение, сопряжения, подключения. Без содержимого команд."""
    log = logging.getLogger("seasons.remote")
    if not log.handlers:
        log.setLevel(logging.INFO)
        d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "SeasonsDesktop")
        os.makedirs(d, exist_ok=True)
        h = RotatingFileHandler(os.path.join(d, "remote.log"), maxBytes=200_000, backupCount=2, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
        log.propagate = False
    return log


def device_name(ua):
    """Человекочитаемое имя устройства из User-Agent."""
    ua = ua or ""
    dev = "iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else "Android" if "Android" in ua else \
        "Windows" if "Windows" in ua else "Mac" if "Macintosh" in ua else "Linux" if "Linux" in ua else "Устройство"
    m = re.search(r"Android[^;)]*;\s*([^;)]+?)(?:\s+Build|[;)])", ua)
    if m and dev == "Android":
        dev = "Android " + m.group(1).strip()
    br = "Edge" if "Edg/" in ua or "EdgA/" in ua else "Opera" if "OPR/" in ua else \
        "Firefox" if "Firefox" in ua or "FxiOS" in ua else "Chrome" if "Chrome" in ua or "CriOS" in ua else \
        "Safari" if "Safari" in ua else ""
    return f"{dev} · {br}" if br else dev


class RateLimiter:
    """Не более `limit` попыток за `window` секунд с одного ключа (IP). Без внешних библиотек."""
    def __init__(self, limit=5, window=60.0):
        self.limit, self.window, self.hits, self.lock = limit, window, {}, threading.Lock()

    def allow(self, key):
        now = time.time()
        with self.lock:
            lst = [t for t in self.hits.get(key, []) if now - t < self.window]
            ok = len(lst) < self.limit
            if ok:
                lst.append(now)
            self.hits[key] = lst
            if len(self.hits) > 500:                       # не копим мусор
                self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < self.window}
            return ok


def _h(token):
    return hashlib.sha256(token.encode()).hexdigest()


class AuthStore:
    """Сессионные токены (хранятся только sha256-хэши). Потокобезопасно."""
    def __init__(self, path):
        self.lock = threading.Lock()
        self.con = sqlite3.connect(path, check_same_thread=False, timeout=5)
        try:
            self.con.execute("PRAGMA journal_mode=WAL")
        except sqlite3.Error:
            pass
        self.con.execute("""CREATE TABLE IF NOT EXISTS remote_devices(
            id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT UNIQUE NOT NULL, name TEXT, ua TEXT,
            ip TEXT, created REAL, last_seen REAL)""")
        self.con.commit()
        self.touched = {}

    def create_session(self, ua, ip):
        token = secrets.token_urlsafe(48)
        now = time.time()
        with self.lock, self.con:
            cur = self.con.execute(
                "INSERT INTO remote_devices(token_hash, name, ua, ip, created, last_seen) VALUES(?,?,?,?,?,?)",
                (_h(token), device_name(ua), (ua or "")[:300], ip, now, now))
        return token, cur.lastrowid

    def validate(self, token):
        """dict устройства или None. last_seen обновляется не чаще раза в 30 с."""
        if not token or len(token) > 200:
            return None
        h = _h(token)
        with self.lock:
            r = self.con.execute("SELECT id, token_hash, name, ua, ip, created, last_seen FROM remote_devices "
                                 "WHERE token_hash=?", (h,)).fetchone()
            if not r or not hmac.compare_digest(r[1], h):
                return None
            now = time.time()
            if now - self.touched.get(r[0], 0) > 30:
                self.touched[r[0]] = now
                with self.con:
                    self.con.execute("UPDATE remote_devices SET last_seen=? WHERE id=?", (now, r[0]))
        return {"id": r[0], "name": r[2], "ua": r[3], "ip": r[4], "created": r[5], "last_seen": now}

    def devices(self):
        with self.lock:
            rows = self.con.execute("SELECT id, name, ip, created, last_seen FROM remote_devices "
                                    "ORDER BY last_seen DESC").fetchall()
        return [{"id": r[0], "name": r[1], "ip": r[2], "created": r[3], "last_seen": r[4]} for r in rows]

    def revoke(self, device_id):
        with self.lock, self.con:
            cur = self.con.execute("DELETE FROM remote_devices WHERE id=?", (device_id,))
        return cur.rowcount > 0

    def revoke_all(self):
        with self.lock, self.con:
            ids = [r[0] for r in self.con.execute("SELECT id FROM remote_devices")]
            self.con.execute("DELETE FROM remote_devices")
        return ids


class Pairing:
    """Одноразовый токен сопряжения: TTL 5 минут, использовать можно один раз."""
    def __init__(self, store, log):
        self.store, self.log, self.lock = store, log, threading.Lock()
        self.token, self.exp, self.page_ip = None, 0.0, None

    def new_token(self):
        with self.lock:
            self.token, self.exp, self.page_ip = secrets.token_urlsafe(32), time.time() + PAIR_TTL, None
            return self.token

    def clear(self):
        with self.lock:
            self.token, self.exp = None, 0.0

    def remaining(self):
        with self.lock:
            return max(0, int(self.exp - time.time())) if self.token else 0

    def note_page(self, ip):
        self.page_ip = ip

    def confirm(self, token, ip, ua):
        """('ok', (session_token, device_id)) | ('expired', None) | ('invalid', None)."""
        with self.lock:
            if not self.token or time.time() > self.exp:
                return "expired", None
            if not isinstance(token, str) or not hmac.compare_digest(token, self.token):
                return "invalid", None
            self.token = None                                # одноразовый — сразу гасим
            seen = self.page_ip
        if seen and seen != ip:                              # мягкая проверка: только предупреждение
            self.log.warning("pairing: IP открытия страницы (%s) и подтверждения (%s) различаются", seen, ip)
        return "ok", self.store.create_session(ua, ip)
