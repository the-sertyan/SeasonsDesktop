"""Системный монитор: CPU/RAM (psutil), GPU (pynvml), температура CPU (psutil / LibreHardwareMonitor / WMI)."""
import sys
from PySide6.QtCore import QThread, Signal


def cpu_temp():
    try:
        import psutil
        if hasattr(psutil, "sensors_temperatures"):
            t = psutil.sensors_temperatures()
            vals = [x.current for lst in t.values() for x in lst if x.current]
            if vals:
                return sum(vals) / len(vals)
    except Exception:
        pass
    if sys.platform != "win32":
        return None
    try:
        import win32com.client
    except Exception:
        return None
    for ns in ("root\\LibreHardwareMonitor", "root\\OpenHardwareMonitor"):
        try:
            svc = win32com.client.GetObject("winmgmts:\\\\.\\" + ns)
            best = None
            for s in svc.ExecQuery("SELECT Name, Value FROM Sensor WHERE SensorType='Temperature'"):
                n = str(s.Name).lower()
                if "cpu" in n and ("package" in n or "core" in n or best is None):
                    best = float(s.Value)
                    if "package" in n:
                        break
            if best is not None:
                return best
        except Exception:
            continue
    try:                                            # ACPI: есть не везде и часто требует права админа
        svc = win32com.client.GetObject("winmgmts:\\\\.\\root\\wmi")
        vals = [s.CurrentTemperature / 10.0 - 273.15
                for s in svc.ExecQuery("SELECT CurrentTemperature FROM MSAcpi_ThermalZoneTemperature")]
        if vals and 10 < max(vals) < 120:
            return max(vals)
    except Exception:
        pass
    return None


class SysSampler(QThread):
    """Раз в 2 с собирает данные в фоне, чтобы интерфейс не подвисал."""
    data = Signal(object)

    def __init__(self):
        super().__init__()
        self.running = True

    def run(self):
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pass
        try:
            import psutil
        except Exception:
            psutil = None
        nv = h = None
        try:
            import pynvml
            pynvml.nvmlInit()
            nv, h = pynvml, pynvml.nvmlDeviceGetHandleByIndex(0)
        except Exception:
            nv = None
        while self.running:
            d = {"cpu": None, "ram": None, "ram_gb": None, "gpu": None, "gpu_t": None,
                 "vram": None, "vram_gb": None, "cpu_t": None}
            try:
                if psutil:
                    d["cpu"] = psutil.cpu_percent(interval=None)
                    m = psutil.virtual_memory()
                    d["ram"], d["ram_gb"] = m.percent, (m.used / 2**30, m.total / 2**30)
            except Exception:
                pass
            if nv:
                try:
                    d["gpu"] = nv.nvmlDeviceGetUtilizationRates(h).gpu
                    d["gpu_t"] = nv.nvmlDeviceGetTemperature(h, 0)
                    mem = nv.nvmlDeviceGetMemoryInfo(h)
                    d["vram"], d["vram_gb"] = mem.used / mem.total * 100, (mem.used / 2**30, mem.total / 2**30)
                except Exception:
                    pass
            try:
                d["cpu_t"] = cpu_temp()
            except Exception:
                pass
            self.data.emit(d)
            for _ in range(20):                     # 2 секунды, но быстро реагируем на остановку
                if not self.running:
                    break
                self.msleep(100)
