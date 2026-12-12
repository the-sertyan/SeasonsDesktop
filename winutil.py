"""Windows-утилиты: click-through, простой, блокировка, процесс переднего плана, геометрия окон."""
import ctypes, os, sys
from PySide6.QtCore import QRect, QPoint
from PySide6.QtGui import QGuiApplication

IS_WIN = sys.platform == "win32"
GWL_EXSTYLE, WS_EX_TRANSPARENT, WS_EX_LAYERED = -20, 0x20, 0x80000


def _u():
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetWindowLongW.restype = ctypes.c_long
    u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    u.GetForegroundWindow.restype = wintypes.HWND
    u.OpenInputDesktop.restype = ctypes.c_void_p
    return u


def set_click_through(widget, on):
    """Окно пропускает клики насквозь (WS_EX_TRANSPARENT | WS_EX_LAYERED)."""
    if not IS_WIN:
        return
    try:
        u = _u()
        hwnd = int(widget.winId())
        st = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
        new = (st | WS_EX_TRANSPARENT | WS_EX_LAYERED) if on else (st & ~WS_EX_TRANSPARENT)
        if new != st:
            u.SetWindowLongW(hwnd, GWL_EXSTYLE, new)
    except Exception:
        pass


class _LII(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def last_input_tick():
    if not IS_WIN:
        return 0
    try:
        lii = _LII()
        lii.cbSize = ctypes.sizeof(_LII)
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii))
        return lii.dwTime
    except Exception:
        return 0


def tick_now():
    return ctypes.windll.kernel32.GetTickCount() if IS_WIN else 0


def idle_seconds():
    """Сколько секунд нет ввода мыши/клавиатуры (GetLastInputInfo)."""
    if not IS_WIN:
        return 0.0
    return ((tick_now() - last_input_tick()) & 0xFFFFFFFF) / 1000.0


def key_down(vk):
    if not IS_WIN:
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return False


def ctrl_alt():
    return key_down(0x11) and key_down(0x12)


def is_locked():
    """True, если активен защищённый рабочий стол (экран блокировки, UAC)."""
    if not IS_WIN:
        return False
    try:
        u = _u()
        h = u.OpenInputDesktop(0, False, 0x0100)
        if not h:
            return True
        u.CloseDesktop(ctypes.c_void_p(h))
        return False
    except Exception:
        return False


def system_saver_running():
    if not IS_WIN:
        return False
    try:
        v = ctypes.c_int(0)
        ctypes.windll.user32.SystemParametersInfoW(0x72, 0, ctypes.byref(v), 0)
        return bool(v.value)
    except Exception:
        return False


def foreground_process():
    """(имя_exe_в_нижнем_регистре, полный_путь) окна на переднем плане."""
    if not IS_WIN:
        return "", ""
    try:
        from ctypes import wintypes
        u, k = _u(), ctypes.windll.kernel32
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        h = u.GetForegroundWindow()
        if not h:
            return "", ""
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        ph = k.OpenProcess(0x1000, False, pid.value)
        if not ph:
            return "", ""
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = k.QueryFullProcessImageNameW(ph, 0, buf, ctypes.byref(n))
        k.CloseHandle(ph)
        path = buf.value if ok else ""
        return os.path.basename(path).lower(), path
    except Exception:
        return "", ""


# ---------- геометрия: магнит к краям, сохранение и восстановление ----------
def snap_delta(rect, inset=0, th=20):
    """Смещение (dx, dy), чтобы карточка (rect без inset) прилипла к краям рабочей области."""
    scr = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
    a, c = scr.availableGeometry(), rect.adjusted(inset, inset, -inset, -inset)
    dx = dy = 0
    if abs(c.left() - a.left()) <= th:
        dx = a.left() - c.left()
    elif abs(c.right() - a.right()) <= th:
        dx = a.right() - c.right()
    if abs(c.top() - a.top()) <= th:
        dy = a.top() - c.top()
    elif abs(c.bottom() - a.bottom()) <= th:
        dy = a.bottom() - c.bottom()
    return dx, dy


def clamp_visible(widget):
    """Возвращает окно в видимую область, если оно уехало за экран."""
    r = widget.frameGeometry()
    for s in QGuiApplication.screens():
        i = s.availableGeometry().intersected(r)
        if i.width() >= 60 and i.height() >= 40:
            return
    a = QGuiApplication.primaryScreen().availableGeometry()
    widget.move(a.center().x() - r.width() // 2, a.center().y() - r.height() // 2)


def save_geom(widget, cfg, key, **extra):
    try:
        scr = widget.screen()
        sg = scr.geometry()
        max_ = bool(getattr(widget, "isMaximized", lambda: False)())
        g = widget.normalGeometry() if max_ else widget.geometry()
        rec = {"screen": scr.name(), "res": f"{sg.width()}x{sg.height()}", "w": g.width(), "h": g.height(),
               "x": g.x() - sg.x(), "y": g.y() - sg.y(), "max": max_}
        rec.update(extra)
        cfg["geom"][key] = rec
    except Exception:
        pass


def restore_geom(widget, cfg, key, size=True):
    """Восстанавливает позицию (и размер). Привязка к монитору по имени; вне экрана — в центр."""
    rec = cfg["geom"].get(key)
    if not rec or not cfg["remember_geom"]:
        return False
    try:
        scr = next((s for s in QGuiApplication.screens() if s.name() == rec["screen"]), None)
        if scr is None:
            scr = next((s for s in QGuiApplication.screens()
                        if f"{s.geometry().width()}x{s.geometry().height()}" == rec["res"]),
                       QGuiApplication.primaryScreen())
        sg = scr.geometry()
        if size and rec.get("w", 0) > 100:
            widget.resize(rec["w"], rec["h"])
        widget.move(sg.x() + rec["x"], sg.y() + rec["y"])
        clamp_visible(widget)
        return True
    except Exception:
        return False
