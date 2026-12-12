"""Глобальные горячие клавиши с динамическим назначением + медиа-клавиши."""
import sys
from PySide6.QtCore import QAbstractNativeEventFilter
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication

NOREPEAT = 0x4000
DEFAULT_KEYS = {"toggle": "Ctrl+Alt+Space", "next": "Ctrl+Alt+Right", "prev": "Ctrl+Alt+Left",
                "vol_up": "Ctrl+Alt+Up", "vol_down": "Ctrl+Alt+Down", "mute": "Ctrl+Alt+U",
                "shuffle": "Ctrl+Alt+S", "repeat": "Ctrl+Alt+R", "mini": "Ctrl+Alt+M",
                "tractor": "Ctrl+Alt+T", "stopwatch": ""}
ACTION_NAMES = {"toggle": "Играть / пауза", "next": "Следующий трек", "prev": "Предыдущий трек",
                "vol_up": "Громкость +", "vol_down": "Громкость −", "mute": "Без звука",
                "shuffle": "Перемешивание", "repeat": "Повтор", "mini": "Мини-плеер",
                "tractor": "Вызвать трактор", "stopwatch": "Секундомер: старт / пауза"}
MEDIA = {"media_next": (0xB0, "next"), "media_prev": (0xB1, "prev"), "media_toggle": (0xB3, "toggle")}
_SPECIAL = {0x20: 0x20, 0x01000012: 0x25, 0x01000013: 0x26, 0x01000014: 0x27, 0x01000015: 0x28,
            0x01000010: 0x24, 0x01000011: 0x23, 0x01000016: 0x21, 0x01000017: 0x22,
            0x01000006: 0x2D, 0x01000007: 0x2E, 0x01000003: 0x08, 0x01000004: 0x0D, 0x01000001: 0x09,
            0x2C: 0xBC, 0x2E: 0xBE, 0x2D: 0xBD, 0x3D: 0xBB, 0x3B: 0xBA, 0x2F: 0xBF, 0x60: 0xC0,
            0x5B: 0xDB, 0x5C: 0xDC, 0x5D: 0xDD, 0x27: 0xDE}


def parse_combo(text):
    """'Ctrl+Alt+Right' -> (модификаторы Win32, виртуальная клавиша) или None."""
    ks = QKeySequence(text or "")
    if ks.count() != 1:
        return None
    try:
        v = int(ks[0].toCombined())
    except Exception:
        v = int(ks[0])
    mods = (2 if v & 0x04000000 else 0) | (1 if v & 0x08000000 else 0) | \
           (4 if v & 0x02000000 else 0) | (8 if v & 0x10000000 else 0)
    key = v & 0x01FFFFFF
    if 0x30 <= key <= 0x39 or 0x41 <= key <= 0x5A:
        vk = key
    elif 0x01000030 <= key <= 0x01000047:                   # F1..F24
        vk = 0x70 + key - 0x01000030
    else:
        vk = _SPECIAL.get(key)
    return (mods, vk) if vk else None


class Hotkeys(QAbstractNativeEventFilter):
    def __init__(self, actions, cfg):
        super().__init__()
        self.actions, self.cfg, self.ids, self.results = actions, cfg, {}, {}
        if sys.platform == "win32":
            QApplication.instance().installNativeEventFilter(self)

    def keymap(self):
        return {**DEFAULT_KEYS, **self.cfg["hotkey_map"]}

    def reload(self):
        """Перерегистрирует хоткеи по настройкам. Возвращает {действие: удалось_ли}."""
        self.results = {}
        if sys.platform != "win32":
            return self.results
        import ctypes
        u = ctypes.windll.user32
        for hid in self.ids:
            u.UnregisterHotKey(None, hid)
        self.ids.clear()
        if not self.cfg["hotkeys"]:
            return self.results
        n = 0x5E00
        for name, text in self.keymap().items():
            c = parse_combo(text)
            if not c:
                continue
            n += 1
            ok = bool(u.RegisterHotKey(None, n, c[0] | NOREPEAT, c[1]))
            self.results[name] = ok
            if ok:
                self.ids[n] = name
        for _, (vk, name) in MEDIA.items():
            n += 1
            if u.RegisterHotKey(None, n, NOREPEAT, vk):
                self.ids[n] = name
        return self.results

    def set_enabled(self, on):
        self.reload()

    def nativeEventFilter(self, event_type, message):
        try:
            if bytes(event_type) == b"windows_generic_MSG":
                from ctypes import wintypes
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == 0x0312 and msg.wParam in self.ids:
                    fn = self.actions.get(self.ids[msg.wParam])
                    if fn:
                        fn()
                    return True, 0
        except Exception:
            pass
        return False, 0
