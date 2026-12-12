"""Пишет <файл>.sha256 рядом с установщиком (его загружают в релиз вместе с .exe)."""
import hashlib, sys
p = sys.argv[1]
h = hashlib.sha256(open(p, "rb").read()).hexdigest()
open(p + ".sha256", "w").write(h + "\n")
print("SHA-256:", h)
