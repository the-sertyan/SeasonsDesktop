"""Обновления через GitHub Releases: проверка версии, скачивание установщика, проверка SHA-256, тихая установка."""
import hashlib, json, os, re, subprocess, sys, tempfile, threading, time, urllib.request
from PySide6.QtCore import QObject, Signal, QTimer, Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog
from version import VERSION, UPDATE_REPO

API = "https://api.github.com/repos/{}/releases/latest"
UA = {"User-Agent": "SeasonsDesktop-updater", "Accept": "application/vnd.github+json"}


def parse_version(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4]) or (0,)


def fetch_latest(repo, timeout=8):
    """Последний релиз → {version, notes, url, name, size, sha256} или None, если подходящего файла нет."""
    with urllib.request.urlopen(urllib.request.Request(API.format(repo), headers=UA), timeout=timeout) as r:
        rel = json.load(r)
    assets = rel.get("assets") or []
    exe = next((a for a in assets if re.search(r"setup.*\.exe$", a.get("name", ""), re.I)), None)
    if not exe:
        return None
    sha = (exe.get("digest") or "").removeprefix("sha256:")           # GitHub считает сумму сам
    if not re.fullmatch(r"[0-9a-fA-F]{64}", sha):
        side = next((a for a in assets if a.get("name") == exe["name"] + ".sha256"), None)
        if side:
            with urllib.request.urlopen(urllib.request.Request(side["browser_download_url"], headers=UA), timeout=timeout) as r:
                m = re.search(r"[0-9a-fA-F]{64}", r.read(500).decode("ascii", "ignore"))
                sha = m.group(0) if m else ""
    return {"version": (rel.get("tag_name") or "").lstrip("vV"), "notes": rel.get("body") or "",
            "url": exe["browser_download_url"], "name": exe["name"], "size": exe.get("size", 0), "sha256": sha.lower()}


def download(info, repo, progress=lambda p: None, cancelled=lambda: False):
    """Скачивает установщик и сверяет SHA-256. Возвращает путь; при проблеме — исключение с понятным текстом."""
    if not info["url"].startswith(f"https://github.com/{repo}/releases/download/"):
        raise RuntimeError("Ссылка на файл не из репозитория релизов — отменено")
    if not re.fullmatch(r"[0-9a-f]{64}", info["sha256"]):
        raise RuntimeError("У релиза нет контрольной суммы SHA-256 — установка отменена")
    folder = os.path.join(tempfile.gettempdir(), "SeasonsDesktop-update")
    os.makedirs(folder, exist_ok=True)
    path, h, got = os.path.join(folder, os.path.basename(info["name"])), hashlib.sha256(), 0
    with urllib.request.urlopen(urllib.request.Request(info["url"], headers=UA), timeout=15) as r, open(path, "wb") as f:
        total = int(r.headers.get("Content-Length") or info["size"] or 0)
        while chunk := r.read(1 << 16):
            if cancelled():
                raise RuntimeError("cancelled")
            f.write(chunk)
            h.update(chunk)
            got += len(chunk)
            if total:
                progress(int(got * 100 / total))
    if h.hexdigest() != info["sha256"]:
        os.remove(path)
        raise RuntimeError("Контрольная сумма не совпала — файл повреждён или подменён")
    return path


class Updater(QObject):
    checked = Signal(object, str, bool)                    # info | None, ошибка, ручная ли проверка
    progress = Signal(int)
    downloaded = Signal(str, str)                          # путь, ошибка

    def __init__(self, win):
        super().__init__(win)
        self.win, self.cfg, self.busy, self.stop = win, win.cfg, False, False
        self.dlg = None
        self.checked.connect(self._on_checked)
        self.progress.connect(lambda p: self.dlg and self.dlg.setValue(p))
        self.downloaded.connect(self._on_downloaded)

    def auto_check(self):
        if self.cfg["auto_update"] and UPDATE_REPO and time.time() - self.cfg["update_checked"] > 86400:
            self.check(False)

    def check(self, manual=True):
        if not UPDATE_REPO:
            if manual:
                QMessageBox.information(self.win, "Обновления", "Репозиторий обновлений не задан.\nУкажите UPDATE_REPO в файле version.py.")
            return
        if self.busy:
            return
        self.busy = True

        def job():
            try:
                self.checked.emit(fetch_latest(UPDATE_REPO), "", manual)
            except Exception as e:
                self.checked.emit(None, str(e) or e.__class__.__name__, manual)
        threading.Thread(target=job, daemon=True).start()

    def _on_checked(self, info, err, manual):
        self.busy = False
        if err:
            if manual:
                QMessageBox.warning(self.win, "Обновления", f"Не удалось проверить обновления:\n{err}")
            return
        self.cfg["update_checked"] = time.time()
        self.cfg.save()
        if not info or parse_version(info["version"]) <= parse_version(VERSION):
            if manual:
                QMessageBox.information(self.win, "Обновления", f"У вас последняя версия ({VERSION}).")
            return
        if not manual and self.cfg["update_skip"] == info["version"]:
            return
        box = QMessageBox(self.win)
        box.setWindowTitle("Доступно обновление")
        box.setText(f"Вышла версия {info['version']} (у вас {VERSION}).")
        box.setInformativeText("Приложение закроется, обновится и запустится снова.")
        if info["notes"].strip():
            box.setDetailedText(info["notes"].strip()[:3000])
        up = box.addButton("Обновить", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Позже", QMessageBox.ButtonRole.RejectRole)
        skip = box.addButton("Пропустить версию", QMessageBox.ButtonRole.DestructiveRole)
        box.exec()
        if box.clickedButton() is skip:
            self.cfg["update_skip"] = info["version"]
            self.cfg.save()
        elif box.clickedButton() is up:
            self.install(info)

    def install(self, info):
        if not getattr(sys, "frozen", False):
            QMessageBox.information(self.win, "Обновления", "В режиме разработки (запуск из исходников) установка отключена.")
            return
        self.stop = False
        self.dlg = QProgressDialog("Скачиваем обновление…", "Отмена", 0, 100, self.win)
        self.dlg.setWindowModality(Qt.WindowModality.WindowModal)
        self.dlg.setMinimumDuration(0)
        self.dlg.canceled.connect(lambda: setattr(self, "stop", True))
        self.dlg.show()

        def job():
            try:
                self.downloaded.emit(download(info, UPDATE_REPO, self.progress.emit, lambda: self.stop), "")
            except Exception as e:
                self.downloaded.emit("", str(e))
        threading.Thread(target=job, daemon=True).start()

    def _on_downloaded(self, path, err):
        if self.dlg:
            self.dlg.close()
            self.dlg = None
        if err:
            if err != "cancelled":
                QMessageBox.warning(self.win, "Обновления", f"Не удалось обновиться:\n{err}")
            return
        flags = 0x00000008 | 0x00000200                    # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                         creationflags=flags, close_fds=True)
        QTimer.singleShot(300, self._quit)

    def _quit(self):
        w = self.win
        w.quitting = True
        self.cfg.save()
        w.shutdown()
        w.mini.close()
        QApplication.quit()
