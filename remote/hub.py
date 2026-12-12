"""ConnectionManager: хаб WebSocket-соединений. publish() можно вызывать из любого потока."""
import asyncio


class ConnectionManager:
    def __init__(self):
        self.conns, self.loop = {}, None                  # ws -> device(dict)

    def connect(self, ws, device):
        self.conns[ws] = device

    def disconnect(self, ws):
        self.conns.pop(ws, None)

    def online_ids(self):
        return {d["id"] for d in list(self.conns.values())}

    async def broadcast(self, msg):
        for ws in list(self.conns):
            try:
                await asyncio.wait_for(ws.send_json(msg), 5)
            except Exception:                              # мёртвое соединение (телефон уснул) — убираем
                self.conns.pop(ws, None)

    def publish(self, event, data=None):
        """Из любого места приложения (UI, хоткеи, автопереход): hub.publish('track_changed', {...})."""
        loop = self.loop
        if loop is None or not self.conns:
            return
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast({"event": event, "data": data or {}}), loop)
        except RuntimeError:                               # цикл уже остановлен
            pass

    async def close_device(self, device_id, code=4401):
        for ws, d in list(self.conns.items()):
            if d["id"] == device_id:
                self.conns.pop(ws, None)
                try:
                    await ws.close(code=code)
                except Exception:
                    pass

    async def close_all(self, code=1001):
        for ws in list(self.conns):
            self.conns.pop(ws, None)
            try:
                await ws.close(code=code)
            except Exception:
                pass
