"""Контроллер пульта. НЕ дублирует логику: вызывает те же методы, что и кнопки в интерфейсе.
Все методы выполняются в GUI-потоке (через Bridge). Events публикует изменения в WebSocket-хаб."""
from PySide6.QtCore import QObject, QTimer, QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtMultimedia import QMediaPlayer
from core import THEMES, current_season

PLAYING = QMediaPlayer.PlaybackState.PlayingState
REPEAT = ["off", "all", "one"]
SEASONS = {"winter", "spring", "summer", "autumn", "auto"}
WIDGETS = {"clock": ("w_clock", "Часы / секундомер"), "weather": ("w_weather", "Погода"),
           "rates": ("w_rates", "Курсы валют"), "stocks": ("w_stocks", "Акции"),
           "sys": ("w_sys", "Системный монитор"), "net": ("w_net", "Сеть"), "time": ("w_time", "Учёт времени")}


class CtlError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg, self.code = msg, code


class Controller:
    def __init__(self, win):
        self.win, self.cfg = win, win.cfg

    # ---------- снимки ----------
    def td(self, i):
        pl = self.win.player
        t = pl.tracks[i]
        return {"id": i, "title": t["title"], "artist": t["artist"], "album": t["album"], "duration_ms": t["dur"],
                "fav": pl.is_fav(i), "cover": f"/api/cover/{i}?v={pl.covers.get(i, 0)}"}

    def _tid(self, d, key="track_id"):
        i = d.get(key)
        if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(self.win.player.tracks):
            raise CtlError(f"неверный {key}")
        return i

    def queue(self):
        pl = self.win.player
        nxt = [self.td(i) for i in pl.upcoming(30)]
        return {"current": self.td(pl.i) if pl.cur else None,
                "user": [self.td(i) for i in pl.queue if 0 <= i < len(pl.tracks)],
                "next": nxt, "shuffle": bool(self.cfg["shuffle"]),
                "wave": pl.wave.mode if pl.wave else None,
                "wave_label": pl.wave.label() if pl.wave else ""}

    def widgets(self):
        return [{"id": k, "name": n, "enabled": bool(self.cfg[key])} for k, (key, n) in WIDGETS.items()]

    def state(self):
        pl, cfg = self.win.player, self.cfg
        mp = pl.mp
        return {"track": self.td(pl.i) if pl.cur else None, "position_ms": mp.position(),
                "duration_ms": mp.duration() or (pl.cur["dur"] if pl.cur else 0),
                "playing": mp.playbackState() == PLAYING, "volume": cfg["volume"],
                "shuffle": bool(cfg["shuffle"]), "repeat": REPEAT[cfg["repeat"] % 3], "queue": self.queue(),
                "season": cfg["season"], "effective_season": current_season(cfg), "theme": cfg["theme"],
                "effects_paused": not cfg["effects"], "widgets": self.widgets()}

    def _idx(self, q="", fav=False, artist=None, album=None, album_artist=None, playlist=None):
        pl, q = self.win.player, (q or "").strip().lower()
        if playlist is not None:
            pos = {pl.tracks[i]["path"]: i for i in range(pl.lib_count)}
            idx = [pos[p] for p in self.win.db.pl_tracks(playlist) if p in pos]
        else:
            idx = list(range(pl.lib_count))
        out = []
        for i in idx:
            t = pl.tracks[i]
            if (fav and not pl.is_fav(i)) or (artist is not None and (t["artist"] or "") != artist):
                continue
            if album is not None and ((t["album"] or "") != album or (album_artist is not None and (t["artist"] or "") != album_artist)):
                continue
            if q and q not in (t["title"] + " " + t["artist"] + " " + t["album"]).lower():
                continue
            out.append(i)
        return out

    def library(self, kind):
        pl = self.win.player
        if kind == "lists":
            return [{"id": pid, "name": n, "count": len(self.win.db.pl_tracks(pid))} for pid, n in self.win.db.playlists()]
        grp = {}
        for i in range(pl.lib_count):
            t = pl.tracks[i]
            key = (t["artist"] or "Неизвестный исполнитель") if kind == "artists" else (t["album"] or "Без альбома", t["artist"] or "")
            grp.setdefault(key, []).append(i)
        if kind == "artists":
            return [{"name": k, "key": "" if k == "Неизвестный исполнитель" else k, "count": len(v), "cover": f"/api/cover/{v[0]}"}
                    for k, v in sorted(grp.items(), key=lambda kv: kv[0].lower())]
        return [{"name": k[0], "artist": k[1], "key": "" if k[0] == "Без альбома" else k[0], "count": len(v), "cover": f"/api/cover/{v[0]}"}
                for k, v in sorted(grp.items(), key=lambda kv: kv[0][0].lower())]

    def play_list(self, d):
        pl = self.win.player
        idx = self._idx(artist=d.get("artist"), album=d.get("album"), album_artist=d.get("album_artist"),
                        playlist=d.get("playlist"), q=d.get("q", ""), fav=bool(d.get("fav")))
        if not idx:
            raise CtlError("список пуст")
        tid = d.get("track_id")
        if tid is not None and tid not in idx:
            raise CtlError("track_id не из этого списка")
        if d.get("shuffle") is not None:
            pl.set_shuffle(bool(d["shuffle"]))
        pl.view = idx
        pl.start(tid)

    def wave(self, d):
        from my_wave import MODES
        if d.get("mode", "mix") not in MODES:
            raise CtlError("mode: " + "|".join(MODES))
        self.win.player.start_wave(d.get("mode", "mix"))

    def wave_exclude(self):
        pl = self.win.player
        if not pl.cur or not pl.cur["artist"]:
            raise CtlError("у трека нет исполнителя")
        pl.exclude_artist(pl.cur["artist"])
        pl.next()

    def sysvol(self, d=None):
        """Громкость Windows (нужна pycaw). Без неё — {available: false}."""
        try:
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            from comtypes import CLSCTX_ALL
            from ctypes import cast, POINTER
            dev = AudioUtilities.GetSpeakers()
            ep = getattr(dev, "EndpointVolume", None)
            if ep is None:
                ep = cast(dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))
            if d is not None:
                v = d.get("volume")
                if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= 100:
                    raise CtlError("volume: 0..100")
                ep.SetMasterVolumeLevelScalar(v / 100, None)
            return {"available": True, "volume": round(ep.GetMasterVolumeLevelScalar() * 100)}
        except CtlError:
            raise
        except Exception:
            return {"available": False, "volume": 0}

    def fav(self, d):
        i = self._tid(d)
        self.win.player.toggle_fav(i)
        return {"fav": self.win.player.is_fav(i)}

    def tracks(self, q="", limit=50, offset=0, fav=False, **flt):
        idx = self._idx(q, fav, **flt)
        return {"total": len(idx), "items": [self.td(i) for i in idx[offset: offset + limit]]}

    def cover(self, i, size=360):
        pl = self.win.player
        if not 0 <= i < len(pl.tracks):
            return None
        pm = pl.base_cover(i).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pm.save(buf, "JPEG", 85)
        return bytes(ba.data())

    # ---------- плеер ----------
    def play(self):
        if self.win.player.mp.playbackState() != PLAYING:
            self.win.player.toggle()

    def pause(self):
        if self.win.player.mp.playbackState() == PLAYING:
            self.win.player.mp.pause()

    def toggle(self):
        self.win.player.toggle()

    def next(self):
        self.win.player.next()

    def prev(self):
        self.win.player.prev()

    def play_track(self, d):
        self.win.player.play_index(self._tid(d))

    def seek(self, d):
        p, mp = d.get("position_ms"), self.win.player.mp
        if not isinstance(p, (int, float)) or isinstance(p, bool):
            raise CtlError("position_ms: число")
        mp.setPosition(max(0, min(int(p), mp.duration() or int(p))))

    def volume(self, d):
        v = d.get("volume")
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= 100:
            raise CtlError("volume: 0..100")
        self.win.bar.vol.setValue(int(v))              # тот же путь, что и ползунок в окне
        self.cfg.save()

    def shuffle(self, d):
        if not isinstance(d.get("enabled"), bool):
            raise CtlError("enabled: bool")
        self.win.player.set_shuffle(d["enabled"])

    def repeat(self, d):
        m = d.get("mode")
        if m not in REPEAT:
            raise CtlError('mode: "off"|"all"|"one"')
        self.cfg["repeat"] = REPEAT.index(m)
        self.cfg.save()
        self.win.player.modes.emit()

    # ---------- очередь ----------
    def q_play_next(self, d):
        self.win.player.play_next(self._tid(d))

    def q_add(self, d):
        self.win.player.add_queue(self._tid(d))

    def q_clear(self):
        self.win.player.set_queue([])

    def q_remove(self, d):
        pl, i = self.win.player, d.get("index")
        if not isinstance(i, int) or not 0 <= i < len(pl.queue):
            raise CtlError("index вне очереди")
        pl.set_queue([x for k, x in enumerate(pl.queue) if k != i])

    def q_reorder(self, d):
        pl, a, b = self.win.player, d.get("from_index"), d.get("to_index")
        n = len(pl.queue)
        if not all(isinstance(x, int) and 0 <= x < n for x in (a, b)):
            raise CtlError("from_index / to_index вне очереди")
        q = list(pl.queue)
        q.insert(b, q.pop(a))
        pl.set_queue(q)

    # ---------- виджеты, оформление ----------
    def widget_toggle(self, wid, d):
        if wid not in WIDGETS:
            raise CtlError("неизвестный виджет", 404)
        if not isinstance(d.get("enabled"), bool):
            raise CtlError("enabled: bool")
        self.cfg[WIDGETS[wid][0]] = d["enabled"]
        self.cfg.save()
        self.win.widgets.apply()
        self.win.sync()

    def season(self, d):
        if d.get("season") not in SEASONS:
            raise CtlError("season: winter|spring|summer|autumn|auto")
        self.cfg["season"] = d["season"]
        self.cfg.save()
        self.win.restyle()
        self.win.sync()

    def theme(self, d):
        if d.get("theme") not in set(THEMES.values()):
            raise CtlError("theme: seasonal|discord|spotify|light")
        self.cfg["theme"] = d["theme"]
        self.cfg.save()
        self.win.restyle()
        self.win.sync()

    def effects_pause(self, d):
        if not isinstance(d.get("paused"), bool):
            raise CtlError("paused: bool")
        self.cfg["effects"] = not d["paused"]
        self.cfg.save()
        self.win.sync()

    def tractor(self):
        self.win.call_tractor()


class Events(QObject):
    """Подписывается на сигналы приложения (UI, горячие клавиши, автопереход) и пишет в хаб."""
    def __init__(self, win, ctrl, hub):
        super().__init__()
        self.win, self.ctrl, self.hub, self.cfg = win, ctrl, hub, win.cfg
        pl = win.player
        pl.changed.connect(self.on_track)
        pl.meta.connect(lambda i: self.on_track() if i == pl.i else None)
        pl.mp.playbackStateChanged.connect(self.on_state)
        pl.mp.durationChanged.connect(lambda _: self.on_position())
        pl.volume_changed.connect(lambda v: self.hub.publish("volume_changed", {"volume": v}))
        pl.modes.connect(self.on_modes)
        for s in (pl.queue_changed, pl.changed, pl.loaded):
            s.connect(self.on_queue)
        self.last, self.last_modes = self.snap(), (bool(self.cfg["shuffle"]), self.cfg["repeat"])
        self.t1 = QTimer(self)                                    # позиция — раз в секунду, только если играет
        self.t1.timeout.connect(lambda: self.on_position() if pl.mp.playbackState() == PLAYING else None)
        self.t1.start(1000)
        self.t2 = QTimer(self)                                    # сезон/тема/виджеты/эффекты меняются из разных мест UI
        self.t2.timeout.connect(self.watch)
        self.t2.start(500)

    def on_track(self):
        if self.hub.conns:
            self.hub.publish("track_changed", {"track": self.ctrl.td(self.win.player.i) if self.win.player.cur else None,
                                               "position_ms": self.win.player.mp.position(),
                                               "duration_ms": self.win.player.mp.duration()})

    def on_state(self, s):
        self.hub.publish("play_state_changed", {"playing": s == PLAYING})

    def on_position(self):
        if self.hub.conns:
            mp = self.win.player.mp
            self.hub.publish("position_update", {"position_ms": mp.position(), "duration_ms": mp.duration()})

    def on_modes(self):
        cur = (bool(self.cfg["shuffle"]), self.cfg["repeat"])
        if cur[0] != self.last_modes[0]:
            self.hub.publish("shuffle_changed", {"enabled": cur[0]})
        if cur[1] != self.last_modes[1]:
            self.hub.publish("repeat_changed", {"mode": REPEAT[cur[1] % 3]})
        self.last_modes = cur

    def on_queue(self, *_):
        if self.hub.conns:
            self.hub.publish("queue_changed", self.ctrl.queue())

    def snap(self):
        c = self.cfg
        return {"season": (c["season"], current_season(c)), "theme": c["theme"], "paused": not c["effects"],
                "widgets": {k: bool(c[key]) for k, (key, _) in WIDGETS.items()}}

    def watch(self):
        cur, old = self.snap(), self.last
        self.last = cur
        if not self.hub.conns:
            return
        if cur["season"] != old["season"]:
            self.hub.publish("season_changed", {"season": cur["season"][0], "effective_season": cur["season"][1]})
        if cur["theme"] != old["theme"]:
            self.hub.publish("theme_changed", {"theme": cur["theme"]})
        if cur["paused"] != old["paused"]:
            self.hub.publish("effects_paused", {"paused": cur["paused"]})
        for k, v in cur["widgets"].items():
            if v != old["widgets"][k]:
                self.hub.publish("widget_toggled", {"id": k, "enabled": v})
