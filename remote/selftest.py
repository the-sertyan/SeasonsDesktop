"""Самопроверка пульта в собранном exe:  SeasonsDesktop.exe --selftest-remote [--silent]
Поднимает сервер на 127.0.0.1, проверяет /health, статику, 401, 403 (чужой Host), WebSocket 4401 и остановку.
Результат пишет в selftest_remote.txt рядом с текущей папкой (и показывает окно, если нет --silent).
Если не хватает hiddenimports uvicorn — здесь будет ImportError, а не в бою."""
import asyncio, logging, os, sys, threading, time, traceback, urllib.error, urllib.request
from types import SimpleNamespace


def _checks():
    log = []
    import fastapi, uvicorn, websockets, h11, anyio                          # noqa: F401
    import uvicorn.logging, uvicorn.loops.auto, uvicorn.protocols.http.auto       # noqa: F401
    import uvicorn.protocols.websockets.auto, uvicorn.lifespan.on                 # noqa: F401
    log.append("imports: fastapi, uvicorn (+hiddenimports), websockets, h11, anyio — OK")
    from .hub import ConnectionManager
    from .netutil import free_port
    from .server import create_app, static_dir
    ctx = SimpleNamespace(store=SimpleNamespace(validate=lambda t: None), pairing=None, hub=ConnectionManager(), bridge=None, ctrl=None, rl_pair=None,
                          rl_page=None, log=logging.getLogger("selftest"), static=static_dir(),
                          allowed=lambda: {"localhost", "127.0.0.1"}, on_paired=lambda: None, on_devices=lambda: None)
    if not os.path.isfile(os.path.join(ctx.static, "index.html")):
        raise RuntimeError("не найдена статика remote/static (проверьте --add-data)")
    log.append("static: " + ctx.static + " — OK")
    port = free_port("127.0.0.1", 8100)
    cfg = uvicorn.Config(create_app(ctx), host="127.0.0.1", port=port, log_config=None, lifespan="off",
                         loop="asyncio", http="h11", ws="websockets")
    srv = uvicorn.Server(cfg)
    th = threading.Thread(target=lambda: asyncio.run(srv.serve()), daemon=True)
    th.start()
    for _ in range(50):
        if srv.started:
            break
        time.sleep(0.1)
    if not srv.started:
        raise RuntimeError("сервер не запустился за 5 секунд")
    base = f"http://127.0.0.1:{port}"
    log.append(f"server started on {base}")
    with urllib.request.urlopen(base + "/health", timeout=3) as r:
        assert r.status == 200 and b"ok" in r.read()
    log.append("/health — OK")
    with urllib.request.urlopen(base + "/", timeout=3) as r:
        assert r.status == 200
    with urllib.request.urlopen(base + "/static/app.js", timeout=3) as r:
        assert r.status == 200
    log.append("static / и /static/app.js — OK")
    try:
        urllib.request.urlopen(base + "/api/state", timeout=3)
        raise AssertionError("/api/state без токена должен давать 401")
    except urllib.error.HTTPError as e:
        assert e.code == 401, e.code
    log.append("/api/state без токена → 401 — OK")
    try:
        urllib.request.urlopen(urllib.request.Request(base + "/health", headers={"Host": "evil.example"}), timeout=3)
        raise AssertionError("чужой Host должен давать 403")
    except urllib.error.HTTPError as e:
        assert e.code == 403, e.code
    log.append("чужой Host → 403 — OK")
    try:
        from websockets.sync.client import connect
        try:
            with connect(f"ws://127.0.0.1:{port}/ws?token=bad", open_timeout=3) as ws:
                ws.recv(timeout=3)
        except Exception as e:
            code = getattr(getattr(e, "rcvd", None), "code", None)
            assert code == 4401, f"ожидали код 4401, получили {code!r} ({e})"
        log.append("WebSocket с плохим токеном → закрыт с кодом 4401 — OK")
    except ImportError:
        log.append("WebSocket-клиент недоступен — шаг пропущен")
    srv.should_exit = True
    th.join(timeout=6)
    assert not th.is_alive(), "поток сервера не завершился"
    log.append("остановка: поток завершён, порт свободен — OK")
    return log


def run():
    silent = "--silent" in sys.argv
    try:
        lines = _checks()
        text = "\n".join(lines) + "\nSELFTEST OK"
        code = 0
    except BaseException:
        text, code = "SELFTEST FAILED\n" + traceback.format_exc(), 1
    try:
        with open(os.path.join(os.getcwd(), "selftest_remote.txt"), "w", encoding="utf-8") as f:
            f.write(text)
    except OSError:
        pass
    print(text)
    if not silent and sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text[-900:], "Seasons · проверка пульта", 0x40 if code == 0 else 0x10)
        except Exception:
            pass
    return code
