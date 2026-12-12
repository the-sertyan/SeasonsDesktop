"""Создаёт icon.ico для exe (запускается из build.bat)."""
from PySide6.QtWidgets import QApplication
from icons import app_pixmap

app = QApplication([])
app_pixmap(256).save("icon.ico")
