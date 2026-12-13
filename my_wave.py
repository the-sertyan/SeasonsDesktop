"""«Моя волна»: бесконечная подборка из вашей библиотеки, которая подстраивается под ваши действия.
Что любите (избранное, частые прослушивания) звучит чаще; что пропускаете — реже; исполнители не идут подряд.
Режимы по времени суток и погоде опираются на «энергичность» треков (анализ звука) и на то, когда вы их обычно слушаете."""
import math, random, time

MODES = {"mix": "Микс", "fav": "Любимое", "new": "Открытия", "auto": "По времени суток",
         "morning": "Утро", "work": "Работа", "evening": "Вечер", "weather": "Как за окном"}
# режим → (целевая энергичность 0..1, разброс, индекс времени суток из player.daypart)
MOODS = {"morning": (0.68, 0.30, 0), "work": (0.45, 0.20, 1), "evening": (0.30, 0.30, 2)}


def weather_target(w):
    """Погода (open-meteo) → (энергичность, подпись)."""
    if not w or "code" not in w:
        return 0.5, "погода неизвестна"
    c, day = w["code"], w.get("day", True)
    if 51 <= c <= 67 or 80 <= c <= 82:
        return 0.28, "дождь"
    if 71 <= c <= 77 or c in (85, 86):
        return 0.35, "снег"
    if c >= 95:
        return 0.55, "гроза"
    if c in (45, 48):
        return 0.30, "туман"
    if c in (0, 1):
        return (0.70, "ясно") if day else (0.35, "ясная ночь")
    return 0.48, "облачно"


class Wave:
    def __init__(self, pl, mode="mix"):
        self.pl, self.mode = pl, mode if mode in MODES else "mix"
        self.bad, self.good = {}, {}                     # настрой по исполнителям в этой сессии

    def resolved(self):
        """Реальный режим: «по времени суток» выбирает утро/работу/вечер по часу."""
        if self.mode != "auto":
            return self.mode
        h = time.localtime().tm_hour
        return "morning" if 5 <= h < 11 else "work" if 11 <= h < 18 else "evening"

    def label(self):
        m = self.resolved()
        extra = f" ({MODES[m]})" if self.mode == "auto" else ""
        if m == "weather":
            extra = f" ({weather_target(self.pl.weather())[1]})"
        return f"Моя волна · {MODES[self.mode]}{extra}"

    def feedback(self, i, skipped, liked=False):
        """Трек пропустили (skipped) или добавили в избранное (liked): подстраиваем вес исполнителя."""
        if not 0 <= i < len(self.pl.tracks):
            return
        a = self.pl.tracks[i]["artist"] or ""
        if skipped:
            self.bad[a] = self.bad.get(a, 0) + 1
        if liked:
            self.good[a] = self.good.get(a, 0) + 1

    def weight(self, i):
        pl, cfg = self.pl, self.pl.cfg
        t = pl.tracks[i]
        a = t["artist"] or ""
        if a and a in cfg["excluded"]:
            return 0.0
        p, s = cfg["plays"].get(t["path"], 0), cfg["skips"].get(t["path"], 0)
        fav = t["path"] in cfg["favs"]
        mode, w = self.resolved(), 1.0
        if mode == "fav":
            w += 6 * fav + 0.5 * min(p, 20)
        elif mode == "new":
            w += 4 / (1 + p) + (3 if p == 0 else 0)
            w *= 0.5 if fav else 1
        else:
            w += 3 * fav + 0.7 * math.log1p(p) + (1.5 if p == 0 else 0)
        if mode in MOODS or mode == "weather":
            target, width, bucket = MOODS.get(mode, (0, 0.28, None))
            if mode == "weather":
                target = weather_target(pl.weather())[0]
            en = (pl.feat.get(t["path"]) or (None, None))[1]
            w *= 0.55 if en is None else max(0.08, math.exp(-((en - target) / width) ** 2))   # не проанализирован — нейтрально
            if bucket is not None:                       # когда вы обычно слушаете этот трек
                w *= 1 + 0.35 * min(cfg["tod"].get(t["path"], [0, 0, 0, 0])[bucket], 5)
        w *= 0.5 ** min(s, 4)                            # частые пропуски → реже
        return w * (0.45 ** min(self.bad.get(a, 0), 3)) * (1.8 ** min(self.good.get(a, 0), 2))

    def pick(self, n):
        pl = self.pl
        pool = [i for i in range(pl.lib_count)
                if not ((pl.tracks[i]["artist"] or "") in pl.cfg["excluded"] and pl.tracks[i]["artist"])] or list(range(pl.lib_count))
        if not pool:
            return []
        w = min(len(pool) // 3, 40)                      # столько последних сыгранных повторять нельзя
        seq, out = list(pl.shuf), []
        for _ in range(n):
            recent = set(seq[max(0, pl.sp - w + 1):])    # недавнее + всё, что уже стоит в очереди
            last = [pl.tracks[x]["artist"] for x in seq[-2:]]
            cand = [i for i in pool if i not in recent] or [i for i in pool if not seq or i != seq[-1]] or pool
            ws = [self.weight(i) * (0.15 if pl.tracks[i]["artist"] and pl.tracks[i]["artist"] in last else 1) for i in cand]
            if sum(ws) <= 0:
                ws = [1.0] * len(cand)
            c = random.choices(cand, ws)[0]
            out.append(c)
            seq.append(c)
        return out
