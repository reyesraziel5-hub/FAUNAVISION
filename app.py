from collections import Counter, defaultdict
from pathlib import Path
import json
import os
import sqlite3
import time

from flask import Flask, Response, jsonify, render_template, send_file

BASE_DIR = Path(__file__).resolve().parent
SALIDAS_DIR = BASE_DIR / "salidas_faunavision"
CAPTURAS_DIR = SALIDAS_DIR / "capturas_animales"
DB_PATH = SALIDAS_DIR / "historial_animales.db"
CONFIG_PATH = BASE_DIR / "config.json"

# El motor de detección publica la vista en RAM para no escribir continuamente
# sobre la microSD. Si /dev/shm no existe, se usa la carpeta del proyecto.
RUNTIME_DIR = Path("/dev/shm") if Path("/dev/shm").is_dir() else SALIDAS_DIR
LIVE_FRAME_PATH = RUNTIME_DIR / "faunavision_live.jpg"
LIVE_STATUS_PATH = RUNTIME_DIR / "faunavision_status.json"

SALIDAS_DIR.mkdir(exist_ok=True)
CAPTURAS_DIR.mkdir(exist_ok=True)

app = Flask(__name__)


def load_config():
    default = {
        "location": "Molino de Flores Nezahualcóyotl, Texcoco, Estado de México",
        "web_host": "0.0.0.0",
        "web_port": 5000,
    }
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                default.update(data)
        except Exception:
            pass
    return default


def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.row_factory = sqlite3.Row
    return conn


def resolver_ruta_imagen(ruta_guardada="", nombre_imagen=""):
    candidatos = []

    if ruta_guardada:
        ruta = Path(str(ruta_guardada))
        if ruta.is_absolute():
            candidatos.append(ruta)
        else:
            candidatos.append(BASE_DIR / ruta)

    if nombre_imagen:
        candidatos.append(CAPTURAS_DIR / str(nombre_imagen))

    for candidato in candidatos:
        if candidato.exists():
            return candidato.resolve()

    return None


def init_db():
    conn = get_conn()
    conn.execute(
        """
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
        """
    )

    # Convierte rutas antiguas de Windows a rutas relativas y portables cuando
    # la imagen correspondiente existe dentro de la carpeta del proyecto.
    rows = conn.execute(
        "SELECT id, nombre_imagen, ruta_imagen FROM detecciones"
    ).fetchall()
    for row in rows:
        ruta_real = resolver_ruta_imagen(row["ruta_imagen"], row["nombre_imagen"])
        if ruta_real:
            ruta_relativa = os.path.relpath(ruta_real, BASE_DIR)
            if row["ruta_imagen"] != ruta_relativa:
                conn.execute(
                    "UPDATE detecciones SET ruta_imagen = ? WHERE id = ?",
                    (ruta_relativa, row["id"]),
                )

    conn.commit()
    conn.close()


def registros(limit=None):
    init_db()
    conn = get_conn()
    consulta = """
        SELECT id, fecha, hora, animal, confianza, nitidez, area_bbox, score,
               nombre_imagen, ruta_imagen
        FROM detecciones
        ORDER BY id DESC
    """
    if limit:
        consulta += " LIMIT ?"
        rows = conn.execute(consulta, (limit,)).fetchall()
    else:
        rows = conn.execute(consulta).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def resumen_data():
    rows = registros()
    total = len(rows)
    conteo = Counter((row.get("animal") or "desconocido") for row in rows)
    prom_conf = 0.0
    if rows:
        prom_conf = sum(float(row.get("confianza") or 0) for row in rows) / len(rows)

    ultimo = rows[0] if rows else None
    por_fecha = defaultdict(int)
    por_hora = defaultdict(int)

    for row in rows:
        por_fecha[row.get("fecha") or "Sin fecha"] += 1
        hora = (row.get("hora") or "00:00")[:2] + ":00"
        por_hora[hora] += 1

    return {
        "total": total,
        "conteo": dict(conteo),
        "animal_mas_detectado": conteo.most_common(1)[0][0] if conteo else "Sin registros",
        "confianza_promedio": round(prom_conf, 2),
        "ultimo": ultimo,
        "por_fecha": dict(sorted(por_fecha.items())),
        "por_hora": dict(sorted(por_hora.items())),
    }


def estado_motor():
    default = {
        "activo": False,
        "estado": "Motor de detección detenido",
        "animal": "Sin detección",
        "confianza": 0.0,
        "actualizado": None,
    }

    if not LIVE_STATUS_PATH.exists():
        return default

    try:
        data = json.loads(LIVE_STATUS_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            default.update(data)

        # Si no se actualiza durante varios segundos, se considera detenido.
        marca = float(default.get("timestamp") or 0)
        if marca and time.time() - marca > 10:
            default["activo"] = False
            default["estado"] = "Motor de detección sin respuesta"
    except Exception:
        pass

    return default


def generar_video():
    """Entrega por MJPEG el último frame publicado por el motor Picamera2."""
    while True:
        try:
            if LIVE_FRAME_PATH.exists():
                frame = LIVE_FRAME_PATH.read_bytes()
                if frame:
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        b"Cache-Control: no-cache, no-store, must-revalidate\r\n\r\n"
                        + frame
                        + b"\r\n"
                    )
        except (OSError, PermissionError):
            pass

        time.sleep(0.18)


@app.context_processor
def inject_globals():
    cfg = load_config()
    return {
        "location_name": cfg["location"],
        "total_registros": resumen_data()["total"],
    }


@app.route("/")
def index():
    return render_template("index.html", resumen=resumen_data(), ultimos=registros(6))


@app.route("/monitoreo")
def monitoreo():
    return render_template(
        "monitoreo.html",
        ultimos=registros(5),
        estado=estado_motor(),
    )


@app.route("/fotografias")
def fotografias():
    return render_template("fotografias.html", registros=registros())


@app.route("/resumen")
def resumen():
    return render_template("resumen.html", resumen=resumen_data(), registros=registros(20))


@app.route("/molino")
def molino():
    molino_imgs = [
        "entrada_molino.png",
        "paisaje_molino.png",
        "arquitectura_molino.png",
        "ruinas_molino.png",
        "capilla_molino.png",
        "puerta_molino.png",
        "patio_molino.png",
    ]
    return render_template("molino.html", molino_imgs=molino_imgs)


@app.route("/arquitectura")
def arquitectura():
    return render_template("arquitectura.html")


@app.route("/reportes")
def reportes():
    excel = SALIDAS_DIR / "historial_animales_exportado.xlsx"
    word = SALIDAS_DIR / "reporte_animales_exportado.docx"
    return render_template("reportes.html", excel=excel.exists(), word=word.exists())


@app.route("/video_feed")
def video_feed():
    return Response(
        generar_video(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


@app.route("/api/estado")
def api_estado():
    return jsonify(estado_motor())


@app.route("/api/resumen")
def api_resumen():
    return jsonify(resumen_data())


@app.route("/api/registros")
def api_registros():
    return jsonify(registros(50))


@app.route("/captura/<int:id_reg>")
def captura(id_reg):
    init_db()
    conn = get_conn()
    row = conn.execute(
        "SELECT ruta_imagen, nombre_imagen FROM detecciones WHERE id = ?",
        (id_reg,),
    ).fetchone()
    conn.close()

    if not row:
        return "Imagen no encontrada", 404

    ruta = resolver_ruta_imagen(row["ruta_imagen"], row["nombre_imagen"])
    if not ruta:
        return "Imagen no encontrada", 404

    return send_file(ruta)


@app.route("/download/<tipo>")
def download(tipo):
    archivos = {
        "excel": SALIDAS_DIR / "historial_animales_exportado.xlsx",
        "word": SALIDAS_DIR / "reporte_animales_exportado.docx",
    }
    path = archivos.get(tipo)
    if not path or not path.exists():
        return "Reporte no disponible todavía", 404
    return send_file(path, as_attachment=True)


if __name__ == "__main__":
    init_db()
    cfg = load_config()
    host = str(cfg.get("web_host", "0.0.0.0"))
    port = int(cfg.get("web_port", 5000))

    print("=" * 60)
    print("FAUNAVISION WEB")
    print(f"Servidor iniciado en puerto {port}")
    print("Desde otro equipo de la misma red usa:")
    print(f"http://IP_DE_LA_RASPBERRY:{port}")
    print("Para conocer la IP: hostname -I")
    print("=" * 60)

    app.run(
        host=host,
        port=port,
        debug=False,
        threaded=True,
        use_reloader=False,
    )
