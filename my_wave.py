"""«Моя волна»: бесконечная подборка из вашей библиотеки, которая подстраивается под ваши действия.
Что любите (избранное, частые прослушивания) звучит чаще; что пропускаете — реже; исполнители не идут подряд."""
import math, random

MODES = {"mix": "Микс", "fav": "Любимое", "new": "Открытия"}


class Wave:
    def __init__(self, pl, mode="mix"):
        self.pl, self.mode = pl, mode if mode in MODES else "mix"
        self.bad, self.good = {}, {}                     # настрой по исполнителям в этой сессии

    def label(self):
        return f"Моя волна · {MODES[self.mode]}"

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
        p, s = cfg["plays"].get(t["path"], 0), cfg["skips"].get(t["path"], 0)
        fav = t["path"] in cfg["favs"]
        w = 1.0
        if self.mode == "fav":
            w += 6 * fav + 0.5 * min(p, 20)
        elif self.mode == "new":
            w += 4 / (1 + p) + (3 if p == 0 else 0)
            w *= 0.5 if fav else 1
        else:
            w += 3 * fav + 0.35 * math.log1p(p) * 2 + (1.5 if p == 0 else 0)
        w *= 0.5 ** min(s, 4)                            # частые пропуски → реже
        a = t["artist"] or ""
        return w * (0.45 ** min(self.bad.get(a, 0), 3)) * (1.8 ** min(self.good.get(a, 0), 2))

    def pick(self, n):
        pl = self.pl
        pool = list(range(pl.lib_count))
        if not pool:
            return []
        w = min(len(pool) // 3, 40)                      # столько последних сыгранных повторять нельзя
        seq, out = list(pl.shuf), []
        for _ in range(n):
            recent = set(seq[max(0, pl.sp - w + 1):])    # недавнее + всё, что уже стоит в очереди
            last = [pl.tracks[x]["artist"] for x in seq[-2:]]
            cand = [i for i in pool if i not in recent] or [i for i in pool if not seq or i != seq[-1]] or pool
            ws = [self.weight(i) * (0.15 if pl.tracks[i]["artist"] and pl.tracks[i]["artist"] in last else 1) for i in cand]
            c = random.choices(cand, ws)[0]
            out.append(c)
            seq.append(c)
        return out
