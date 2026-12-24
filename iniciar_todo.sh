#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if [ -f "$DIR/venv/bin/activate" ]; then
  source "$DIR/venv/bin/activate"
elif [ -f "$HOME/FAUNAVISION/venv/bin/activate" ]; then
  source "$HOME/FAUNAVISION/venv/bin/activate"
else
  echo "No se encontró el entorno virtual venv."
  exit 1
fi

python app.py >/tmp/faunavision_web.log 2>&1 &
WEB_PID=$!
cleanup(){
  kill "$WEB_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

sleep 2
if ! kill -0 "$WEB_PID" 2>/dev/null; then
  echo "No se pudo iniciar la página web."
  echo "Detalle:"
  cat /tmp/faunavision_web.log 2>/dev/null || true
  exit 1
fi

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo "=========================================================="
echo "FAUNAVISION WEB iniciado"
if [ -n "$IP" ]; then
  echo "Abre desde otro equipo: http://$IP:5000"
else
  echo "Abre en esta Raspberry: http://127.0.0.1:5000"
fi
echo "El motor de cámara se abrirá ahora."
echo "=========================================================="

python interfaz_faunavision_autonomo.py
