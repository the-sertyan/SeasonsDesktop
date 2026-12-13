"""Локальная SQLite: плейлисты, очередь, пики waveform, учёт времени, кэш. Всё только локально."""
import csv, json, os, sqlite3, time
from core import APP

SCHEMA = """
CREATE TABLE IF NOT EXISTS playlists(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created REAL);
CREATE TABLE IF NOT EXISTS playlist_tracks(
  playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
  pos INTEGER NOT NULL, path TEXT NOT NULL, PRIMARY KEY(playlist_id, pos));
CREATE TABLE IF NOT EXISTS peaks(hash TEXT PRIMARY KEY, data BLOB);
CREATE TABLE IF NOT EXISTS queue(pos INTEGER PRIMARY KEY, path TEXT);
CREATE TABLE IF NOT EXISTS activity(day TEXT, category TEXT, app TEXT, seconds INTEGER,
  PRIMARY KEY(day, category, app));
CREATE TABLE IF NOT EXISTS analysis(path TEXT PRIMARY KEY, mtime REAL, rms REAL, energy REAL);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, ts REAL, val TEXT);
"""


def db_path():
    d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "seasons.db")


class DB:
    def __init__(self):
        try:
            self.con = sqlite3.connect(db_path())
            self.con.execute("PRAGMA journal_mode=WAL")
        except sqlite3.Error:
            self.con = sqlite3.connect(":memory:")      # не падаем, если файл недоступен
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.executescript(SCHEMA)
        self.con.commit()

    # ---------- плейлисты ----------
    def playlists(self):
        return self.con.execute("SELECT id, name FROM playlists ORDER BY name COLLATE NOCASE").fetchall()

    def pl_create(self, name):
        names = {n for _, n in self.playlists()}
        base, k = name.strip() or "Новый плейлист", 2
        name = base
        while name in names:
            name, k = f"{base} ({k})", k + 1
        with self.con:
            cur = self.con.execute("INSERT INTO playlists(name, created) VALUES(?,?)", (name, time.time()))
        return cur.lastrowid

    def pl_rename(self, pid, name):
        with self.con:
            self.con.execute("UPDATE playlists SET name=? WHERE id=?", (name.strip() or "Плейлист", pid))

    def pl_delete(self, pid):
        with self.con:
            self.con.execute("DELETE FROM playlists WHERE id=?", (pid,))

    def an_all(self):
        return self.con.execute("SELECT path, mtime, rms, energy FROM analysis").fetchall()

    def an_put(self, path, mtime, rms, energy):
        with self.con:
            self.con.execute("INSERT OR REPLACE INTO analysis VALUES(?,?,?,?)", (path, mtime, rms, energy))

    def pl_tracks(self, pid):
        return [r[0] for r in self.con.execute(
            "SELECT path FROM playlist_tracks WHERE playlist_id=? ORDER BY pos", (pid,))]

    def pl_set_order(self, pid, paths):
        with self.con:
            self.con.execute("DELETE FROM playlist_tracks WHERE playlist_id=?", (pid,))
            self.con.executemany("INSERT INTO playlist_tracks VALUES(?,?,?)",
                                 [(pid, i, p) for i, p in enumerate(paths)])

    def pl_add(self, pid, paths):
        cur = self.pl_tracks(pid)
        have = set(cur)
        self.pl_set_order(pid, cur + [p for p in paths if p not in have])

    def pl_remove(self, pid, path):
        cur = self.pl_tracks(pid)
        if path in cur:
            cur.remove(path)
            self.pl_set_order(pid, cur)

    # ---------- очередь ----------
    def queue_save(self, paths):
        with self.con:
            self.con.execute("DELETE FROM queue")
            self.con.executemany("INSERT INTO queue VALUES(?,?)", list(enumerate(paths)))

    def queue_load(self):
        return [r[0] for r in self.con.execute("SELECT path FROM queue ORDER BY pos")]

    # ---------- пики waveform ----------
    def peaks_get(self, h):
        r = self.con.execute("SELECT data FROM peaks WHERE hash=?", (h,)).fetchone()
        return None if r is None else bytes(r[0] or b"")

    def peaks_put(self, h, data):
        with self.con:
            self.con.execute("INSERT OR REPLACE INTO peaks VALUES(?,?)", (h, data))

    # ---------- кэш ----------
    def kv_get(self, key, max_age):
        r = self.con.execute("SELECT ts, val FROM kv WHERE key=?", (key,)).fetchone()
        if r and (max_age is None or time.time() - r[0] <= max_age):
            try:
                return json.loads(r[1])
            except ValueError:
                return None
        return None

    def kv_put(self, key, obj):
        with self.con:
            self.con.execute("INSERT OR REPLACE INTO kv VALUES(?,?,?)", (key, time.time(), json.dumps(obj)))

    # ---------- учёт времени ----------
    def add_activity(self, rows):
        if not rows:
            return
        with self.con:
            self.con.executemany(
                "INSERT INTO activity VALUES(?,?,?,?) ON CONFLICT(day, category, app) "
                "DO UPDATE SET seconds = seconds + excluded.seconds",
                [(d, c, a, int(s)) for (d, c, a), s in rows.items()])

    def activity_day(self, day):
        return self.con.execute("SELECT category, app, seconds FROM activity WHERE day=?", (day,)).fetchall()

    def export_csv(self, path):
        rows = self.con.execute("SELECT day, category, app, seconds FROM activity ORDER BY day, seconds DESC")
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["day", "category", "app", "seconds"])
            w.writerows(rows)
