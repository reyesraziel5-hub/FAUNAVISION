FAUNAVISION - VERSIÓN PREPARADA PARA RASPBERRY PI 4 MODEL B
============================================================

Esta carpeta está adaptada para el entorno que ya configuraste:
- Raspberry Pi OS Debian 13 / Trixie ARM64
- Python 3.13
- venv creado con --system-site-packages
- Picamera2 + rpicam
- OpenCV
- PyTorch CPU
- Ultralytics / YOLOv8n
- Flask
- SQLite
- OpenPyXL
- python-docx

IMPORTANTE
----------
NO incluye otro venv para no duplicar paquetes ni gastar espacio.
Usa el venv que ya existe en /home/raziel/FAUNAVISION/venv.

QUÉ SE CAMBIÓ
-------------
1. El motor ya no usa la cámara IP del celular.
2. La cámara CSI se controla directamente con Picamera2.
3. Se añadió autofoco continuo cuando la cámara lo soporta (Camera Module 3).
4. YOLO se fuerza a CPU para evitar CUDA/NVIDIA.
5. Se conservan las clases: bird, cat, dog, horse, sheep y cow.
6. Se conserva confianza mínima 0.70, ráfaga de 10 fotos y selección por score.
7. Las rutas de imágenes ahora son portables entre Windows y Raspberry.
8. Las 64 capturas, la base SQLite y los reportes existentes se conservan.
9. La web ya no depende de una URL de cámara IP.
10. El motor publica la vista de cámara en /dev/shm (RAM), evitando escribir video continuo en la microSD.
11. Flask muestra esa vista en /monitoreo y funciona desde otros equipos de la misma red.
12. SQLite usa WAL/busy_timeout para convivir mejor con el motor y la web al mismo tiempo.
13. Se eliminaron dependencias web de Google Fonts para que la interfaz funcione sin Internet.

PASARLO DESDE USB
-----------------
Opción recomendada:
1. Copia esta carpeta completa a una USB.
2. Conecta la USB a la Raspberry.
3. Abre una terminal dentro de esta carpeta.
4. Ejecuta:

   bash INSTALAR_EN_RASPBERRY.sh

El script copiará/mezclará los archivos en:

   /home/raziel/FAUNAVISION/

No borra el venv que ya tienes.

COMPROBAR
---------
Después:

   cd ~/FAUNAVISION
   source venv/bin/activate
   python comprobar_faunavision.py

INICIAR TODO
------------
Para iniciar web + motor:

   cd ~/FAUNAVISION
   bash iniciar_todo.sh

Se abrirá la interfaz de FAUNAVISION y la web quedará activa en el puerto 5000.

PÁGINA WEB DESDE CELULAR O PC
-----------------------------
Consulta la IP:

   hostname -I

Ejemplo, si muestra 192.168.1.35, abre:

   http://192.168.1.35:5000

También puedes ejecutar:

   bash ver_ip.sh

INICIAR POR SEPARADO
--------------------
Motor/cámara:
   bash iniciar_motor.sh

Web:
   bash iniciar_web.sh

NOTA SOBRE LA CÁMARA
--------------------
No abras rpicam-hello al mismo tiempo que FAUNAVISION, porque ambos intentarían controlar la misma cámara CSI.

ALMACENAMIENTO
--------------
La vista web en vivo se guarda temporalmente en RAM (/dev/shm), no como video en la microSD.
Las únicas imágenes permanentes son las evidencias seleccionadas por FAUNAVISION.
