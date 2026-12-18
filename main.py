import os, sys, tempfile

if "--selftest-remote" in sys.argv:                    # проверка пульта в собранном exe (без запуска GUI)
    from remote.selftest import run as _selftest
    sys.exit(_selftest())

from PySide6.QtCore import QLockFile
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
from core import Config
from icons import app_icon
from overlay import Overlay
from window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    lock = QLockFile(os.path.join(tempfile.gettempdir(), "seasons_desktop.lock"))
    if not lock.tryLock(100):                   # уже запущено
        return 0
    cfg = Config()
    icon = app_icon()
    app.setWindowIcon(icon)
    splash = None
    if cfg["ui_mode"] == "modern" and "--minimized" not in sys.argv:
        from ui_modern.splash import ModernSplash
        splash = ModernSplash(cfg, total=9)
        splash.show()
        splash.step("Загрузка настроек…")
    overlays = [Overlay(cfg, s) for s in app.screens()]
    win = MainWindow(cfg, progress=splash.step if splash else None)
    win.overlays = overlays
    win.setWindowIcon(icon)
    for o in overlays:
        o.show()

    tray = QSystemTrayIcon(icon, app)
    menu = QMenu()
    pl = win.player

    def act(text, fn, checkable=False, checked=False):
        a = QAction(text, menu)
        if checkable:
            a.setCheckable(True)
            a.setChecked(checked)
            a.toggled.connect(fn)
        else:
            a.triggered.connect(lambda: fn())
        menu.addAction(a)
        return a

    def show():
        win.present()

    def fx(on):
        cfg["effects"] = on
        cfg.save()
        win.sync()

    def quit_():
        win.quitting = True
        cfg.save()
        win.shutdown()
        win.mini.close()
        app.quit()

    act("Открыть Seasons", show)
    menu.addSeparator()
    act("⏯  Играть / пауза", pl.toggle)
    act("⏮  Предыдущий", pl.prev)
    act("⏭  Следующий", pl.next)
    act("Мини-плеер", win.mini.toggle)
    menu.addSeparator()
    a_fx = act("Эффекты на рабочем столе", fx, True, cfg["effects"])

    def edit_mode(on):
        cfg["w_edit"] = on
        cfg.save()
        win.widgets.apply()
        win.sync()
    act("Режим перемещения виджетов", edit_mode, True, cfg["w_edit"])
    act("Скринсейвер: проверить", lambda: win.saver.start(test=True))
    act("🚜  Вызвать трактор", win.call_tractor)
    menu.addSeparator()
    act("Выход", quit_)
    tray.setContextMenu(menu)
    tray.setToolTip("Seasons Desktop")
    tray.activated.connect(
        lambda r: show() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()
    win.toast.connect(lambda t, msg: tray.showMessage(t, msg, QSystemTrayIcon.MessageIcon.Information, 6000))
    win.home.ctrl["effects"].toggled.connect(a_fx.setChecked)
    win.seasons.ctrl["effects"].toggled.connect(a_fx.setChecked)

    if "--minimized" not in sys.argv:
        show()
    if splash:
        splash.step("Готово")
        splash.finish()                                  # закрывается сразу, как только окно готово
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
