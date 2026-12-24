# FAUNAVISION
Autonomous intelligent system for wildlife monitoring using computer vision

FAUNAVISION detects animals from a camera feed, captures a burst of candidate images, selects the single best evidence image, and stores the event with metadata for later review in a web dashboard. It is designed to run on a Raspberry Pi 4 for low-cost, autonomous field monitoring.

## Why it exists
Camera traps generate thousands of images that researchers must review manually. FAUNAVISION reduces retained images by 90% by design: from a burst of up to 10 candidate images per event, it keeps only the best one.

## How it works
1. Video capture with OpenCV from a webcam or IP camera.
2. Animal detection with YOLOv8n (Ultralytics), running inference on sampled frames.
3. Burst capture of up to 10 candidate images per detection event.
4. Evidence selection with a weighted score: 50% detector confidence, 40% image sharpness, 10% bounding-box area.
5. Storage of the selected image and metadata in SQLite.
6. Web dashboard built with Flask to review events, history, and gallery, with report export.

## Tech stack
- Python, OpenCV, Ultralytics YOLOv8n
- Flask, HTML, CSS, JavaScript
- SQLite
- Raspberry Pi 4, Raspberry Pi OS, Linux

## Results
- Initial prototype validated in controlled academic conditions with 64 stored detection events.
- Average detector confidence: 0.89 (confidence, not accuracy).
- Currently in field testing to study false positives with a trained model.

## Publications
- Reyes Catarino, M. R., et al. (2026). FAUNAVISION: Sistema autónomo inteligente para el monitoreo de fauna silvestre mediante visión artificial. Revista Digital de Tecnologías Informáticas y Sistemas, Vol. 10 No. 1. DOI: 10.61530/redtis.vol10.n1.2026.298
- Second paper with trained model forthcoming in a COICI journal.
- Presented at InnovaTec, COICI, FECIEM, and UAEMEX congresses in 2026.

## Project status
February 2026 – February 2027. Lead developer: Miguel Raziel Reyes Catarino, Tecnológico de Estudios Superiores de Chimalhuacán (TESCHI).

## Sample detections
![Cat detection](capturas_animaless/cat.jpg)
![Dog detection](capturas_animaless/dog.jpg)
![Sheep detection](capturas_animaless/sheep.jpg)
