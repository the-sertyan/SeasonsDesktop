"""Редактор тегов и поиск дублей. Теги пишутся через mutagen (mp3, flac, m4a, ogg/opus); удалённые файлы уходят в Корзину."""
import os, re, sys
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QLabel, QPushButton,
                               QFileDialog, QMessageBox, QTreeWidget, QTreeWidgetItem)

LOSSLESS = (".flac", ".wav", ".alac")


def _mime(data):
    return "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"


def write_tags(path, title, artist, album, cover=None):
    """Пишет название, исполнителя, альбом и (если задано) обложку. Бросает RuntimeError с понятным текстом."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".mp3":
            from mutagen.id3 import ID3, ID3NoHeaderError, TIT2, TPE1, TALB, APIC
            try:
                t = ID3(path)
            except ID3NoHeaderError:
                t = ID3()
            t.setall("TIT2", [TIT2(encoding=3, text=title)])
            t.setall("TPE1", [TPE1(encoding=3, text=artist)])
            t.setall("TALB", [TALB(encoding=3, text=album)])
            if cover:
                t.delall("APIC")
                t.add(APIC(encoding=3, mime=_mime(cover), type=3, desc="Cover", data=cover))
            t.save(path, v2_version=3)
        elif ext == ".flac":
            from mutagen.flac import FLAC, Picture
            f = FLAC(path)
            f["title"], f["artist"], f["album"] = [title], [artist], [album]
            if cover:
                pic = Picture()
                pic.type, pic.mime, pic.data = 3, _mime(cover), cover
                f.clear_pictures()
                f.add_picture(pic)
            f.save()
        elif ext in (".m4a", ".mp4", ".aac"):
            from mutagen.mp4 import MP4, MP4Cover
            f = MP4(path)
            f["\xa9nam"], f["\xa9ART"], f["\xa9alb"] = [title], [artist], [album]
            if cover:
                f["covr"] = [MP4Cover(cover, MP4Cover.FORMAT_PNG if _mime(cover) == "image/png" else MP4Cover.FORMAT_JPEG)]
            f.save()
        elif ext in (".ogg", ".oga", ".opus"):
            import mutagen
            f = mutagen.File(path)
            f["title"], f["artist"], f["album"] = [title], [artist], [album]
            f.save()
            if cover:
                raise RuntimeError("Для ogg/opus обложка не меняется — название, исполнитель и альбом сохранены.")
        else:
            raise RuntimeError(f"Формат {ext or 'файла'} не поддерживает запись тегов.")
    except RuntimeError:
        raise
    except PermissionError:
        raise RuntimeError("Файл занят или только для чтения.")
    except Exception as e:
        raise RuntimeError(f"Не удалось записать теги: {e}")


def to_recycle_bin(paths):
    """Перемещает файлы в Корзину Windows (можно вернуть). Вне Windows — ошибка, ничего не удаляем."""
    if sys.platform != "win32":
        raise RuntimeError("Удаление в Корзину поддерживается только в Windows.")
    import ctypes
    from ctypes import wintypes

    class OP(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
    op = OP(None, 3, "\0".join(paths) + "\0\0", None, 0x40 | 0x10 | 0x04 | 0x400, False, None, None)
    # FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) != 0 or op.fAnyOperationsAborted:
        raise RuntimeError("Windows не смогла удалить часть файлов.")


def _release_if_current(pl, path, action):
    """Файл, который сейчас играет, Windows держит открытым: отпускаем его на время операции."""
    cur = pl.cur and os.path.normcase(pl.cur["path"]) == os.path.normcase(path)
    if not cur:
        return action()
    pos, playing = pl.mp.position(), pl.mp.playbackState() == 1
    pl.mp.setSource(QUrl())
    try:
        return action()
    finally:
        pl.mp.setSource(QUrl.fromLocalFile(pl.cur["path"]))
        pl.mp.setPosition(pos)
        if playing:
            pl.mp.play()


class TagDialog(QDialog):
    def __init__(self, win, gi):
        super().__init__(win)
        self.win, self.pl, self.gi, self.cover = win, win.player, gi, None
        t = self.pl.tracks[gi]
        self.setWindowTitle("Изменить теги")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.pic = QLabel()
        self.pic.setPixmap(self.pl.thumb(gi, 120, 14))
        top.addWidget(self.pic)
        form = QFormLayout()
        self.f_title, self.f_artist, self.f_album = QLineEdit(t["title"]), QLineEdit(t["artist"]), QLineEdit(t["album"])
        form.addRow("Название", self.f_title)
        form.addRow("Исполнитель", self.f_artist)
        form.addRow("Альбом", self.f_album)
        top.addLayout(form, 1)
        v.addLayout(top)
        v.addWidget(QLabel(os.path.basename(t["path"])))
        row = QHBoxLayout()
        pick = QPushButton("🖼  Выбрать обложку…")
        pick.clicked.connect(self.pick_cover)
        save, cancel = QPushButton("Сохранить"), QPushButton("Отмена")
        save.clicked.connect(self.save)
        cancel.clicked.connect(self.reject)
        row.addWidget(pick)
        row.addStretch()
        row.addWidget(cancel)
        row.addWidget(save)
        v.addLayout(row)

    def pick_cover(self):
        p, _ = QFileDialog.getOpenFileName(self, "Обложка", "", "Изображения (*.jpg *.jpeg *.png)")
        if p:
            data = open(p, "rb").read()
            pm = QPixmap()
            if pm.loadFromData(data):
                self.cover = data
                self.pic.setPixmap(pm.scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))

    def save(self):
        t = self.pl.tracks[self.gi]
        try:
            _release_if_current(self.pl, t["path"], lambda: write_tags(
                t["path"], self.f_title.text().strip(), self.f_artist.text().strip(), self.f_album.text().strip(), self.cover))
        except RuntimeError as e:
            QMessageBox.warning(self, "Теги", str(e))
            if "сохранены" not in str(e):
                return
        self.pl.refresh_track(self.gi)
        self.win.music.rebuild()
        self.accept()


def _norm(s):
    s = re.sub(r"[\(\[].*?[\)\]]", " ", (s or "").lower())
    return re.sub(r"[\W_]+", " ", s).strip()


def find_dupes(tracks, n):
    """Группы одинаковых треков: тот же исполнитель и название, длительность отличается не более чем на 3 секунды."""
    groups = {}
    for i in range(n):
        t = tracks[i]
        title = _norm(t["title"])
        if title:
            groups.setdefault((_norm(t["artist"]), title), []).append(i)
    out = []
    for ids in groups.values():
        if len(ids) < 2:
            continue
        ids.sort(key=lambda i: tracks[i]["dur"])
        cluster = [ids[0]]
        for i in ids[1:]:
            if tracks[i]["dur"] - tracks[cluster[-1]]["dur"] <= 3000 or not tracks[i]["dur"]:
                cluster.append(i)
            else:
                if len(cluster) > 1:
                    out.append(cluster)
                cluster = [i]
        if len(cluster) > 1:
            out.append(cluster)
    return out


def quality(path):
    """Чем выше число, тем лучше копия: без потерь > битрейт > размер."""
    try:
        import mutagen
        br = getattr(mutagen.File(path).info, "bitrate", 0) or 0
    except Exception:
        br = 0
    return ((1 if path.lower().endswith(LOSSLESS) else 0), br, os.path.getsize(path) if os.path.exists(path) else 0)


class DupDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.pl = win, win.player
        self.setWindowTitle("Поиск дубликатов")
        self.resize(760, 520)
        v = QVBoxLayout(self)
        self.info = QLabel("")
        v.addWidget(self.info)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Трек", "Формат", "Битрейт", "Размер", "Файл"])
        self.tree.setColumnWidth(0, 250)
        v.addWidget(self.tree, 1)
        row = QHBoxLayout()
        self.btn = QPushButton("🗑  Удалить отмеченные в Корзину")
        self.btn.clicked.connect(self.delete)
        close = QPushButton("Закрыть")
        close.clicked.connect(self.accept)
        row.addWidget(self.btn)
        row.addStretch()
        row.addWidget(close)
        v.addLayout(row)
        self.scan()

    def scan(self):
        import mutagen
        self.tree.clear()
        groups = find_dupes(self.pl.tracks, self.pl.lib_count)
        for ids in groups:
            best = max(ids, key=lambda i: quality(self.pl.tracks[i]["path"]))
            top = QTreeWidgetItem([f"{self.pl.tracks[ids[0]]['artist'] or '—'} — {self.pl.tracks[ids[0]]['title']}"])
            self.tree.addTopLevelItem(top)
            for i in ids:
                t = self.pl.tracks[i]
                try:
                    br = f"{(getattr(mutagen.File(t['path']).info, 'bitrate', 0) or 0) // 1000} кбит/с"
                except Exception:
                    br = "—"
                size = f"{os.path.getsize(t['path']) / 1048576:.1f} МБ" if os.path.exists(t["path"]) else "—"
                it = QTreeWidgetItem(top, [("★ оставить" if i == best else ""), os.path.splitext(t["path"])[1][1:].upper(), br, size, t["path"]])
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Unchecked if i == best else Qt.CheckState.Checked)
                it.setData(0, Qt.ItemDataRole.UserRole, i)
            top.setExpanded(True)
        self.info.setText(f"Найдено групп дубликатов: {len(groups)}. Лучшая копия отмечена ★, остальные отмечены к удалению — проверьте и подтвердите."
                          if groups else "Дубликатов не найдено 🎉")
        self.btn.setEnabled(bool(groups))

    def delete(self):
        paths, cur = [], self.pl.cur["path"] if self.pl.cur else ""
        for k in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(k)
            for j in range(top.childCount()):
                it = top.child(j)
                if it.checkState(0) == Qt.CheckState.Checked:
                    p = self.pl.tracks[it.data(0, Qt.ItemDataRole.UserRole)]["path"]
                    if os.path.normcase(p) != os.path.normcase(cur):
                        paths.append(p)
        if not paths:
            QMessageBox.information(self, "Дубликаты", "Ничего не отмечено (играющий сейчас трек не удаляется).")
            return
        if QMessageBox.question(self, "Удалить?", f"Переместить в Корзину файлов: {len(paths)}?\nИх можно будет восстановить из Корзины.") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            to_recycle_bin(paths)
        except RuntimeError as e:
            QMessageBox.warning(self, "Дубликаты", str(e))
            return
        folder = self.win.cfg["music_dir"]
        if folder:
            self.pl.load(folder)                    # библиотека перечитывается; играющий трек остановится
        self.accept()
