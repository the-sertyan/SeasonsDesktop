"""Сетевые утилиты: список локальных IPv4, выбор интерфейса, подбор свободного порта."""
import ipaddress, socket


def is_private(ip):
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private and not a.is_loopback and not a.is_link_local
    except ValueError:
        return False


def list_ipv4():
    """[(ip, имя_адаптера)] — без loopback и link-local (169.254.x.x)."""
    out = []
    try:
        import psutil
        for name, addrs in psutil.net_if_addrs().items():
            for a in addrs:
                if a.family == socket.AF_INET and a.address and not a.address.startswith(("127.", "169.254.")):
                    out.append((a.address, name))
    except Exception:
        try:
            for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
                if not ip.startswith(("127.", "169.254.")):
                    out.append((ip, "LAN"))
        except OSError:
            pass
    return out


def default_ip(ifaces=None):
    """Первый приватный адрес (192.168.x.x / 10.x.x.x / 172.16–31.x.x), иначе None."""
    for ip, _ in (ifaces if ifaces is not None else list_ipv4()):
        if is_private(ip):
            return ip
    return None


def free_port(ip, start=8000, tries=50):
    """Первый свободный порт начиная с start (8000, 8001, ...)."""
    for p in range(start, min(start + tries, 65535)):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((ip, p))
            return p
        except OSError:
            continue
        finally:
            s.close()
    return None
