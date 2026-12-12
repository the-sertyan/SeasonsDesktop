"""Сезонный скринсейвер: включается после простоя (GetLastInputInfo), любой ввод плавно его закрывает."""
import random
from PySide6.QtCore import QObject, QTimer, QVariantAnimation
from PySide6.QtGui import QGuiApplication
from core import SEASONS, current_season, fullscreen_app_active
from overlay import Overlay
from winutil import idle_seconds, last_input_tick, tick_now, is_locked, system_saver_running


class SaverManager(QObject):
    def __init__(self, win):
        super().__init__()
        self.win, self.cfg = win, win.cfg
        self.wins, self.active, self.test, self.t0, self.anim = [], False, False, 0, None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.watch = QTimer(self)
        self.watch.timeout.connect(self.check_input)

    def tick(self):
        if self.active or not self.cfg["saver"]:
            return
        if idle_seconds() < self.cfg["saver_min"] * 60:
            return
        # не конфликтуем с блокировкой экрана, системным скринсейвером, играми и видео
        if is_locked() or system_saver_running() or fullscreen_app_active() or self.win.watcher.name:
            return
        self.start()

    def pick_season(self):
        m = self.cfg["saver_mode"]
        if m == "random":
            return random.choice(list(SEASONS))
        if m == "selected":
            return self.cfg["saver_season"]
        return current_season(self.cfg)

    def start(self, test=False):
        if self.active:
            return
        season, dim = self.pick_season(), self.cfg["saver_dim"]
        self.wins = [Overlay(self.cfg, s, saver=True, season=season, dim=dim) for s in QGuiApplication.screens()]
        for o in self.win.overlays:
            o.suspend = True
        for w in self.wins:
            w.setWindowOpacity(0.0)
            w.showFullScreen()
        self.fade(0.0, 1.0)
        self.active, self.test, self.t0 = True, test, tick_now()
        self.watch.start(150)

    def fade(self, a, b, done=None):
        if self.anim:
            self.anim.stop()
        an = QVariantAnimation(self)
        an.setDuration(500)
        an.setStartValue(a)
        an.setEndValue(b)
        an.valueChanged.connect(lambda v: [w.setWindowOpacity(float(v)) for w in self.wins])
        if done:
            an.finished.connect(done)
        an.start()
        self.anim = an

    def check_input(self):
        grace = 1500 if self.test else 600
        if is_locked() or system_saver_running():
            return self.stop(fast=True)
        delta = (last_input_tick() - self.t0) & 0xFFFFFFFF      # ввод после запуска скринсейвера?
        if grace < delta < 0x7FFFFFFF:
            self.stop()

    def stop(self, fast=False):
        if not self.active:
            return
        self.active = False
        self.watch.stop()
        wins = self.wins
        for o in self.win.overlays:
            o.suspend = False

        def close():
            for w in wins:
                w.timer.stop()
                w.close()
                w.deleteLater()
        if fast:
            self.wins = []
            close()
        else:
            self.fade(1.0, 0.0, lambda: (close(), setattr(self, "wins", [])))
