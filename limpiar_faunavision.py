import os
import sqlite3
import shutil
import stat

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CARPETA_BASE = os.path.join(BASE_DIR, "salidas_faunavision")
CARPETA_IMAGENES = os.path.join(CARPETA_BASE, "capturas_animales")
RUTA_DB = os.path.join(CARPETA_BASE, "historial_animales.db")

ARCHIVOS_REPORTES = [
    os.path.join(CARPETA_BASE, "historial_animales_exportado.xlsx"),
    os.path.join(CARPETA_BASE, "reporte_animales_exportado.docx"),
]

def quitar_solo_lectura(func, path, exc_info):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception as e:
        print(f"No se pudo eliminar: {path} -> {e}")

def limpiar_base_datos():
    os.makedirs(CARPETA_BASE, exist_ok=True)

    conn = sqlite3.connect(RUTA_DB)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS detecciones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT,
            hora TEXT,
            animal TEXT,
            confianza REAL,
            nitidez REAL,
            area_bbox REAL,
            score REAL,
            nombre_imagen TEXT,
            ruta_imagen TEXT
        )
    """)

    cursor.execute("DELETE FROM detecciones")
    cursor.execute("DELETE FROM sqlite_sequence WHERE name='detecciones'")

    conn.commit()
    conn.close()
    print("Base de datos limpiada correctamente.")

def limpiar_imagenes():
    if os.path.exists(CARPETA_IMAGENES):
        shutil.rmtree(CARPETA_IMAGENES, onerror=quitar_solo_lectura)

    os.makedirs(CARPETA_IMAGENES, exist_ok=True)
    print("Carpeta de imágenes limpiada correctamente.")

def limpiar_reportes():
    for archivo in ARCHIVOS_REPORTES:
        if os.path.exists(archivo):
            try:
                os.remove(archivo)
                print(f"Reporte eliminado: {archivo}")
            except PermissionError:
                print(f"No se pudo eliminar porque está abierto: {archivo}")

def main():
    print("Limpiando FAUNAVISION...")
    print(f"Ruta usada: {BASE_DIR}")
    limpiar_base_datos()
    limpiar_imagenes()
    limpiar_reportes()
    print("Limpieza completada. El sistema quedó como nuevo.")

if __name__ == "__main__":
    main()
