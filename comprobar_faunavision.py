from pathlib import Path
import os
import shutil
import sqlite3

BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "yolov8n.pt"
DB_PATH = BASE_DIR / "salidas_faunavision" / "historial_animales.db"

checks = []


def check(name, fn):
    try:
        value = fn()
        checks.append((name, True, value))
    except Exception as exc:
        checks.append((name, False, str(exc)))


check("OpenCV", lambda: __import__("cv2").__version__)
check("Picamera2", lambda: __import__("picamera2").Picamera2.__name__)
check("Flask", lambda: __import__("flask").__version__ if hasattr(__import__("flask"), "__version__") else "OK")
check("OpenPyXL", lambda: __import__("openpyxl").__version__)
check("python-docx", lambda: __import__("docx").__version__)
check("PyTorch", lambda: __import__("torch").__version__)
check("Ultralytics", lambda: __import__("ultralytics").__version__)
check("YOLOv8n", lambda: f"{MODEL_PATH.stat().st_size / (1024*1024):.1f} MB" if MODEL_PATH.exists() else (_ for _ in ()).throw(FileNotFoundError("yolov8n.pt no encontrado")))


def db_info():
    if not DB_PATH.exists():
        return "BD se creará al iniciar"
    conn = sqlite3.connect(DB_PATH)
    total = conn.execute("SELECT COUNT(*) FROM detecciones").fetchone()[0]
    conn.close()
    return f"{total} registros"


check("SQLite FAUNAVISION", db_info)

print("=" * 58)
print("FAUNAVISION - COMPROBACIÓN DE ENTORNO")
print("=" * 58)
for name, ok, detail in checks:
    print(f"[{'OK' if ok else 'ERROR'}] {name}: {detail}")

usage = shutil.disk_usage(BASE_DIR)
print(f"[INFO] Espacio libre: {usage.free / (1024**3):.1f} GiB")
print(f"[INFO] Proyecto: {BASE_DIR}")
print("=" * 58)

if all(ok for _, ok, _ in checks):
    print("FAUNAVISION está listo para iniciar.")
else:
    print("Hay componentes pendientes. Revisa las líneas marcadas como ERROR.")
