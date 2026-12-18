"""Modern UI: настройки. Содержимое — те же вкладки и карточки, что в Classic (общий SettingsPage),
вокруг них новая боковая навигация по категориям, поиск и блок выбора оформления."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter, QLinearGradient, QPen, QFont
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QScrollArea, QFrame
from ui_modern.theme import T, SEASON, white, col, lab_css
from ui_modern.widgets import Glass, NavItem, label

ICONS = ["🎛", "❄", "🎵", "⌨", "🧩", "🎮", "💬", "💡", "📱", "⚙"]


class ModeCard(Glass):
    picked = Signal(str)

    def __init__(self, mode, title, desc):
        super().__init__(radius=20, pad=8)
        self.mode, self.sel = mode, False
        v = QVBoxLayout(self)
        v.setSpacing(2)
        v.addWidget(label(title, 16, 800))
        v.addWidget(label(desc, 12, 500, .6, wrap=True))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_selected(self, on):
        self.sel, self.accent = on, on
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(self.mode)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.sel:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = self.body()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col(T["acc"]))
            p.drawRoundedRect(r.right() - 84, r.top() + 12, 70, 22, 11, 11)
            p.setPen(col("#0a1020"))
            f = QFont(self.font())
            f.setPixelSize(11)
            f.setBold(True)
            p.setFont(f)
            p.drawText(r.right() - 84, r.top() + 12, 70, 22, int(Qt.AlignmentFlag.AlignCenter), "✓ ВКЛЮЧЁН")


class ModernSettings(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.s, self.attached = win, win.settings, False
        h = QHBoxLayout(self)
        h.setContentsMargins(36, 30, 36, 8)
        h.setSpacing(22)
        side = QVBoxLayout()
        side.setSpacing(6)
        side.addWidget(label("Настройки", 30, 800))
        self.search = QLineEdit()
        self.search.setObjectName("mSearch")
        self.search.setPlaceholderText("🔍  Найти настройку")
        self.search.setFixedHeight(38)
        self.search.textChanged.connect(self.on_search)
        side.addWidget(self.search)
        side.addSpacing(8)
        self.nav = []
        for i, name in enumerate(self.s.TABS):
            it = NavItem(ICONS[i % len(ICONS)], name)
            it.setFixedHeight(42)
            it.clicked.connect(lambda _, i=i: self.go(i))
            self.nav.append(it)
            side.addWidget(it)
        side.addStretch()
        sw = self.sidebar = QWidget()
        sw.setFixedWidth(220)
        sw.setLayout(side)
        self.title = side.itemAt(0).widget()
        h.addWidget(sw)
        right = QVBoxLayout()
        right.setSpacing(14)
        mode = QHBoxLayout()
        mode.setSpacing(14)
        self.modes = {}
        for m, t, d in (("classic", "Classic", "Привычный интерфейс: боковое меню, карточки и нижняя панель плеера."),
                        ("modern", "Modern", "Новое оформление: стекло, сезонные градиенты, плавные анимации и полноэкранный плеер с размытым фоном.")):
            c = ModeCard(m, t, d)
            c.picked.connect(win.apply_ui_mode)
            self.modes[m] = c
            mode.addWidget(c, 1)
        right.addWidget(label("Оформление интерфейса", 13, 700, .6))
        right.addLayout(mode)
        self.noresult = label("Ничего не найдено", 14, 600, .6)
        self.noresult.hide()
        right.addWidget(self.noresult)
        self.holder = QVBoxLayout()
        self.holder.setContentsMargins(0, 0, 0, 0)
        right.addLayout(self.holder, 1)
        h.addLayout(right, 1)
        self.sync()

    # ---- подключение общей страницы настроек (она одна, переезжает между Classic и Modern) ----
    def attach(self):
        if self.attached:
            return
        s, st = self.s, self.win.pages
        self._idx = st.indexOf(s)
        st.removeWidget(s)
        self.holder.addWidget(s)
        s.show()
        self._margins = s.v.contentsMargins()
        s.v.setContentsMargins(0, 0, 0, 0)
        s.v.itemAt(0).widget().hide()                      # заголовок «Настройки» и чипы вкладок заменены боковой навигацией
        for b in s.tabgrp.buttons():
            b.hide()
        self.attached = True
        self.go(s.stack.currentIndex())

    def detach(self):
        if not self.attached:
            return
        s, st = self.s, self.win.pages
        self.search.clear()
        self.holder.removeWidget(s)
        s.v.setContentsMargins(self._margins)
        s.v.itemAt(0).widget().show()
        for b in s.tabgrp.buttons():
            b.show()
        st.insertWidget(self._idx, s)
        self.attached = False

    def go(self, i):
        self.s.switch_tab(i)
        self.s.tabgrp.buttons()[i].setChecked(True)
        for k, it in enumerate(self.nav):
            it.setChecked(k == i)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        compact = self.width() < 860                       # узкое окно: боковая навигация сворачивается до иконок
        if getattr(self, "_compact", None) != compact:
            self._compact = compact
            self.sidebar.setFixedWidth(64 if compact else 220)
            for it in self.nav:
                it.compact = compact
                it.update()
            self.title.setVisible(not compact)
            self.search.setVisible(not compact)

    def sync(self):
        for m, c in self.modes.items():
            c.set_selected(m == self.win.cfg["ui_mode"])

    # ---- поиск ----
    def on_search(self, text):
        q, rows = text.strip().lower(), getattr(self.s, "_rows", [])
        per, cards = {}, {}
        for w, title, desc, tab in rows:
            ok = not q or q in (title + " " + desc).lower()
            w.setVisible(ok)
            card = w.parentWidget()
            cards[card] = cards.get(card, False) or ok
            per[tab] = per.get(tab, 0) + (1 if ok else 0)
        for card, ok in cards.items():
            if card is not None:
                card.setVisible(ok)
        for k, it in enumerate(self.nav):
            it.setVisible(not q or per.get(k, 0) > 0)
        if q:
            first = next((k for k in sorted(per) if per[k] > 0), None)
            cur = self.s.stack.currentIndex()
            if first is not None and per.get(cur, 0) == 0:
                self.go(first)
            self.noresult.setVisible(first is None)
        else:
            self.noresult.hide()
