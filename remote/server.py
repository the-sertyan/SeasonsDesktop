"""HTTP/WebSocket-сервер пульта (FastAPI + uvicorn в отдельном потоке) и его менеджер для Qt."""
import json, os, socket, sys, threading, time, urllib.request
from types import SimpleNamespace
from PySide6.QtCore import QObject, QTimer, Signal
from db import db_path
from .auth import AuthStore, Pairing, RateLimiter, get_logger
from .bridge import Bridge
from .controller import Controller, CtlError, Events
from .hub import ConnectionManager
from .netutil import default_ip, free_port, list_ipv4


def static_dir():
    """remote/static из исходников или из бандла PyInstaller (sys._MEIPASS)."""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "remote", "static")


class ApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


def create_app(ctx):
    from fastapi import Depends, FastAPI, Request, WebSocket
    from fastapi.responses import FileResponse, JSONResponse, Response
    from fastapi.staticfiles import StaticFiles
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as StarletteHTTPException

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def err(code, msg):
        return JSONResponse({"error": msg, "code": code}, status_code=code)

    @app.exception_handler(ApiError)
    async def _api(request, exc):
        return err(exc.code, exc.msg)

    @app.exception_handler(CtlError)
    async def _ctl(request, exc):
        return err(exc.code, exc.msg)

    @app.exception_handler(RequestValidationError)
    async def _val(request, exc):
        return err(400, "invalid parameters")

    @app.exception_handler(StarletteHTTPException)
    async def _http(request, exc):
        return err(exc.status_code, str(exc.detail))

    @app.exception_handler(Exception)
    async def _any(request, exc):
        return err(500, "internal error")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # защита от DNS-rebinding: только localhost и LAN-IP этой машины
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in ctx.allowed():
            return err(403, "forbidden host")
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path in ("/", "/pair", "/manifest.json", "/sw.js") or request.url.path.startswith("/static"):
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    def ip_of(request):
        return request.client.host if request.client else ""

    async def auth(request: Request):
        h = request.headers.get("authorization", "")
        tok = h[7:].strip() if h.lower().startswith("bearer ") else None
        if not tok and request.url.path.startswith("/api/cover/"):        # <img> не умеет заголовки
            tok = request.query_params.get("token")
        dev = ctx.store.validate(tok) if tok else None
        if not dev:
            raise ApiError(401, "unauthorized")
        request.state.device = dev
        return dev

    async def body(request):
        try:
            d = await request.json()
        except Exception:
            return {}
        return d if isinstance(d, dict) else {}

    async def run(fn):
        return await ctx.bridge.run(fn)

    async def act(fn):
        await run(fn)
        return {"ok": True}

    # ---------- без авторизации ----------
    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/")
    async def index():
        return FileResponse(os.path.join(ctx.static, "index.html"))

    @app.get("/manifest.json")
    async def manifest():
        return FileResponse(os.path.join(ctx.static, "manifest.json"), media_type="application/manifest+json")

    @app.get("/pair")
    async def pair_page(request: Request):
        ip = ip_of(request)
        if not ctx.rl_page.allow(ip):
            raise ApiError(429, "too many requests")
        ctx.pairing.note_page(ip)
        return FileResponse(os.path.join(ctx.static, "pair.html"))

    @app.post("/api/pair/confirm")
    async def pair_confirm(request: Request):
        ip = ip_of(request)
        if not ctx.rl_pair.allow(ip):                                     # 5 попыток в минуту с одного IP
            ctx.log.warning("pairing: rate limit ip=%s", ip)
            raise ApiError(429, "too many attempts, try again in a minute")
        token = (await body(request)).get("token")
        status, res = ctx.pairing.confirm(token, ip, request.headers.get("user-agent", ""))
        if status != "ok":
            ctx.log.warning("pairing failed (%s) ip=%s", status, ip)
            raise ApiError(410 if status == "expired" else 400,
                           "token expired or already used" if status == "expired" else "invalid token")
        session, did = res
        ctx.log.info("pairing ok device_id=%s ip=%s", did, ip)
        ctx.on_paired()
        return {"token": session, "device_id": did}

    # ---------- состояние ----------
    @app.get("/api/state")
    async def state(dev=Depends(auth)):
        return await run(ctx.ctrl.state)

    # ---------- плеер ----------
    @app.post("/api/player/play")
    async def p_play(dev=Depends(auth)):
        return await act(ctx.ctrl.play)

    @app.post("/api/player/pause")
    async def p_pause(dev=Depends(auth)):
        return await act(ctx.ctrl.pause)

    @app.post("/api/player/toggle")
    async def p_toggle(dev=Depends(auth)):
        return await act(ctx.ctrl.toggle)

    @app.post("/api/player/next")
    async def p_next(dev=Depends(auth)):
        return await act(ctx.ctrl.next)

    @app.post("/api/player/prev")
    async def p_prev(dev=Depends(auth)):
        return await act(ctx.ctrl.prev)

    @app.post("/api/player/play_track")
    async def p_play_track(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.play_track(d))

    @app.post("/api/player/seek")
    async def p_seek(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.seek(d))

    @app.post("/api/player/volume")
    async def p_volume(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.volume(d))

    @app.post("/api/player/shuffle")
    async def p_shuffle(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.shuffle(d))

    @app.post("/api/player/repeat")
    async def p_repeat(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.repeat(d))

    # ---------- очередь и библиотека ----------
    @app.get("/api/queue")
    async def q_get(dev=Depends(auth)):
        return await run(ctx.ctrl.queue)

    @app.post("/api/queue/play_next")
    async def q_play_next(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.q_play_next(d))

    @app.post("/api/queue/add")
    async def q_add(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.q_add(d))

    @app.post("/api/queue/clear")
    async def q_clear(dev=Depends(auth)):
        return await act(ctx.ctrl.q_clear)

    @app.post("/api/queue/remove")
    async def q_remove(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.q_remove(d))

    @app.post("/api/queue/reorder")
    async def q_reorder(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.q_reorder(d))

    @app.get("/api/tracks")
    async def tracks(request: Request, dev=Depends(auth)):
        qp = request.query_params
        try:
            limit, offset = max(1, min(int(qp.get("limit", 50)), 200)), max(0, int(qp.get("offset", 0)))
        except ValueError:
            raise ApiError(400, "limit/offset: числа")
        flt = {k: qp[k] for k in ("artist", "album", "album_artist") if k in qp}
        if "playlist" in qp:
            try:
                flt["playlist"] = int(qp["playlist"])
            except ValueError:
                raise ApiError(400, "playlist: число")
        return await run(lambda: ctx.ctrl.tracks(qp.get("q", ""), limit, offset, qp.get("fav") == "1", **flt))

    @app.post("/api/player/favorite")
    async def p_fav(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.fav(d))

    @app.get("/api/library/{kind}")
    async def library(kind: str, dev=Depends(auth)):
        if kind not in ("artists", "albums", "lists"):
            raise ApiError(404, "unknown kind")
        return await run(lambda: ctx.ctrl.library(kind))

    @app.post("/api/player/play_list")
    async def p_play_list(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.play_list(d))

    @app.post("/api/wave")
    async def wave(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.wave(d))

    @app.post("/api/wave/exclude")
    async def wave_exclude(dev=Depends(auth)):
        return await act(lambda: ctx.ctrl.wave_exclude())

    @app.get("/api/system/volume")
    async def sysvol_get(dev=Depends(auth)):
        return await run(lambda: ctx.ctrl.sysvol())

    @app.post("/api/system/volume")
    async def sysvol_set(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await run(lambda: ctx.ctrl.sysvol(d))

    @app.get("/sw.js")
    async def sw():
        return FileResponse(os.path.join(ctx.static, "sw.js"), media_type="text/javascript",
                            headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})

    @app.get("/api/cover/{track_id}")
    async def cover(track_id: int, dev=Depends(auth)):
        data = await run(lambda: ctx.ctrl.cover(track_id))
        if data is None:
            raise ApiError(404, "no such track")
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    # ---------- виджеты, оформление ----------
    @app.get("/api/widgets")
    async def widgets(dev=Depends(auth)):
        return await run(ctx.ctrl.widgets)

    @app.post("/api/widgets/{widget_id}/toggle")
    async def widget_toggle(widget_id: str, request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.widget_toggle(widget_id, d))

    @app.post("/api/season")
    async def season(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.season(d))

    @app.post("/api/theme")
    async def theme(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.theme(d))

    @app.post("/api/effects/pause")
    async def effects_pause(request: Request, dev=Depends(auth)):
        d = await body(request)
        return await act(lambda: ctx.ctrl.effects_pause(d))

    @app.post("/api/tractor/call")
    async def tractor(dev=Depends(auth)):
        await act(ctx.ctrl.tractor)
        ctx.hub.publish("tractor_called", {})
        return {"ok": True}

    # ---------- устройства ----------
    @app.get("/api/devices")
    async def devices(dev=Depends(auth)):
        online = ctx.hub.online_ids()
        return [{**d, "online": d["id"] in online, "current": d["id"] == dev["id"]} for d in ctx.store.devices()]

    @app.post("/api/devices/revoke_all")
    async def revoke_all(dev=Depends(auth)):
        ids = ctx.store.revoke_all()
        for i in ids:
            await ctx.hub.close_device(i)
        ctx.log.info("revoked all devices (%d)", len(ids))
        ctx.on_devices()
        return {"ok": True, "revoked": len(ids)}

    @app.post("/api/devices/{device_id}/revoke")
    async def revoke(device_id: int, dev=Depends(auth)):
        if not ctx.store.revoke(device_id):
            raise ApiError(404, "no such device")
        await ctx.hub.close_device(device_id)
        ctx.hub.publish("device_disconnected", {"device_id": device_id})
        ctx.log.info("device revoked id=%s", device_id)
        ctx.on_devices()
        return {"ok": True}

    # ---------- WebSocket ----------
    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        host = (ws.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in ctx.allowed():
            await ws.close(code=1008)
            return
        tok = ws.query_params.get("token")
        try:
            dev = ctx.store.validate(tok) if tok else None
        except Exception:
            dev = None                                   # ошибка хранилища = токен недействителен, а не HTTP 500
        await ws.accept()
        if not dev:
            await ws.close(code=4401)                    # токен недействителен → клиент покажет «сопряжение истекло»
            return
        ctx.hub.connect(ws, dev)
        ctx.log.info("device connected id=%s name=%s", dev["id"], dev["name"])
        ctx.hub.publish("device_connected", {"device_id": dev["id"], "name": dev["name"]})
        ctx.on_devices()
        try:
            await ws.send_json({"event": "state", "data": await run(ctx.ctrl.state)})   # полный снимок при подключении
            while True:
                msg = await ws.receive_text()
                if msg.strip() == "ping":
                    await ws.send_json({"event": "pong", "data": {}})
        except Exception:
            pass
        finally:
            ctx.hub.disconnect(ws)
            ctx.log.info("device disconnected id=%s", dev["id"])
            ctx.hub.publish("device_disconnected", {"device_id": dev["id"]})
            ctx.on_devices()

    app.mount("/static", StaticFiles(directory=ctx.static), name="static")
    return app


class RemoteServer(QObject):
    """Менеджер сервера: включение/выключение, интерфейс, порт, QR-токен, устройства. Состояние — в SQLite."""
    changed, checked, paired = Signal(), Signal(str), Signal()

    def __init__(self, win):
        super().__init__()
        self.win, self.db, self.log = win, win.db, get_logger()
        self.store = AuthStore(db_path())
        self.pairing = Pairing(self.store, self.log)
        self.hub, self.bridge, self.ctrl = ConnectionManager(), Bridge(), Controller(win)
        self.events = Events(win, self.ctrl, self.hub)
        self.rl_pair, self.rl_page = RateLimiter(5, 60), RateLimiter(20, 60)
        self.thread = self.server = None
        self.ip, self.port, self.no_lan, self.error, self.running = None, None, False, "", False
        self.poll = QTimer(self)
        self.poll.timeout.connect(self._poll_started)
        self.paired.connect(self._on_paired)

    # ---------- сохранённые настройки (SQLite) ----------
    @property
    def enabled(self):
        return bool(self.db.kv_get("remote.enabled", None))

    @property
    def iface(self):
        return self.db.kv_get("remote.iface", None) or ""

    @property
    def saved_port(self):
        p = self.db.kv_get("remote.port", None)
        return p if isinstance(p, int) and 1024 <= p <= 65535 else 8000

    def url(self):
        return f"http://{self.ip}:{self.port}" if self.ip and self.port else ""

    def pair_url(self):
        t = self.pairing.token
        return f"{self.url()}/pair?token={t}" if t and not self.no_lan else ""

    def pick_ip(self):
        ifaces = list_ipv4()
        if self.iface and self.iface in {ip for ip, _ in ifaces}:
            return self.iface
        return default_ip(ifaces) or (ifaces[0][0] if ifaces else None)

    # ---------- жизненный цикл ----------
    def autostart(self):
        if self.enabled:
            self.start()

    def set_enabled(self, on):
        self.db.kv_put("remote.enabled", bool(on))
        if on:
            self.log.info("server enabled")
            self.start()
        else:
            self.log.info("server disabled")
            self.stop()
            n = len(self.store.revoke_all())                    # при выключении все сессии отзываются
            self.pairing.clear()
            self.log.info("sessions revoked: %d", n)
        self.changed.emit()

    def set_iface(self, ip):
        self.db.kv_put("remote.iface", ip)
        self.restart()

    def set_port(self, port):
        self.db.kv_put("remote.port", int(port))
        self.restart()

    def restart(self):
        if self.enabled:
            self.stop()
            self.start()
        self.changed.emit()

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.error, self.running = "", False
        try:
            import fastapi, uvicorn                              # noqa: F401
        except ImportError as e:
            self.error = f"не установлен модуль: {e.name}"
            self.log.error("start failed: %s", self.error)
            self.changed.emit()
            return
        ip = self.pick_ip()
        self.no_lan, self.ip = ip is None, ip or "127.0.0.1"
        self.port = free_port(self.ip, self.saved_port)           # занят — берём следующий (8001, 8002…)
        if self.port is None:
            self.error = "нет свободного порта"
            self.changed.emit()
            return
        self.db.kv_put("remote.port", self.port)                  # фактический порт сохраняем
        self.pairing.new_token()
        ctx = SimpleNamespace(
            store=self.store, pairing=self.pairing, hub=self.hub, bridge=self.bridge, ctrl=self.ctrl,
            rl_pair=self.rl_pair, rl_page=self.rl_page, log=self.log, static=static_dir(),
            allowed=lambda: {"localhost", "127.0.0.1", self.ip},
            on_paired=self.paired.emit, on_devices=self.changed.emit)
        app = create_app(ctx)
        self.thread = threading.Thread(target=self._run, args=(app,), daemon=True, name="remote-http")
        self.thread.start()
        self.log.info("server starting on %s:%s%s", self.ip, self.port, " (нет LAN)" if self.no_lan else "")
        self.poll.start(200)
        self.changed.emit()

    def _run(self, app):
        import asyncio
        import uvicorn
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self.hub.loop = loop
        kw = dict(host=self.ip, port=self.port, log_config=None, access_log=False, lifespan="off",
                  loop="asyncio", http="h11", ws="websockets", ws_ping_interval=30, ws_ping_timeout=30)
        try:
            cfg = uvicorn.Config(app, timeout_graceful_shutdown=3, **kw)
        except TypeError:                                         # старый uvicorn без этого параметра
            cfg = uvicorn.Config(app, **kw)
        self.server = uvicorn.Server(cfg)
        try:
            loop.run_until_complete(self.server.serve())
        except BaseException as e:                                # uvicorn при ошибке порта делает sys.exit
            self.error = self.error or f"сервер остановился: {e}"
            self.log.error("server crashed: %s", e)
        finally:
            self.hub.loop = None
            self.running = False
            try:
                loop.close()
            except Exception:
                pass
            self.changed.emit()

    def _poll_started(self):
        s = self.server
        if s is not None and getattr(s, "started", False) and not self.running:
            self.running = True
            self.log.info("server listening on %s", self.url())
            self.changed.emit()
        if self.running or not (self.thread and self.thread.is_alive()):
            self.poll.stop()
            self.changed.emit()

    def stop(self, wait=True):
        """Корректная остановка: закрывает WebSocket'ы, освобождает порт, поток завершается."""
        t, srv, loop = self.thread, self.server, self.hub.loop
        self.poll.stop()
        if t is None:
            return
        if loop is not None:
            try:
                import asyncio
                asyncio.run_coroutine_threadsafe(self.hub.close_all(1001), loop).result(timeout=2)
            except Exception:
                pass
        if srv is not None:
            srv.should_exit = True
        if wait:
            t.join(timeout=6)
            if t.is_alive() and srv is not None:                  # не закрылось штатно — принудительно
                srv.force_exit = True
                t.join(timeout=3)
        self.thread = self.server = None
        self.running = False
        self.log.info("server stopped")

    def _on_paired(self):
        self.pairing.new_token()                                  # готовим QR для следующего устройства
        self.changed.emit()

    def refresh_qr(self):
        self.pairing.new_token()
        self.changed.emit()

    # ---------- устройства, проверка ----------
    def devices(self):
        online = self.hub.online_ids()
        return [{**d, "online": d["id"] in online} for d in self.store.devices()]

    def revoke(self, device_id):
        if self.store.revoke(device_id):
            loop = self.hub.loop
            if loop is not None:
                import asyncio
                asyncio.run_coroutine_threadsafe(self.hub.close_device(device_id), loop)
            self.log.info("device revoked id=%s", device_id)
        self.changed.emit()

    def revoke_all(self):
        ids = self.store.revoke_all()
        loop = self.hub.loop
        if loop is not None:
            import asyncio
            for i in ids:
                asyncio.run_coroutine_threadsafe(self.hub.close_device(i), loop)
        self.log.info("revoked all devices (%d)", len(ids))
        self.changed.emit()

    def check(self):
        def work():
            try:
                if not self.running:
                    raise RuntimeError("сервер не запущен")
                with socket.create_connection((self.ip, self.port), timeout=2):
                    pass
                with urllib.request.urlopen(f"{self.url()}/health", timeout=3) as r:
                    ok = json.loads(r.read().decode()).get("status") == "ok"
                self.checked.emit(f"✓ Порт {self.port} слушается, сервер отвечает: {self.url()}" if ok
                                  else "⚠ Сервер ответил неожиданно")
            except Exception as e:
                self.checked.emit(f"⚠ Проверка не удалась: {e}")
        threading.Thread(target=work, daemon=True).start()
