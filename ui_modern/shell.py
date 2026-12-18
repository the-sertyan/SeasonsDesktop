"""Modern UI: оболочка (боковая навигация, страницы, нижний плеер, сезонный фон).
Использует те же сервисы окна (player, weather, lib, watcher, discord, db, widgets…), собственных копий не создаёт."""
from PySide6.QtCore import Qt, QRectF, QPointF, QEasingCurve
from PySide6.QtGui import QPainter, QColor, QLinearGradient, QRadialGradient
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout
from core import current_season
from version import VERSION
from ui_modern import theme
from ui_modern.theme import T, SEASON, col, white
from ui_modern.widgets import FadeStack, NavItem, MToggle, Particles, anim, label
from ui_modern.player import MPlayerBar, ModernFullPlayer

PAGES = [("home", "🏠", "Главная"), ("music", "🎵", "Музыка"), ("seasons", "🌍", "Сезоны"), ("games", "🎮", "Игры"), ("settings", "⚙", "Настройки")]


def mix(a, b, k):
    a, b = QColor(a), QColor(b)
    return QColor(int(a.red() + (b.red() - a.red()) * k), int(a.green() + (b.green() - a.green()) * k), int(a.blue() + (b.blue() - a.blue()) * k))


class ModernShell(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("MShell")
        self.win, self.cfg = win, win.cfg
        theme.apply(self.cfg)
        self.setStyleSheet(theme.qss())
        self.old = dict(T)
        self.k = 1.0
        self.bg_anim = anim(self, 700, QEasingCurve.Type.InOutCubic)
        self.bg_anim.valueChanged.connect(lambda v: (setattr(self, "k", float(v)), self.update()))
        self.pages = {}
        self.compact = False
        self.season = current_season(self.cfg)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.rail = QWidget()
        self.rail.setFixedWidth(232)
        rl = QVBoxLayout(self.rail)
        rl.setContentsMargins(18, 26, 14, 18)
        rl.setSpacing(4)
        self.logo = label("❄  Seasons", 21, 800)
        rl.addWidget(self.logo)
        rl.addSpacing(18)
        self.nav = {}
        for key, icon, text in PAGES:
            it = NavItem(icon, text)
            it.clicked.connect(lambda _, k=key: self.show_page(k))
            self.nav[key] = it
            rl.addWidget(it)
        rl.addStretch()
        self.chip = label("", 12, 600, .75, wrap=True)
        self.ver = label(f"v{VERSION}", 11, 500, .35)
        rl.addWidget(self.chip)
        rl.addWidget(self.ver)
        root.addWidget(self.rail)

        right = QVBoxLayout()
        right.setSpacing(0)
        self.stack = FadeStack()
        right.addWidget(self.stack, 1)
        self.bar = None
        self.right = right
        root.addLayout(right, 1)
        self.mfull = ModernFullPlayer(win)
        win.mfull = self.mfull
        self.bar = MPlayerBar(win)
        right.addWidget(self.bar)
        self.current = None
        self.refresh_chip()

    # ---------- страницы (создаются при первом открытии) ----------
    def page(self, key):
        if key not in self.pages:
            from ui_modern.pages import ModernHome, ModernMusic, ModernSeasons, ModernGames
            from ui_modern.settings import ModernSettings
            w = {"home": ModernHome, "music": ModernMusic, "seasons": ModernSeasons, "games": ModernGames, "settings": ModernSettings}[key](self.win)
            self.pages[key] = w
            self.stack.addWidget(w)
            if key == "settings":
                w.attach()
        return self.pages[key]

    def show_page(self, key):
        w = self.page(key)
        for k, it in self.nav.items():
            it.setChecked(k == key)
        self.stack.go(self.stack.indexOf(w), animate=self.current is not None and self.isVisible())
        self.current = key
        if key == "settings":
            w.attach()
            w.sync()
        elif key == "seasons":
            w.sync()

    def open_full(self):
        self.mfull.open()

    def focus_search(self):
        self.show_page("music")
        self.pages["music"].search.setFocus()

    # ---------- переключение Classic <-> Modern ----------
    def attach(self):
        """Modern включается: показываем текущую (или главную) страницу."""
        theme.apply(self.cfg)
        self.restyle(animate=False)
        self.show_page(self.current or "home")
        if "settings" in self.pages:
            self.pages["settings"].attach()
        self.bar.refresh()

    def detach(self):
        """Modern выключается: общая страница настроек возвращается в Classic, анимации и таймеры останавливаются."""
        if "settings" in self.pages:
            self.pages["settings"].detach()
        self.mfull.hide()

    # ---------- сезон и палитра ----------
    def refresh_chip(self):
        d = SEASON[current_season(self.cfg)]
        self.chip.setText(f"{d['emoji']}  {d['name']}\n{d['tag']}")

    def restyle(self, animate=True):
        s = current_season(self.cfg)
        if animate and s != self.season:
            self.old = dict(T)
            theme.apply(self.cfg)
            self.bg_anim.stop()
            self.bg_anim.setStartValue(0.0)
            self.bg_anim.setEndValue(1.0)
            self.bg_anim.start()
        else:
            self.old = dict(T)
            theme.apply(self.cfg)
            self.k = 1.0
        self.season = s
        self.setStyleSheet(theme.qss())
        self.refresh_chip()
        if "home" in self.pages:
            self.pages["home"].on_season()
        for p in self.pages.values():
            p.update()
        self.update()

    def sync(self):
        if "seasons" in self.pages:
            self.pages["seasons"].sync()
        if "settings" in self.pages:
            self.pages["settings"].sync()

    # ---------- адаптивность и фон ----------
    def resizeEvent(self, e):
        super().resizeEvent(e)
        compact = self.width() < 1000
        if compact != self.compact:
            self.compact = compact
            self.rail.setFixedWidth(78 if compact else 232)
            for it in self.nav.values():
                it.compact = compact
                it.update()
            self.logo.setText("❄" if compact else "❄  Seasons")
            self.chip.setVisible(not compact)
            self.ver.setVisible(not compact)

    def paintEvent(self, _):
        p = QPainter(self)
        r = self.rect()
        k = self.k
        bg0, bg1 = mix(self.old["bg0"], T["bg0"], k), mix(self.old["bg1"], T["bg1"], k)
        g = QLinearGradient(0, 0, r.width() * .6, r.height())
        g.setColorAt(0, bg1)
        g.setColorAt(.5, bg0)
        g.setColorAt(1, bg0.darker(125))
        p.fillRect(r, g)
        for cx, cy, c, a in ((r.width() * .86, r.height() * .06, mix(self.old["acc"], T["acc"], k), 70),
                             (r.width() * .08, r.height() * .94, mix(self.old["acc2"], T["acc2"], k), 50)):
            rg = QRadialGradient(QPointF(cx, cy), max(r.width(), r.height()) * .55)
            c.setAlpha(a)
            rg.setColorAt(0, c)
            c.setAlpha(0)
            rg.setColorAt(1, c)
            p.fillRect(r, rg)
        p.fillRect(QRectF(0, 0, self.rail.width(), r.height()), QColor(0, 0, 0, 55))      # боковая панель чуть темнее
