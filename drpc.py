"""Discord Rich Presence (через pypresence) в фоновом потоке."""
import json, os, queue, re, threading, time, urllib.parse, urllib.request
from PySide6.QtCore import QObject, Signal


_COVERS, _FAIL, _BUSY = {}, {}, set()
_CACHE_TTL = 7 * 24 * 60 * 60  # раз в неделю обновляем URL Deezer в фоне
_CACHE_LOCK = threading.RLock()


def _cache_path():
    """Постоянный кэш в %APPDATA%\\SeasonsDesktop (или домашней папке вне Windows)."""
    root = os.environ.get("APPDATA", os.path.expanduser("~"))
    folder = os.path.join(root, "SeasonsDesktop")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "discord_covers.json")


def _cache_id(key):
    return key[0] + "\\n" + key[1]


def _load_cover_cache():
    try:
        with open(_cache_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        now = time.time()
        for item, info in data.items():
            if not isinstance(info, dict) or not info.get("img"):
                continue
            parts = item.split("\\n", 1)
            if len(parts) != 2:
                continue
            # Старые записи без даты считаем устаревшими, но всё равно используем
            # до успешного получения новой ссылки.
            info.setdefault("fetched_at", 0)
            _COVERS[(parts[0], parts[1])] = info
    except (OSError, ValueError, TypeError):
        pass


def _save_cover_cache():
    """Атомарная запись: при закрытии приложения файл кэша не останется наполовину."""
    try:
        path = _cache_path()
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({_cache_id(k): v for k, v in _COVERS.items() if v and v.get("img")},
                      f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        pass


_load_cover_cache()


def _norm(s):
    return re.sub(r"[\W_]+", " ", (s or "").lower()).strip()


def _key(artist, title):
    return (_norm(artist), _norm(title))


def find_cover(artist, title):
    """Ищет обложку Deezer; свежие записи берёт с диска, устаревшие обновляет."""
    key = _key(artist, title)
    with _CACHE_LOCK:
        cached = _COVERS.get(key)
        if cached and time.time() - float(cached.get("fetched_at", 0)) < _CACHE_TTL:
            return cached
        stale = cached

    res = None
    qs = [f'artist:"{artist}" track:"{title}"' if artist else None, f"{artist} {title}".strip()]
    for q in filter(None, qs):
        try:
            url = "https://api.deezer.com/search?limit=5&q=" + urllib.parse.quote(q)
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "SeasonsDesktop"}), timeout=4) as r:
                items = json.load(r).get("data", [])
        except Exception:
            _FAIL[key] = time.time()  # при проблемах сети не долбим Deezer каждую секунду
            return stale
        for it in items:
            t = _norm(it.get("title_short") or it.get("title"))
            artist_name = _norm((it.get("artist") or {}).get("name"))
            if t and (t in key[1] or key[1] in t) and (not key[0] or key[0] in artist_name
                                                       or artist_name in key[0]):
                img = (it.get("album") or {}).get("cover_big") or ""
                if img:
                    res = {"img": img, "link": it.get("link", ""), "fetched_at": time.time()}
                    break
        if res:
            break

    if res:
        with _CACHE_LOCK:
            _COVERS[key] = res
            _save_cover_cache()
        return res
    # Не затираем рабочую старую ссылку, если Deezer не нашёл результат.
    return stale


def build_activity(d):
    """Данные от окна → аргументы pypresence. Служебные ключи: listen, cover, buttons.
    Обложка берётся только из кеша — сеть здесь не трогаем, чтобы статус уходил мгновенно."""
    d = dict(d)
    listen, cover, btn = d.pop("listen", False), d.pop("cover", None), d.pop("buttons", None)
    info = _COVERS.get(_key(*cover)) if cover else None
    if info:
        d["large_image"] = info["img"]
    if btn:
        link = (info or {}).get("link") or "https://www.youtube.com/results?search_query=" + urllib.parse.quote(btn)
        d["buttons"] = [{"label": "Найти трек", "url": link[:500]}]
    if listen:  # «Слушает …» как у Spotify: полоса прогресса и название трека вместо названия приложения
        from pypresence import ActivityType, StatusDisplayType
        d["activity_type"], d["status_display_type"] = ActivityType.LISTENING, StatusDisplayType.DETAILS
    return d


class DiscordRPC(QObject):
    status = Signal(str)  # off | noid | nolib | wait | ok

    def __init__(self, cfg):
        super().__init__()
        self.cfg, self.q, self.state, self.thread = cfg, queue.Queue(), "off", None

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def push(self, data):
        self.q.put(("set", data))

    def stop(self):
        self.q.put(("quit", None))

    def _st(self, s):
        if s != self.state:
            self.state = s
            self.status.emit(s)

    def _fetch_cover(self, cover):
        """Берёт кэш сразу; отсутствующую или недельную запись обновляет в фоне."""
        key = _key(*cover)
        cached = _COVERS.get(key)
        is_fresh = cached and time.time() - float(cached.get("fetched_at", 0)) < _CACHE_TTL
        if is_fresh or key in _BUSY or time.time() - _FAIL.get(key, 0) < 60:
            return

        def job():
            try:
                if find_cover(*cover):
                    self.q.put(("refresh", cover))
            finally:
                _BUSY.discard(key)
        _BUSY.add(key)
        threading.Thread(target=job, daemon=True).start()

    def _run(self):
        import asyncio
        try:
            from pypresence import Presence
        except Exception:
            self._st("nolib")
            return
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        rpc, app, last, dirty, sent = None, None, None, True, []
        while True:
            try:
                cmd = self.q.get(timeout=0.5 if dirty else 5)
            except queue.Empty:
                cmd = None
            if cmd:
                if cmd[0] == "quit":
                    break
                if cmd[0] == "set":
                    last, dirty = cmd[1], True
                elif last and last.get("cover") == cmd[1]:
                    dirty = True
            app_id = str(self.cfg["discord_app_id"]).strip()
            if not app_id.isdigit():
                self._st("noid")
                rpc = None
                continue
            if rpc is None or app != app_id:
                try:
                    rpc = Presence(app_id, loop=loop)
                    rpc.connect()
                    app, dirty = app_id, True
                    self._st("ok")
                except Exception:
                    rpc = None
                    self._st("wait")
                    continue
            now = time.time()
            sent = [t for t in sent if now - t < 20]
            if dirty and len(sent) < 4:
                try:
                    if last:
                        if last.get("cover"):
                            self._fetch_cover(last["cover"])
                        kw = build_activity(last)
                        try:
                            rpc.update(**kw)
                        except TypeError:
                            for k in ("activity_type", "status_display_type"):
                                kw.pop(k, None)
                            rpc.update(**kw)
                    else:
                        rpc.clear()
                    dirty = False
                    sent.append(time.time())
                except Exception:
                    rpc = None
                    self._st("wait")
        try:
            if rpc:
                rpc.close()
        except Exception:
            pass
