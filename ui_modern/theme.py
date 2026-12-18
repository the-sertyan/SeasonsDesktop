"""Modern UI: сезонные палитры и общие стили. Classic UI эти настройки не использует."""
from PySide6.QtGui import QColor
from core import current_season

SEASON = {
    "winter": dict(name="Зима", emoji="❄", bg0="#050a16", bg1="#10264a", acc="#7cc7ff", acc2="#a78bfa", tag="Тихий снег и тёплый свет"),
    "spring": dict(name="Весна", emoji="🌸", bg0="#06130c", bg1="#123a26", acc="#5eea9a", acc2="#d9f56a", tag="Пробуждение и свежий воздух"),
    "summer": dict(name="Лето", emoji="☀", bg0="#150d04", bg1="#3d2a0c", acc="#ffc83d", acc2="#ff7a59", tag="Длинные дни и золотой час"),
    "autumn": dict(name="Осень", emoji="🍂", bg0="#140905", bg1="#3a1d0c", acc="#ff9248", acc2="#ff5c7a", tag="Листопад и уютные вечера"),
}
T = dict(SEASON["winter"])            # текущая палитра; обновляется apply()
TEXT, FONT = "#f4f6fb", "'Segoe UI Variable Display','Segoe UI',sans-serif"


def apply(cfg):
    T.clear()
    T.update(SEASON[current_season(cfg)])


def col(h, a=255):
    c = QColor(h)
    c.setAlpha(int(a))
    return c


def white(a):
    return QColor(255, 255, 255, int(a))


def lab_css(size=13, weight=500, color=TEXT, alpha=1.0):
    c = QColor(color)
    return (f"color:rgba({c.red()},{c.green()},{c.blue()},{alpha});font-size:{size}px;font-weight:{weight};"
            f"font-family:{FONT};background:transparent")


def qss():
    return f"""
#mSearch{{background:rgba(255,255,255,0.07);border:1px solid rgba(255,255,255,0.10);border-radius:19px;
  color:{TEXT};padding:0 16px;font-size:13px;font-family:{FONT};selection-background-color:{T['acc']}}}
#mSearch:focus{{border:1px solid {T['acc']};background:rgba(255,255,255,0.10)}}
#mScroll,#mScroll>QWidget>QWidget{{background:transparent;border:none}}
#mScroll QScrollBar:vertical{{background:transparent;width:10px;margin:4px 2px}}
#mScroll QScrollBar::handle:vertical{{background:rgba(255,255,255,0.18);border-radius:3px;min-height:36px}}
#mScroll QScrollBar::handle:vertical:hover{{background:rgba(255,255,255,0.32)}}
#mScroll QScrollBar::add-line,#mScroll QScrollBar::sub-line{{height:0}}
#mList{{background:transparent;border:none;outline:none}}
#mList QScrollBar:vertical{{background:transparent;width:10px;margin:4px 2px}}
#mList QScrollBar::handle:vertical{{background:rgba(255,255,255,0.18);border-radius:3px;min-height:36px}}
#mList QScrollBar::add-line,#mList QScrollBar::sub-line{{height:0}}
#mCombo{{background:rgba(255,255,255,0.07);border:1px solid rgba(255,255,255,0.10);border-radius:19px;color:{TEXT};
  padding:0 14px;font-size:13px;font-family:{FONT}}}
#mCombo::drop-down{{border:none;width:22px}}
#mCombo QAbstractItemView{{background:#10172a;color:{TEXT};border:1px solid rgba(255,255,255,0.12);selection-background-color:{T['acc']};
  selection-color:#0b1020;outline:none}}
#MShell QFrame#card{{background:rgba(255,255,255,0.055);border:1px solid rgba(255,255,255,0.10);border-radius:20px}}
#MShell QLabel#h2{{color:{TEXT};font-size:15px;font-weight:700;background:transparent}}
QToolTip{{background:#10172a;color:{TEXT};border:1px solid rgba(255,255,255,0.14);padding:5px 8px}}
"""


MENU_QSS = f"""
QMenu{{background:#0f1628;color:{TEXT};border:1px solid rgba(255,255,255,0.12);border-radius:10px;padding:6px;font-family:{FONT};font-size:13px}}
QMenu::item{{padding:8px 22px 8px 14px;border-radius:7px}}
QMenu::item:selected{{background:rgba(255,255,255,0.12)}}
QMenu::separator{{height:1px;background:rgba(255,255,255,0.10);margin:5px 8px}}
"""
