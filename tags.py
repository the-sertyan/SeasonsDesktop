"""Чтение тегов и обложек (mutagen). Работает в фоновом потоке."""
import base64, os

COVER_NAMES = ("cover", "folder", "front", "album", "artwork")
_dir_cache = {}


def folder_cover(path):
    d = os.path.dirname(path)
    if d in _dir_cache:
        return _dir_cache[d]
    data = b""
    try:
        names = {n.lower(): n for n in os.listdir(d)}
        for base in COVER_NAMES:
            for ext in (".jpg", ".jpeg", ".png", ".webp"):
                if base + ext in names:
                    with open(os.path.join(d, names[base + ext]), "rb") as f:
                        data = f.read()
                    break
            if data:
                break
    except OSError:
        pass
    _dir_cache[d] = data
    return data


def _find_img(raw):
    for magic in (b"\xff\xd8\xff", b"\x89PNG"):
        i = raw.find(magic)
        if i >= 0:
            return raw[i:]
    return b""


def _first(tags, *keys):
    for k in keys:
        try:
            v = tags.get(k)
        except Exception:
            v = None
        if v is None:
            continue
        if isinstance(v, list):
            v = v[0] if v else None
            if v is None:
                continue
        if hasattr(v, "text"):
            v = v.text[0] if v.text else ""
        s = str(v).strip()
        if s:
            return s
    return ""


def read_tags(path):
    out = {"title": "", "artist": "", "album": "", "dur": 0, "img": b""}
    try:
        import mutagen
        from mutagen.flac import Picture
        f = mutagen.File(path)
    except Exception:
        return out
    if f is None:
        return out
    try:
        out["dur"] = int(f.info.length * 1000)
    except Exception:
        pass
    t = f.tags
    pics = getattr(f, "pictures", None)
    if pics:
        out["img"] = pics[0].data
    if t is None:
        return out
    out["title"] = _first(t, "TIT2", "\xa9nam", "title", "Title")
    out["artist"] = _first(t, "TPE1", "\xa9ART", "artist", "Author", "albumartist")
    out["album"] = _first(t, "TALB", "\xa9alb", "album", "WM/AlbumTitle")
    if not out["img"]:
        for k in list(t.keys()):
            ks = str(k)
            img = b""
            try:
                if ks.startswith("APIC"):
                    img = t[k].data
                elif ks == "covr":
                    img = bytes(t[k][0])
                elif ks.lower() == "metadata_block_picture":
                    img = Picture(base64.b64decode(t[k][0])).data
                elif ks == "WM/Picture":
                    img = _find_img(bytes(t[k][0].value))
            except Exception:
                img = b""
            if img:
                out["img"] = img
                break
    return out
