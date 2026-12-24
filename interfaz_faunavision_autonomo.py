import cv2
import json
import os
import time
import sqlite3
import threading
import queue
from datetime import datetime
from tkinter import Tk, Label, Button, Entry, StringVar, Frame
from tkinter import LEFT, RIGHT, BOTH, Y, X
from tkinter import ttk
from PIL import Image, ImageTk
from ultralytics import YOLO
from picamera2 import Picamera2

try:
    from libcamera import controls as libcamera_controls
except ImportError:
    libcamera_controls = None

# =====================================
# CONFIGURACIÓN GENERAL
# =====================================
NOMBRE_PROYECTO = "FAUNAVISION"

# Todas las salidas se guardan dentro de la misma carpeta donde está este archivo.
# Así la interfaz, la web, la base de datos, las fotos y los reportes usan la misma ruta.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CARPETA_BASE = os.path.join(BASE_DIR, "salidas_faunavision")
CARPETA_IMAGENES = os.path.join(CARPETA_BASE, "capturas_animales")
RUTA_DB = os.path.join(CARPETA_BASE, "historial_animales.db")
RUTA_EXCEL = os.path.join(CARPETA_BASE, "historial_animales_exportado.xlsx")
RUTA_WORD = os.path.join(CARPETA_BASE, "reporte_animales_exportado.docx")
RUTA_MODELO = os.path.join(BASE_DIR, "yolov8n.pt")

# Activa/desactiva exportación automática después de cada nuevo registro
EXPORTAR_REPORTES_AUTOMATICAMENTE = True
EXPORT_LOCK = threading.Lock()

os.makedirs(CARPETA_BASE, exist_ok=True)
os.makedirs(CARPETA_IMAGENES, exist_ok=True)

# Cámara CSI conectada directamente a la Raspberry Pi 4.
# Picamera2 evita depender de una cámara IP o de VideoCapture.
CAMERA_LABEL = "Raspberry Pi Camera / Picamera2"
CAMERA_WIDTH = 1280
CAMERA_HEIGHT = 720
CAMERA_WARMUP_SECONDS = 2.0

# La vista web se publica en RAM para evitar escrituras constantes en la microSD.
RUNTIME_DIR = "/dev/shm" if os.path.isdir("/dev/shm") else CARPETA_BASE
LIVE_FRAME_PATH = os.path.join(RUNTIME_DIR, "faunavision_live.jpg")
LIVE_STATUS_PATH = os.path.join(RUNTIME_DIR, "faunavision_status.json")
WEB_FRAME_INTERVAL = 0.20

ANIMALES = {
    "dog", "cat", "bird", "horse", "sheep", "cow"
}

CONFIANZA_MINIMA = 0.70
INTERVALO_SEGUNDOS = 5
FOTOS_RAFAGA = 10
PAUSA_RAFAGA = 0.01

DETECTAR_CADA_N_FRAMES = 5
IMG_SIZE_YOLO = 640

# =====================================
# MODELO YOLO
# =====================================
model = YOLO(RUTA_MODELO if os.path.exists(RUTA_MODELO) else "yolov8n.pt")


def resolver_ruta_imagen(ruta_guardada="", nombre_imagen=""):
    """Devuelve una ruta real y portable para capturas antiguas o nuevas."""
    candidatos = []

    if ruta_guardada:
        if os.path.isabs(str(ruta_guardada)):
            candidatos.append(str(ruta_guardada))
        else:
            candidatos.append(os.path.join(BASE_DIR, str(ruta_guardada)))

    if nombre_imagen:
        candidatos.append(os.path.join(CARPETA_IMAGENES, str(nombre_imagen)))

    for candidato in candidatos:
        if os.path.exists(candidato):
            return os.path.abspath(candidato)

    return ""


def ruta_relativa_proyecto(ruta):
    return os.path.relpath(os.path.abspath(ruta), BASE_DIR)


def publicar_estado_web(activo, estado, animal="Sin detección", confianza=0.0):
    datos = {
        "activo": bool(activo),
        "estado": str(estado),
        "animal": str(animal or "Sin detección"),
        "confianza": float(confianza or 0.0),
        "actualizado": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "timestamp": time.time(),
    }
    temporal = LIVE_STATUS_PATH + ".tmp"
    try:
        with open(temporal, "w", encoding="utf-8") as archivo:
            json.dump(datos, archivo, ensure_ascii=False)
        os.replace(temporal, LIVE_STATUS_PATH)
    except OSError:
        pass


def publicar_frame_web(frame):
    """Publica un JPEG ligero en /dev/shm para la página Flask."""
    if frame is None:
        return

    try:
        alto, ancho = frame.shape[:2]
        if ancho > 960:
            escala = 960.0 / ancho
            frame_web = cv2.resize(frame, (960, max(1, int(alto * escala))))
        else:
            frame_web = frame

        ok, buffer = cv2.imencode(
            ".jpg",
            frame_web,
            [int(cv2.IMWRITE_JPEG_QUALITY), 72],
        )
        if not ok:
            return

        temporal = LIVE_FRAME_PATH + ".tmp"
        with open(temporal, "wb") as archivo:
            archivo.write(buffer.tobytes())
        os.replace(temporal, LIVE_FRAME_PATH)
    except (OSError, cv2.error):
        pass

# =====================================
# BASE DE DATOS
# =====================================
def inicializar_db():
    conn = sqlite3.connect(RUTA_DB, check_same_thread=False, timeout=5)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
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

    # Repara automáticamente rutas de Windows al mover el proyecto a Raspberry Pi.
    cursor.execute("SELECT id, nombre_imagen, ruta_imagen FROM detecciones")
    for id_reg, nombre_imagen, ruta_guardada in cursor.fetchall():
        ruta_real = resolver_ruta_imagen(ruta_guardada, nombre_imagen)
        if ruta_real:
            ruta_relativa = ruta_relativa_proyecto(ruta_real)
            if ruta_guardada != ruta_relativa:
                cursor.execute(
                    "UPDATE detecciones SET ruta_imagen = ? WHERE id = ?",
                    (ruta_relativa, id_reg),
                )

    conn.commit()
    return conn


def guardar_deteccion_db(conn, animal, confianza, nitidez, area_bbox, score, nombre_imagen, ruta_imagen):
    ahora = datetime.now()
    fecha = ahora.strftime("%Y-%m-%d")
    hora = ahora.strftime("%H:%M:%S")

    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO detecciones (
            fecha, hora, animal, confianza, nitidez, area_bbox,
            score, nombre_imagen, ruta_imagen
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        fecha,
        hora,
        animal,
        float(confianza),
        float(nitidez),
        float(area_bbox),
        float(score),
        nombre_imagen,
        ruta_relativa_proyecto(ruta_imagen)
    ))

    conn.commit()
    return cursor.lastrowid


def obtener_total_detecciones(conn):
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM detecciones")
    total = cursor.fetchone()[0]
    return total


def obtener_registros(conn):
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, fecha, hora, animal, confianza, nitidez, score, nombre_imagen, ruta_imagen
        FROM detecciones
        ORDER BY id DESC
        LIMIT 300
    """)
    return cursor.fetchall()

def obtener_registros_reporte():
    """
    Obtiene todos los registros para generar reportes Excel y Word.
    Usa una conexión independiente para evitar problemas con hilos.
    """
    if not os.path.exists(RUTA_DB):
        return []

    conn = sqlite3.connect(RUTA_DB, timeout=5)
    conn.execute("PRAGMA busy_timeout=5000")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, fecha, hora, animal, confianza, nitidez, area_bbox, score, nombre_imagen, ruta_imagen
        FROM detecciones
        ORDER BY id ASC
    """)

    registros = cursor.fetchall()
    conn.close()
    return registros


def exportar_sqlite_a_excel(registros):
    if not registros:
        print("[REPORTE] No hay registros para exportar a Excel.")
        return

    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.worksheet.table import Table, TableStyleInfo
    except ImportError:
        print("[REPORTE] Falta instalar openpyxl. Ejecuta: pip install openpyxl")
        return

    wb = Workbook()
    ws = wb.active
    ws.title = "Historial"

    encabezados = [
        "ID",
        "Fecha",
        "Hora",
        "Animal detectado",
        "Confianza",
        "Nitidez",
        "Área BBox",
        "Score",
        "Nombre de imagen",
        "Ruta de imagen"
    ]
    ws.append(encabezados)

    fill = PatternFill("solid", fgColor="1F4E78")
    font = Font(color="FFFFFF", bold=True)
    align_center = Alignment(horizontal="center", vertical="center")
    thin = Side(style="thin", color="D9D9D9")

    for cell in ws[1]:
        cell.fill = fill
        cell.font = font
        cell.alignment = align_center
        cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for fila in registros:
        ws.append(fila)

    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for cell in row:
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
            if cell.column in [1, 2, 3, 5, 6, 7, 8]:
                cell.alignment = align_center
            else:
                cell.alignment = Alignment(vertical="center")

    anchos = {
        "A": 8,
        "B": 14,
        "C": 12,
        "D": 20,
        "E": 12,
        "F": 12,
        "G": 14,
        "H": 12,
        "I": 30,
        "J": 55,
    }

    for col, ancho in anchos.items():
        ws.column_dimensions[col].width = ancho

    if ws.max_row >= 2:
        tabla = Table(displayName="TablaHistorialAnimales", ref=f"A1:J{ws.max_row}")
        estilo = TableStyleInfo(
            name="TableStyleMedium9",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False
        )
        tabla.tableStyleInfo = estilo
        ws.add_table(tabla)

    wb.save(RUTA_EXCEL)
    print(f"[REPORTE] Excel actualizado: {RUTA_EXCEL}")


def exportar_sqlite_a_word(registros):
    if not registros:
        print("[REPORTE] No hay registros para exportar a Word.")
        return

    try:
        from docx import Document
        from docx.shared import Inches
    except ImportError:
        print("[REPORTE] Falta instalar python-docx. Ejecuta: pip install python-docx")
        return

    doc = Document()
    doc.add_heading("Reporte de detección de animales", 0)
    doc.add_paragraph("Documento generado automáticamente desde la base de datos SQLite.")
    doc.add_paragraph(f"Total de registros exportados: {len(registros)}")
    doc.add_paragraph("=" * 70)

    for fila in registros:
        id_reg, fecha, hora, animal, confianza, nitidez, area_bbox, score, nombre_imagen, ruta_imagen = fila

        doc.add_heading(f"Detección #{id_reg}: {animal}", level=1)
        doc.add_paragraph(f"Fecha: {fecha}")
        doc.add_paragraph(f"Hora: {hora}")
        doc.add_paragraph(f"Animal detectado: {animal}")
        doc.add_paragraph(f"Confianza: {confianza:.2f}")
        doc.add_paragraph(f"Nitidez: {nitidez:.2f}")
        doc.add_paragraph(f"Área BBox: {area_bbox:.2f}")
        doc.add_paragraph(f"Score final: {score:.4f}")
        doc.add_paragraph(f"Nombre de imagen: {nombre_imagen}")

        ruta_real = resolver_ruta_imagen(ruta_imagen, nombre_imagen)
        if ruta_real:
            doc.add_paragraph("Imagen registrada:")
            try:
                doc.add_picture(ruta_real, width=Inches(4.8))
            except Exception as e:
                doc.add_paragraph(f"No se pudo insertar la imagen: {e}")
        else:
            doc.add_paragraph("Imagen no encontrada en la ruta registrada.")

        doc.add_paragraph("-" * 70)

    doc.save(RUTA_WORD)
    print(f"[REPORTE] Word actualizado: {RUTA_WORD}")


def exportar_reportes_automaticos():
    """
    Exporta Excel y Word en segundo plano después de cada nuevo registro.
    Usa lock para evitar varias exportaciones simultáneas si se detectan eventos seguidos.
    """
    if not EXPORTAR_REPORTES_AUTOMATICAMENTE:
        return

    def worker():
        if not EXPORT_LOCK.acquire(blocking=False):
            print("[REPORTE] Ya hay una exportación en proceso. Se omite esta ejecución.")
            return

        try:
            registros = obtener_registros_reporte()

            if not registros:
                print("[REPORTE] No hay registros para exportar.")
                return

            exportar_sqlite_a_excel(registros)
            exportar_sqlite_a_word(registros)
            print("[REPORTE] Reportes actualizados automáticamente.")
        except Exception as e:
            print(f"[REPORTE] Error al exportar reportes automáticamente: {e}")
        finally:
            EXPORT_LOCK.release()

    threading.Thread(target=worker, daemon=True).start()

# =====================================
# FUNCIONES DE VISIÓN
# =====================================
class CamaraRaspberryPi:
    """Adaptador mínimo para usar Picamera2 con la lógica existente."""

    def __init__(self):
        self.camera = None
        self.abierta = False

    def open(self):
        try:
            self.camera = Picamera2()
            config = self.camera.create_video_configuration(
                main={
                    "size": (CAMERA_WIDTH, CAMERA_HEIGHT),
                    "format": "RGB888",
                },
                buffer_count=4,
            )
            self.camera.configure(config)

            # Camera Module 3 admite autofoco continuo. Si se conecta otra
            # cámara sin AF, el bloque se ignora sin detener el sistema.
            if libcamera_controls is not None:
                try:
                    self.camera.set_controls(
                        {"AfMode": libcamera_controls.AfModeEnum.Continuous}
                    )
                except Exception:
                    pass

            self.camera.start()
            time.sleep(CAMERA_WARMUP_SECONDS)
            self.abierta = True
            return True
        except Exception as exc:
            print(f"[CAMARA] No se pudo iniciar Picamera2: {exc}")
            self.release()
            return False

    def read(self):
        if not self.abierta or self.camera is None:
            return False, None

        try:
            frame_rgb = self.camera.capture_array("main")
            # El resto de FAUNAVISION trabaja con imágenes BGR de OpenCV.
            frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
            return True, frame_bgr
        except Exception as exc:
            print(f"[CAMARA] Error capturando frame: {exc}")
            return False, None

    def release(self):
        if self.camera is not None:
            try:
                self.camera.stop()
            except Exception:
                pass
            try:
                self.camera.close()
            except Exception:
                pass
        self.camera = None
        self.abierta = False


def abrir_camara():
    cap = CamaraRaspberryPi()
    if not cap.open():
        return None
    return cap


def calcular_nitidez(imagen):
    gris = cv2.cvtColor(imagen, cv2.COLOR_BGR2GRAY)
    return cv2.Laplacian(gris, cv2.CV_64F).var()


def detectar_mejor_animal(frame):
    results = model(frame, verbose=False, imgsz=IMG_SIZE_YOLO, conf=CONFIANZA_MINIMA, device="cpu")

    mejor_animal = None
    mejor_confianza = 0.0
    mejor_box = None
    mejor_area = 0.0

    for result in results:
        for box in result.boxes:
            clase_id = int(box.cls[0])
            confianza = float(box.conf[0])
            nombre = result.names[clase_id]

            if nombre in ANIMALES and confianza >= CONFIANZA_MINIMA:
                x1, y1, x2, y2 = map(float, box.xyxy[0])
                area = max(0.0, (x2 - x1) * (y2 - y1))

                if confianza > mejor_confianza:
                    mejor_confianza = confianza
                    mejor_animal = nombre
                    mejor_box = box
                    mejor_area = area

    return mejor_animal, mejor_confianza, mejor_box, mejor_area


def dibujar_deteccion(frame, animal, confianza, box):
    if animal and box is not None:
        x1, y1, x2, y2 = map(int, box.xyxy[0])

        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 120), 2)

        texto = f"{animal.upper()} {confianza:.2f}"
        cv2.putText(
            frame,
            texto,
            (x1, max(y1 - 10, 25)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (0, 255, 120),
            2
        )

    return frame


def capturar_mejor_de_rafaga(cap):
    candidatos = []

    for _ in range(FOTOS_RAFAGA):
        ret, frame = cap.read()

        if not ret:
            continue

        animal, confianza, box, area = detectar_mejor_animal(frame)

        if animal:
            nitidez = calcular_nitidez(frame)

            nitidez_norm = min(nitidez / 1000.0, 1.0)
            area_norm = min(area / 50000.0, 1.0)

            score = (0.5 * confianza) + (0.4 * nitidez_norm) + (0.1 * area_norm)

            candidatos.append({
                "frame": frame.copy(),
                "animal": animal,
                "confianza": confianza,
                "nitidez": nitidez,
                "area": area,
                "score": score,
                "box": box
            })

        time.sleep(PAUSA_RAFAGA)

    if not candidatos:
        return None

    return max(candidatos, key=lambda x: x["score"])


def guardar_evento(conn, mejor):
    ahora = datetime.now()
    fecha_hora_archivo = ahora.strftime("%Y-%m-%d_%H-%M-%S")

    nombre_base = f"{mejor['animal']}_{fecha_hora_archivo}.jpg"
    ruta_imagen = os.path.join(CARPETA_IMAGENES, nombre_base)

    mejor["frame"] = dibujar_deteccion(
        mejor["frame"],
        mejor["animal"],
        mejor["confianza"],
        mejor["box"]
    )

    cv2.imwrite(ruta_imagen, mejor["frame"])

    id_evento = guardar_deteccion_db(
        conn=conn,
        animal=mejor["animal"],
        confianza=mejor["confianza"],
        nitidez=mejor["nitidez"],
        area_bbox=mejor["area"],
        score=mejor["score"],
        nombre_imagen=nombre_base,
        ruta_imagen=ruta_imagen
    )

    nombre_final = f"{id_evento:03d}_{mejor['animal']}_{fecha_hora_archivo}.jpg"
    ruta_final = os.path.join(CARPETA_IMAGENES, nombre_final)

    if os.path.exists(ruta_imagen):
        os.replace(ruta_imagen, ruta_final)

        cursor = conn.cursor()
        cursor.execute("""
            UPDATE detecciones
            SET nombre_imagen = ?, ruta_imagen = ?
            WHERE id = ?
        """, (nombre_final, ruta_relativa_proyecto(ruta_final), id_evento))
        conn.commit()

    return id_evento, nombre_final, ruta_final

# =====================================
# INTERFAZ GRÁFICA
# =====================================
class FaunaVisionApp:
    def __init__(self, root):
        self.root = root
        self.root.title("FAUNAVISION - Cámara de detección")
        self.root.geometry("1280x760")
        self.root.configure(bg="#08110d")

        self.conn = inicializar_db()
        self.cap = None
        self.running = False
        self.hilo = None

        self.ultimo_guardado = 0.0
        self.contador_frames = 0
        self.ultimo_frame_web = 0.0

        publicar_estado_web(False, "Sistema detenido")

        self.frame_queue = queue.Queue(maxsize=1)
        self.preview_queue = queue.Queue(maxsize=1)

        self.camera_source_var = StringVar(value=CAMERA_LABEL)
        self.estado_var = StringVar(value="Sistema detenido")
        self.animal_var = StringVar(value="Sin detección")
        self.confianza_var = StringVar(value="0.00")
        self.nitidez_var = StringVar(value="0.00")
        self.score_var = StringVar(value="0.0000")
        self.total_var = StringVar(value=str(obtener_total_detecciones(self.conn)))

        self.crear_estilos()
        self.crear_interfaz()
        self.actualizar_video_ui()
        self.cargar_registros()

    def crear_estilos(self):
        style = ttk.Style()
        style.theme_use("clam")

        style.configure(
            "TNotebook",
            background="#08110d",
            borderwidth=0
        )

        style.configure(
            "TNotebook.Tab",
            background="#102018",
            foreground="#d8ffe8",
            padding=[18, 8],
            font=("DejaVu Sans", 10, "bold")
        )

        style.map(
            "TNotebook.Tab",
            background=[("selected", "#1dbf73")],
            foreground=[("selected", "#ffffff")]
        )

        style.configure(
            "Treeview",
            background="#07100c",
            foreground="#ffffff",
            fieldbackground="#07100c",
            rowheight=28,
            font=("DejaVu Sans", 9)
        )

        style.configure(
            "Treeview.Heading",
            background="#0c1b14",
            foreground="#47ff9a",
            font=("DejaVu Sans", 9, "bold")
        )

    def crear_interfaz(self):
        encabezado = Frame(self.root, bg="#0c1b14", height=80)
        encabezado.pack(fill=X)

        titulo = Label(
            encabezado,
            text="FAUNAVISION",
            bg="#0c1b14",
            fg="#47ff9a",
            font=("DejaVu Sans", 28, "bold")
        )
        titulo.pack(side=LEFT, padx=25, pady=15)

        subtitulo = Label(
            encabezado,
            text="Sistema de monitoreo inteligente de fauna",
            bg="#0c1b14",
            fg="#d8ffe8",
            font=("DejaVu Sans", 12)
        )
        subtitulo.pack(side=LEFT, padx=10, pady=28)

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=BOTH, expand=True, padx=18, pady=18)

        self.tab_monitoreo = Frame(self.notebook, bg="#08110d")
        self.tab_registros = Frame(self.notebook, bg="#08110d")

        self.notebook.add(self.tab_monitoreo, text="Monitoreo en vivo")
        self.notebook.add(self.tab_registros, text="Registros de animales")

        self.crear_tab_monitoreo()
        self.crear_tab_registros()

    def crear_tab_monitoreo(self):
        contenedor = Frame(self.tab_monitoreo, bg="#08110d")
        contenedor.pack(fill=BOTH, expand=True)

        panel_video = Frame(contenedor, bg="#000000", width=800, height=580)
        panel_video.pack(side=LEFT, fill=BOTH, expand=True)

        self.video_label = Label(
            panel_video,
            bg="#000000",
            borderwidth=0,
            highlightthickness=0
        )
        self.video_label.pack(fill=BOTH, expand=True)

        panel_datos = Frame(contenedor, bg="#102018", width=380)
        panel_datos.pack(side=RIGHT, fill=Y, padx=(18, 0))

        Label(
            panel_datos,
            text="Panel de control",
            bg="#102018",
            fg="#47ff9a",
            font=("DejaVu Sans", 18, "bold")
        ).pack(anchor="w", padx=18, pady=(18, 10))

        Label(
            panel_datos,
            text="Cámara conectada",
            bg="#102018",
            fg="#d8ffe8",
            font=("DejaVu Sans", 10)
        ).pack(anchor="w", padx=18)

        self.camera_entry = Entry(
            panel_datos,
            textvariable=self.camera_source_var,
            bg="#07100c",
            fg="#ffffff",
            insertbackground="#ffffff",
            relief="flat",
            font=("DejaVu Sans Mono", 10),
            state="readonly",
            readonlybackground="#07100c"
        )
        self.camera_entry.pack(fill=X, padx=18, pady=(4, 14), ipady=7)

        self.boton_iniciar = Button(
            panel_datos,
            text="Iniciar monitoreo",
            bg="#1dbf73",
            fg="#ffffff",
            activebackground="#169e5f",
            relief="flat",
            font=("DejaVu Sans", 11, "bold"),
            command=self.iniciar
        )
        self.boton_iniciar.pack(fill=X, padx=18, pady=5, ipady=8)

        self.boton_detener = Button(
            panel_datos,
            text="Detener monitoreo",
            bg="#b83232",
            fg="#ffffff",
            activebackground="#8f2525",
            relief="flat",
            font=("DejaVu Sans", 11, "bold"),
            command=self.detener
        )
        self.boton_detener.pack(fill=X, padx=18, pady=5, ipady=8)

        self.agregar_tarjeta(panel_datos, "Estado", self.estado_var)
        self.agregar_tarjeta(panel_datos, "Último animal", self.animal_var)
        self.agregar_tarjeta(panel_datos, "Confianza", self.confianza_var)
        self.agregar_tarjeta(panel_datos, "Nitidez", self.nitidez_var)
        self.agregar_tarjeta(panel_datos, "Score", self.score_var)
        self.agregar_tarjeta(panel_datos, "Total de eventos", self.total_var)

        Label(
            panel_datos,
            text="Última captura",
            bg="#102018",
            fg="#d8ffe8",
            font=("DejaVu Sans", 11, "bold")
        ).pack(anchor="w", padx=18, pady=(15, 5))

        self.preview_label = Label(
            panel_datos,
            bg="#07100c",
            fg="#6cffb3",
            text="Sin imagen",
            width=28,
            height=8
        )
        self.preview_label.pack(fill=X, padx=18, pady=(0, 18))

    def crear_tab_registros(self):
        contenedor = Frame(self.tab_registros, bg="#08110d")
        contenedor.pack(fill=BOTH, expand=True)

        panel_tabla = Frame(contenedor, bg="#102018")
        panel_tabla.pack(side=LEFT, fill=BOTH, expand=True, padx=(0, 14))

        panel_detalle = Frame(contenedor, bg="#102018", width=380)
        panel_detalle.pack(side=RIGHT, fill=Y)

        Label(
            panel_tabla,
            text="Historial de detecciones",
            bg="#102018",
            fg="#47ff9a",
            font=("DejaVu Sans", 18, "bold")
        ).pack(anchor="w", padx=18, pady=(18, 8))

        boton_actualizar = Button(
            panel_tabla,
            text="Actualizar registros",
            bg="#1dbf73",
            fg="#ffffff",
            activebackground="#169e5f",
            relief="flat",
            font=("DejaVu Sans", 10, "bold"),
            command=self.cargar_registros
        )
        boton_actualizar.pack(anchor="w", padx=18, pady=(0, 12), ipadx=12, ipady=6)

        columnas = ("id", "fecha", "hora", "animal", "confianza", "nitidez", "score", "imagen")

        self.tabla_registros = ttk.Treeview(
            panel_tabla,
            columns=columnas,
            show="headings",
            height=18
        )

        self.tabla_registros.heading("id", text="ID")
        self.tabla_registros.heading("fecha", text="Fecha")
        self.tabla_registros.heading("hora", text="Hora")
        self.tabla_registros.heading("animal", text="Animal")
        self.tabla_registros.heading("confianza", text="Confianza")
        self.tabla_registros.heading("nitidez", text="Nitidez")
        self.tabla_registros.heading("score", text="Score")
        self.tabla_registros.heading("imagen", text="Imagen")

        self.tabla_registros.column("id", width=50, anchor="center")
        self.tabla_registros.column("fecha", width=100, anchor="center")
        self.tabla_registros.column("hora", width=90, anchor="center")
        self.tabla_registros.column("animal", width=100, anchor="center")
        self.tabla_registros.column("confianza", width=90, anchor="center")
        self.tabla_registros.column("nitidez", width=100, anchor="center")
        self.tabla_registros.column("score", width=90, anchor="center")
        self.tabla_registros.column("imagen", width=240, anchor="w")

        self.tabla_registros.pack(fill=BOTH, expand=True, padx=18, pady=(0, 18))
        self.tabla_registros.bind("<<TreeviewSelect>>", self.seleccionar_registro)

        Label(
            panel_detalle,
            text="Detalle del evento",
            bg="#102018",
            fg="#47ff9a",
            font=("DejaVu Sans", 18, "bold")
        ).pack(anchor="w", padx=18, pady=(18, 12))

        self.detalle_var = StringVar(value="Selecciona un registro para ver sus datos.")
        self.detalle_label = Label(
            panel_detalle,
            textvariable=self.detalle_var,
            bg="#07100c",
            fg="#ffffff",
            justify="left",
            anchor="nw",
            wraplength=330,
            font=("DejaVu Sans", 10),
            height=10
        )
        self.detalle_label.pack(fill=X, padx=18, pady=(0, 14), ipady=8)

        Label(
            panel_detalle,
            text="Imagen del registro",
            bg="#102018",
            fg="#d8ffe8",
            font=("DejaVu Sans", 11, "bold")
        ).pack(anchor="w", padx=18, pady=(5, 5))

        self.registro_preview_label = Label(
            panel_detalle,
            bg="#07100c",
            fg="#6cffb3",
            text="Sin imagen",
            width=360,
            height=260,
            borderwidth=0,
            highlightthickness=0
        )
        self.registro_preview_label.pack(padx=18, pady=(0, 18))

    def agregar_tarjeta(self, parent, titulo, variable):
        frame = Frame(parent, bg="#07100c")
        frame.pack(fill=X, padx=18, pady=6)

        Label(
            frame,
            text=titulo,
            bg="#07100c",
            fg="#9fd8b8",
            font=("DejaVu Sans", 9)
        ).pack(anchor="w", padx=10, pady=(6, 0))

        Label(
            frame,
            textvariable=variable,
            bg="#07100c",
            fg="#ffffff",
            font=("DejaVu Sans", 14, "bold")
        ).pack(anchor="w", padx=10, pady=(0, 8))

    def cargar_registros(self):
        for item in self.tabla_registros.get_children():
            self.tabla_registros.delete(item)

        registros = obtener_registros(self.conn)

        for fila in registros:
            id_reg, fecha, hora, animal, confianza, nitidez, score, nombre_imagen, ruta_imagen = fila

            self.tabla_registros.insert(
                "",
                "end",
                values=(
                    id_reg,
                    fecha,
                    hora,
                    animal,
                    f"{confianza:.2f}",
                    f"{nitidez:.2f}",
                    f"{score:.4f}",
                    nombre_imagen
                ),
                tags=(ruta_imagen,)
            )

        self.total_var.set(str(obtener_total_detecciones(self.conn)))

    def seleccionar_registro(self, event):
        seleccionado = self.tabla_registros.selection()

        if not seleccionado:
            return

        item = seleccionado[0]
        valores = self.tabla_registros.item(item, "values")
        tags = self.tabla_registros.item(item, "tags")

        if not valores:
            return

        ruta_imagen = tags[0] if tags else ""

        texto_detalle = (
            f"ID: {valores[0]}\n"
            f"Fecha: {valores[1]}\n"
            f"Hora: {valores[2]}\n"
            f"Animal: {valores[3]}\n"
            f"Confianza: {valores[4]}\n"
            f"Nitidez: {valores[5]}\n"
            f"Score: {valores[6]}\n"
            f"Imagen: {valores[7]}\n\n"
            f"Ruta:\n{ruta_imagen}"
        )

        self.detalle_var.set(texto_detalle)
        self.mostrar_imagen_registro(ruta_imagen)

    def mostrar_imagen_registro(self, ruta_imagen):
        ruta_real = resolver_ruta_imagen(ruta_imagen)
        if not ruta_real:
            self.registro_preview_label.configure(image="", text="Imagen no encontrada")
            return

        try:
            img = Image.open(ruta_real).convert("RGB")

            max_w = 360
            max_h = 260

            img.thumbnail((max_w, max_h), Image.LANCZOS)

            fondo = Image.new("RGB", (max_w, max_h), (7, 16, 12))

            x = (max_w - img.width) // 2
            y = (max_h - img.height) // 2

            fondo.paste(img, (x, y))

            imgtk = ImageTk.PhotoImage(fondo)

            self.registro_preview_label.imgtk = imgtk
            self.registro_preview_label.configure(image=imgtk, text="")

        except Exception as e:
            self.registro_preview_label.configure(
                image="",
                text=f"No se pudo abrir la imagen:\n{e}"
            )

    def iniciar(self):
        if self.running:
            return

        self.estado_var.set("Iniciando cámara Raspberry Pi...")
        self.root.update_idletasks()
        self.cap = abrir_camara()

        if self.cap is None:
            self.estado_var.set("No se pudo abrir Picamera2")
            publicar_estado_web(False, "No se pudo abrir Picamera2")
            return

        self.running = True
        self.estado_var.set("Monitoreo activo")
        publicar_estado_web(True, "Monitoreo activo")
        self.hilo = threading.Thread(target=self.loop_camara, daemon=True)
        self.hilo.start()

    def detener(self):
        self.running = False
        self.estado_var.set("Sistema detenido")
        publicar_estado_web(False, "Sistema detenido")

        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def loop_camara(self):
        ultimo_animal = None
        ultima_confianza = 0.0
        ultima_box = None

        while self.running:
            if self.cap is None:
                break

            ret, frame = self.cap.read()

            if not ret:
                self.estado_var.set("Reconectando cámara")
                time.sleep(1)
                continue

            self.contador_frames += 1

            animal = None
            confianza = 0.0
            box = None

            if self.contador_frames % DETECTAR_CADA_N_FRAMES == 0:
                animal, confianza, box, _ = detectar_mejor_animal(frame)
                ultimo_animal = animal
                ultima_confianza = confianza
                ultima_box = box

                if animal:
                    self.animal_var.set(animal)
                    self.confianza_var.set(f"{confianza:.2f}")
                    self.estado_var.set(f"Detectando: {animal}")
                    publicar_estado_web(
                        True, f"Detectando: {animal}", animal, confianza
                    )
                else:
                    self.estado_var.set("Monitoreo activo")
                    publicar_estado_web(True, "Monitoreo activo")

            frame_mostrar = frame.copy()
            frame_mostrar = dibujar_deteccion(frame_mostrar, ultimo_animal, ultima_confianza, ultima_box)

            tiempo_actual = time.time()

            if animal and (tiempo_actual - self.ultimo_guardado) >= INTERVALO_SEGUNDOS:
                self.estado_var.set("Animal detectado: tomando ráfaga")

                mejor = capturar_mejor_de_rafaga(self.cap)

                if mejor:
                    id_evento, nombre_imagen, ruta_final = guardar_evento(self.conn, mejor)

                    self.ultimo_guardado = time.time()

                    self.animal_var.set(mejor["animal"])
                    self.confianza_var.set(f"{mejor['confianza']:.2f}")
                    self.nitidez_var.set(f"{mejor['nitidez']:.2f}")
                    self.score_var.set(f"{mejor['score']:.4f}")
                    self.total_var.set(str(obtener_total_detecciones(self.conn)))
                    self.estado_var.set("Evento guardado")
                    publicar_estado_web(
                        True,
                        "Evento guardado",
                        mejor["animal"],
                        mejor["confianza"],
                    )

                    if self.preview_queue.full():
                        try:
                            self.preview_queue.get_nowait()
                        except queue.Empty:
                            pass

                    self.preview_queue.put(ruta_final)
                    self.root.after(0, self.cargar_registros)

                    # Exportación automática después de cada nuevo registro
                    exportar_reportes_automaticos()

                else:
                    self.estado_var.set("Detección sin imagen útil")

            # La página web consume una copia JPEG desde RAM. Se limita la
            # frecuencia para no cargar de más a la Raspberry Pi 4.
            if tiempo_actual - self.ultimo_frame_web >= WEB_FRAME_INTERVAL:
                publicar_frame_web(frame_mostrar)
                self.ultimo_frame_web = tiempo_actual

            if self.frame_queue.full():
                try:
                    self.frame_queue.get_nowait()
                except queue.Empty:
                    pass

            self.frame_queue.put(frame_mostrar)

            time.sleep(0.03)

        self.estado_var.set("Sistema detenido")
        publicar_estado_web(False, "Sistema detenido")

    def actualizar_video_ui(self):
        try:
            frame = self.frame_queue.get_nowait()
            self.mostrar_frame(frame)
        except queue.Empty:
            pass

        try:
            ruta_preview = self.preview_queue.get_nowait()
            self.mostrar_preview(ruta_preview)
        except queue.Empty:
            pass

        self.root.after(30, self.actualizar_video_ui)

    def mostrar_frame(self, frame):
        frame = cv2.resize(frame, (800, 540))
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        img = Image.fromarray(frame_rgb)
        imgtk = ImageTk.PhotoImage(image=img)

        self.video_label.imgtk = imgtk
        self.video_label.configure(image=imgtk)

    def mostrar_preview(self, ruta_imagen):
        ruta_real = resolver_ruta_imagen(ruta_imagen)
        if not ruta_real:
            return

        try:
            img = Image.open(ruta_real).convert("RGB")

            max_w = 300
            max_h = 180

            img.thumbnail((max_w, max_h), Image.LANCZOS)

            fondo = Image.new("RGB", (max_w, max_h), (7, 16, 12))

            x = (max_w - img.width) // 2
            y = (max_h - img.height) // 2

            fondo.paste(img, (x, y))

            imgtk = ImageTk.PhotoImage(fondo)

            self.preview_label.imgtk = imgtk
            self.preview_label.configure(image=imgtk, text="")

        except Exception:
            self.preview_label.configure(image="", text="Error al cargar imagen")

    def cerrar(self):
        self.detener()
        self.conn.close()
        self.root.destroy()


# =====================================
# INICIO
# =====================================
if __name__ == "__main__":
    root = Tk()
    app = FaunaVisionApp(root)
    root.protocol("WM_DELETE_WINDOW", app.cerrar)
    root.mainloop()