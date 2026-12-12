"""Раздел настроек «Телефон»: тумблер, интерфейс, порт, QR, устройства, проверка доступности."""
import time
from PySide6.QtCore import Qt, QObject, QTimer
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (QWidget, QLabel, QHBoxLayout, QVBoxLayout, QComboBox, QLineEdit, QFrame)
from controls import Switch
from widgets import tool
from .netutil import list_ipv4
from .qrimg import qr_pixmap


def ago(ts):
    d = int(time.time() - ts)
    return "только что" if d < 60 else f"{d // 60} мин назад" if d < 3600 else \
        f"{d // 3600} ч назад" if d < 86400 else time.strftime("%d.%m %H:%M", time.localtime(ts))


class PhonePanel(QObject):
    def __init__(self, page, win):
        super().__init__()
        self.page, self.win, self.rs, self._sync = page, win, win.remote, False
        rs = self.rs
        l = page.card("Управление с телефона")
        self.sw = Switch(rs.enabled)
        self.sw.toggled.connect(self.on_toggle)
        page.row(l, "Разрешить управление с телефона",
                 "Запускает локальный сервер: пульт открывается в браузере телефона по той же Wi-Fi. "
                 "По умолчанию выключено; всё остаётся внутри вашей сети", self.sw)
        self.status = QLabel("")
        self.status.setObjectName("rd")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        l.addWidget(self.status)
        self.iface = QComboBox()
        self.fill_ifaces()
        self.iface.currentIndexChanged.connect(self.on_iface)
        page.row(l, "Сетевой интерфейс", "Сервер слушает только его (не 0.0.0.0)", self.iface)
        self.port = QLineEdit(str(rs.saved_port))
        self.port.setValidator(QIntValidator(1024, 65535))
        self.port.setFixedWidth(90)
        ok = tool("Применить", "ghost")
        ok.clicked.connect(self.on_port)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.port)
        h.addWidget(ok)
        page.row(l, "Порт", "По умолчанию 8000. Если занят — подбирается следующий свободный", w)

        l2 = page.card("Сопряжение")
        self.qr = QLabel("")
        self.qr.setFixedSize(270, 270)
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setStyleSheet("background:white;border-radius:16px;color:#333;padding:6px")
        row = QHBoxLayout()
        row.addWidget(self.qr)
        col = QVBoxLayout()
        self.cd = QLabel("")
        self.cd.setObjectName("rt")
        self.cd.setWordWrap(True)
        self.link = QLabel("")
        self.link.setObjectName("rd")
        self.link.setWordWrap(True)
        self.link.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        b1, b2 = tool("Обновить QR", "primary"), tool("Проверить доступность", "ghost")
        b1.clicked.connect(rs.refresh_qr)
        b2.clicked.connect(rs.check)
        self.checkres = QLabel("")
        self.checkres.setObjectName("rd")
        self.checkres.setWordWrap(True)
        col.addWidget(self.cd)
        col.addWidget(self.link)
        col.addSpacing(6)
        col.addWidget(b1, 0, Qt.AlignmentFlag.AlignLeft)
        col.addWidget(b2, 0, Qt.AlignmentFlag.AlignLeft)
        col.addWidget(self.checkres)
        col.addStretch()
        row.addLayout(col, 1)
        l2.addLayout(row)
        hint = QLabel("Телефон должен быть в той же Wi-Fi. Если не подключается — проверьте, что сеть в Windows "
                      "отмечена как «Частная» и брандмауэр разрешает Seasons Desktop (Параметры → Безопасность → "
                      "Брандмауэр → Разрешить работу с приложением). Правила автоматически не добавляются — "
                      "для этого нужны права администратора.")
        hint.setObjectName("rd")
        hint.setWordWrap(True)
        l2.addSpacing(8)
        l2.addWidget(hint)

        l3 = page.card("Подключённые устройства")
        self.devbox = QVBoxLayout()
        self.devbox.setSpacing(0)
        l3.addLayout(self.devbox)
        ba = tool("Отключить все", "ghost")
        ba.clicked.connect(rs.revoke_all)
        l3.addSpacing(6)
        l3.addWidget(ba, 0, Qt.AlignmentFlag.AlignLeft)

        rs.changed.connect(self.refresh)
        rs.checked.connect(self.checkres.setText)
        self.t = QTimer(self)
        self.t.timeout.connect(self.tick)
        self.t.start(1000)
        self.refresh()

    def fill_ifaces(self):
        self.iface.blockSignals(True)
        self.iface.clear()
        ifs = list_ipv4()
        for ip, name in ifs:
            self.iface.addItem(f"{ip} — {name}", ip)
        if not ifs:
            self.iface.addItem("нет активного LAN-интерфейса", "")
        cur = self.rs.ip if self.rs.running else self.rs.iface
        i = self.iface.findData(cur)
        self.iface.setCurrentIndex(max(i, 0))
        self.iface.blockSignals(False)

    def on_toggle(self, on):
        if not self._sync:
            self.rs.set_enabled(on)

    def on_iface(self, _):
        ip = self.iface.currentData()
        if ip:
            self.rs.set_iface(ip)

    def on_port(self):
        t = self.port.text()
        if t.isdigit() and 1024 <= int(t) <= 65535:
            self.rs.set_port(int(t))

    def tick(self):
        if self.page.isVisible():
            self.update_countdown()

    def update_countdown(self):
        rs = self.rs
        if not (rs.enabled and rs.running and not rs.no_lan):
            self.cd.setText("")
            return
        left = rs.pairing.remaining()
        self.cd.setText(f"Отсканируйте камерой телефона · токен действует ещё {left // 60}:{left % 60:02d}"
                        if left else "Токен истёк — нажмите «Обновить QR»")

    def refresh(self):
        rs = self.rs
        self._sync = True
        self.sw.setChecked(rs.enabled)
        self._sync = False
        if not rs.enabled:
            st = "Выключено. Сервер не запущен."
        elif rs.error:
            st = "⚠ " + rs.error
        elif rs.no_lan:
            st = "⚠ Нет активного LAN-интерфейса — подключитесь к Wi-Fi. QR не создаётся."
        elif rs.running:
            st = f"● Работает: {rs.url()}   ·   устройств онлайн: {sum(1 for d in rs.devices() if d['online'])}"
        else:
            st = "Запуск…"
        self.status.setText(st)
        pu = rs.pair_url() if rs.running else ""
        pm = qr_pixmap(pu, 250) if pu else None
        if pm:
            self.qr.setPixmap(pm)
        else:
            self.qr.setPixmap(QPixmap_empty())
            self.qr.setText("QR появится после\nвключения" if not pu else "QR недоступен\n(нет модуля qrcode)")
        self.link.setText(("Если QR не читается, откройте на телефоне:\n" + pu) if pu else "")
        self.update_countdown()
        while self.devbox.count():
            it = self.devbox.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        devs = rs.devices()
        if not devs:
            e = QLabel("Пока нет сопряжённых устройств")
            e.setObjectName("rd")
            self.devbox.addWidget(e)
        for d in devs:
            w = QFrame()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 6, 0, 6)
            v = QVBoxLayout()
            v.setSpacing(1)
            t = QLabel(("🟢 " if d["online"] else "⚪ ") + d["name"])
            t.setObjectName("rt")
            s = QLabel(f"{d['ip']} · подключалось {ago(d['last_seen'])}")
            s.setObjectName("rd")
            v.addWidget(t)
            v.addWidget(s)
            b = tool("Отключить", "ghost")
            b.clicked.connect(lambda _, i=d["id"]: rs.revoke(i))
            h.addLayout(v, 1)
            h.addWidget(b)
            self.devbox.addWidget(w)


def QPixmap_empty():
    from PySide6.QtGui import QPixmap
    return QPixmap()
