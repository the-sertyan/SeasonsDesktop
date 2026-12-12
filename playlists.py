"""Импорт/экспорт M3U, M3U8, XSPF. Пути в файлах — относительные к папке плейлиста."""
import locale, os
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote, urlparse

NS = "http://xspf.org/ns/0/"


def _decode(raw):
    for enc in ("utf-8-sig", locale.getpreferredencoding(False), "cp1251"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("latin-1")


def _resolve(line, base):
    """Строка плейлиста -> абсолютный путь (или None для потоков и мусора)."""
    line = line.strip().strip('"')
    if not line or line.lower().startswith(("http://", "https://", "rtsp://", "mms://")):
        return None
    if line.lower().startswith("file:"):
        p = unquote(urlparse(line).path)
        line = p[1:] if len(p) > 2 and p[0] == "/" and p[2] == ":" else p
    if not os.path.isabs(line):
        line = os.path.join(base, line)
    return os.path.normpath(line)


def read_m3u(path):
    base, out, meta = os.path.dirname(os.path.abspath(path)), [], {}
    with open(path, "rb") as f:
        text = _decode(f.read())
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.upper().startswith("#EXTINF:"):
            meta = {}
            try:
                head, _, name = line[8:].partition(",")
                meta["dur"] = max(0, int(float(head.split()[0]))) * 1000
                if " - " in name:
                    meta["artist"], meta["title"] = (x.strip() for x in name.split(" - ", 1))
                else:
                    meta["title"] = name.strip()
            except (ValueError, IndexError):
                meta = {}                       # битая строка — молча пропускаем
            continue
        if line.startswith("#"):
            continue
        p = _resolve(line, base)
        if p:
            out.append({"path": p, **meta})
        meta = {}
    return out


def read_xspf(path):
    base, out = os.path.dirname(os.path.abspath(path)), []
    for el in ET.parse(path).getroot().iter():
        if el.tag.endswith("}track") or el.tag == "track":
            d = {}
            for ch in el:
                tag = ch.tag.split("}")[-1]
                if tag == "location" and ch.text:
                    d["path"] = _resolve(unquote(ch.text) if not ch.text.lower().startswith("file:")
                                         else ch.text, base)
                elif tag == "title":
                    d["title"] = (ch.text or "").strip()
                elif tag == "creator":
                    d["artist"] = (ch.text or "").strip()
                elif tag == "duration" and (ch.text or "").isdigit():
                    d["dur"] = int(ch.text)
            if d.get("path"):
                out.append(d)
    return out


def read_playlist(path):
    try:
        return read_xspf(path) if path.lower().endswith(".xspf") else read_m3u(path)
    except (OSError, ET.ParseError):
        return []


def _rel(p, base):
    try:
        return os.path.relpath(p, base)
    except ValueError:                          # другой диск — относительный путь невозможен
        return p


def write_playlist(path, entries):
    """entries: [{'path','title','artist','dur'(мс)}]. Возвращает число записанных треков."""
    base = os.path.dirname(os.path.abspath(path))
    if path.lower().endswith(".xspf"):
        root = ET.Element("playlist", version="1", xmlns=NS)
        tl = ET.SubElement(root, "trackList")
        for e in entries:
            t = ET.SubElement(tl, "track")
            ET.SubElement(t, "location").text = quote(_rel(e["path"], base).replace("\\", "/"), safe="/:")
            if e.get("title"):
                ET.SubElement(t, "title").text = e["title"]
            if e.get("artist"):
                ET.SubElement(t, "creator").text = e["artist"]
            if e.get("dur"):
                ET.SubElement(t, "duration").text = str(int(e["dur"]))
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
        return len(entries)
    lines = ["#EXTM3U"]
    for e in entries:
        name = f"{e['artist']} - {e['title']}" if e.get("artist") else e.get("title", "")
        lines.append(f"#EXTINF:{int(e.get('dur', 0) / 1000)},{name}")
        lines.append(_rel(e["path"], base))
    text = "\n".join(lines) + "\n"
    if path.lower().endswith(".m3u8"):
        data = text.encode("utf-8")
    else:                                       # M3U: системная кодировка, при неудаче UTF-8
        try:
            data = text.encode(locale.getpreferredencoding(False))
        except (UnicodeEncodeError, LookupError):
            data = text.encode("utf-8")
    with open(path, "wb") as f:
        f.write(data)
    return len(entries)
