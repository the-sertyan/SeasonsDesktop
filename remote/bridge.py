"""Мост «поток сервера → поток Qt»: выполняет вызовы в GUI-потоке и возвращает результат в asyncio."""
import asyncio, concurrent.futures
from PySide6.QtCore import QObject, Signal


class Bridge(QObject):
    _call = Signal(object)

    def __init__(self):
        super().__init__()                                # создаётся в GUI-потоке
        self._call.connect(self._run)

    def _run(self, job):
        fn, fut = job
        try:
            fut.set_result(fn())
        except Exception as e:
            fut.set_exception(e)

    async def run(self, fn):
        fut = concurrent.futures.Future()
        self._call.emit((fn, fut))                        # из чужого потока → очередь событий GUI
        return await asyncio.wrap_future(fut)
