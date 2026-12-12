"""Курсы валют и акции: без ключей, с кэшем в SQLite (валюты — 1 час, акции — 10 минут)."""
import json, time, urllib.parse, urllib.request
from PySide6.QtCore import QObject, QThread, QTimer, Signal

RATES_TTL, STOCKS_TTL = 3600, 600


def _get(url, as_json=True):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 SeasonsDesktop"})
    with urllib.request.urlopen(req, timeout=8) as r:
        raw = r.read().decode("utf-8", "replace")
    return json.loads(raw) if as_json else raw


def fetch_rates(base):
    try:
        d = _get(f"https://open.er-api.com/v6/latest/{base}")
        if d.get("result") == "success":
            return d["rates"]
    except Exception:
        pass
    d = _get(f"https://api.frankfurter.app/latest?from={base}")     # запасной источник
    r = dict(d["rates"])
    r[base] = 1.0
    return r


def fetch_stock(sym):
    try:
        q = urllib.parse.quote(sym)
        d = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{q}?interval=1d&range=5d")
        m = d["chart"]["result"][0]["meta"]
        price, prev = m["regularMarketPrice"], m.get("chartPreviousClose") or m.get("previousClose") or 0
        return {"sym": sym, "price": price, "prev": prev, "cur": m.get("currency", ""),
                "hi": m.get("regularMarketDayHigh"), "lo": m.get("regularMarketDayLow")}
    except Exception:
        pass
    raw = _get(f"https://stooq.com/q/l/?s={sym.lower()}.us&f=sd2t2ohlcv&h&e=csv", as_json=False)
    row = raw.strip().splitlines()[1].split(",")                    # Symbol,Date,Time,Open,High,Low,Close,Volume
    o, hi, lo, c = (float(x) for x in row[3:7])
    return {"sym": sym, "price": c, "prev": o, "cur": "USD", "hi": hi, "lo": lo}


class FinWorker(QThread):
    done = Signal(str, object)

    def __init__(self, kind, arg):
        super().__init__()
        self.kind, self.arg = kind, arg

    def run(self):
        try:
            if self.kind == "rates":
                out = fetch_rates(self.arg)
            else:
                out = []
                for s in self.arg:
                    try:
                        out.append(fetch_stock(s))
                    except Exception:
                        out.append({"sym": s, "price": None})
            self.done.emit(self.kind, out)
        except Exception as e:
            self.done.emit(self.kind, {"error": str(e)})


class FinanceService(QObject):
    updated = Signal(str)

    def __init__(self, cfg, db):
        super().__init__()
        self.cfg, self.db, self.workers = cfg, db, {}
        self.rates, self.stocks, self.stamp = {}, [], {}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(60_000)

    def _syms(self):
        return [s.strip().upper() for s in self.cfg["stocks_list"].split(",") if s.strip()][:3]

    def refresh(self, force=False):
        if self.cfg["w_rates"]:
            base = self.cfg["rates_base"].strip().upper() or "EUR"
            key = f"rates:{base}"
            cached = self.db.kv_get(key, RATES_TTL)
            if cached and not force:
                if self.rates.get("base") != base:
                    self.rates = {"base": base, "r": cached}
                    self.updated.emit("rates")
            else:
                self._run("rates", base)
        if self.cfg["w_stocks"]:
            syms = self._syms()
            key = "stocks:" + ",".join(syms)
            cached = self.db.kv_get(key, STOCKS_TTL)
            if cached and not force:
                if self.stocks != cached:
                    self.stocks = cached
                    self.updated.emit("stocks")
            elif syms:
                self._run("stocks", syms)

    def _run(self, kind, arg):
        w = self.workers.get(kind)
        if w and w.isRunning():
            return
        w = FinWorker(kind, arg)
        w.done.connect(self._done)
        self.workers[kind] = w
        w.start()

    def _done(self, kind, data):
        if isinstance(data, dict) and "error" in data:      # сеть недоступна — берём старый кэш
            if kind == "rates":
                old = self.db.kv_get(f"rates:{self.cfg['rates_base'].strip().upper() or 'EUR'}", None)
                if old and not self.rates:
                    self.rates = {"base": self.cfg["rates_base"].strip().upper() or "EUR", "r": old}
            self.updated.emit(kind)
            return
        if kind == "rates":
            base = self.cfg["rates_base"].strip().upper() or "EUR"
            self.db.kv_put(f"rates:{base}", data)
            self.rates = {"base": base, "r": data}
        else:
            self.db.kv_put("stocks:" + ",".join(self._syms()), data)
            self.stocks = data
        self.stamp[kind] = time.time()
        self.updated.emit(kind)

    def shutdown(self):
        for w in self.workers.values():
            if w.isRunning():
                w.wait(3000)
