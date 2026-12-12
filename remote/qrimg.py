"""QR-код как QPixmap (чистая матрица из `qrcode`, без Pillow)."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QPainter, QColor


def qr_pixmap(text, size=240):
    try:
        import qrcode
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0, box_size=1)
        qr.add_data(text)
        qr.make(fit=True)
        m = qr.get_matrix()
    except Exception:
        return None
    n, border = len(m), 3
    k = max(1, size // (n + 2 * border))                    # целый масштаб — чёткие модули
    side = k * (n + 2 * border)
    pm = QPixmap(side, side)
    pm.fill(QColor("white"))
    p = QPainter(pm)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("black"))
    for r, row in enumerate(m):
        for c, v in enumerate(row):
            if v:
                p.drawRect((c + border) * k, (r + border) * k, k, k)
    p.end()
    return pm
