from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPixmap, QIcon, QColor, QPen, QLinearGradient, QBrush


def app_pixmap(size=64):
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 64, size / 64)
    g = QLinearGradient(0, 0, 64, 64)
    g.setColorAt(0, QColor("#6d7bff"))
    g.setColorAt(1, QColor("#35c6a5"))
    p.setBrush(QBrush(g))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(2, 2, 60, 60, 18, 18)
    p.setPen(QPen(QColor("white"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for a in (0, 60, 120):
        p.save()
        p.translate(32, 32)
        p.rotate(a)
        p.drawLine(-19, 0, 19, 0)
        p.restore()
    p.end()
    return pm


def app_icon():
    return QIcon(app_pixmap(64))
