"""Чтение библиотеки Steam: VDF-парсер, игры, время в игре, запущенная игра."""
import glob, os, re, sys

TOK = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')
SKIP = ("steamworks common", "steam linux runtime", "proton", "steamvr", "source sdk")


def parse_vdf(text):
    """Простой VDF/ACF-парсер. Ключи приводятся к нижнему регистру."""
    stack, key = [{}], None
    for m in TOK.finditer(text):
        s, b = m.group(1), m.group(2)
        if b == "{":
            d = {}
            stack[-1][key or ""] = d
            stack.append(d)
            key = None
        elif b == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        elif key is None:
            key = s.lower()
        else:
            stack[-1][key] = s.replace("\\\\", "\\")
            key = None
    return stack[0]


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return parse_vdf(f.read())
    except OSError:
        return {}


def steam_path():
    if sys.platform != "win32":
        return ""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam")
        p = winreg.QueryValueEx(k, "SteamPath")[0]
        winreg.CloseKey(k)
        return os.path.normpath(p)
    except Exception:
        return ""


def running_appid():
    if sys.platform != "win32":
        return 0
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam")
        v = winreg.QueryValueEx(k, "RunningAppID")[0]
        winreg.CloseKey(k)
        return int(v)
    except Exception:
        return 0


def library_dirs(sp):
    dirs = [sp]
    root = _read(os.path.join(sp, "steamapps", "libraryfolders.vdf")).get("libraryfolders", {})
    for v in root.values():
        p = v.get("path") if isinstance(v, dict) else v
        if p and os.path.normpath(p) not in dirs:
            dirs.append(os.path.normpath(p))
    return dirs


def playtimes(sp):
    out = {}
    for f in glob.glob(os.path.join(sp, "userdata", "*", "config", "localconfig.vdf")):
        d = _read(f)
        try:
            apps = d["userlocalconfigstore"]["software"]["valve"]["steam"]["apps"]
        except KeyError:
            continue
        for aid, a in apps.items():
            if isinstance(a, dict):
                try:
                    m = int(a.get("playtime") or a.get("playtime_forever") or 0)
                    lp = int(a.get("lastplayed") or 0)
                except ValueError:
                    continue
                o = out.setdefault(aid, [0, 0])
                o[0], o[1] = max(o[0], m), max(o[1], lp)
    return out


def installed_games(sp):
    if not sp:
        return []
    pt, games, seen = playtimes(sp), [], set()
    for lib in library_dirs(sp):
        for f in glob.glob(os.path.join(lib, "steamapps", "appmanifest_*.acf")):
            st = _read(f).get("appstate", {})
            aid, name = st.get("appid"), st.get("name")
            if not aid or not name or aid in seen or name.lower().startswith(SKIP):
                continue
            seen.add(aid)
            m, lp = pt.get(aid, [0, 0])
            try:
                lp = max(lp, int(st.get("lastplayed") or 0))
            except ValueError:
                pass
            games.append({"src": "steam", "appid": aid, "name": name, "minutes": m, "last": lp})
    return games


def local_cover(sp, aid):
    base = os.path.join(sp, "appcache", "librarycache")
    for name in (f"{aid}_library_600x900.jpg", f"{aid}_header.jpg"):
        p = os.path.join(base, name)
        if os.path.isfile(p):
            return p
    for pat in ("library_600x900*.jpg", "header*.jpg"):
        hits = glob.glob(os.path.join(base, str(aid), "**", pat), recursive=True)
        if hits:
            return hits[0]
    return ""
