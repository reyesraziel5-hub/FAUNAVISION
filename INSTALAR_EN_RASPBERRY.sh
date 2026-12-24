#!/usr/bin/env bash
set -e
ORIGEN="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESTINO="$HOME/FAUNAVISION"

mkdir -p "$DESTINO"

ORIGEN_REAL="$(readlink -f "$ORIGEN")"
DESTINO_REAL="$(readlink -f "$DESTINO")"

if [ "$ORIGEN_REAL" = "$DESTINO_REAL" ]; then
  echo "FAUNAVISION ya se encuentra en $DESTINO"
else
  echo "Copiando FAUNAVISION a: $DESTINO"
  cp -a "$ORIGEN"/. "$DESTINO"/
fi
rm -rf "$DESTINO/__pycache__"
find "$DESTINO" -type d -name '__pycache__' -prune -exec rm -rf {} + 2>/dev/null || true

chmod +x "$DESTINO"/*.sh 2>/dev/null || true

echo ""
if [ -f "$DESTINO/venv/bin/activate" ]; then
  echo "Entorno virtual existente detectado: OK"
else
  echo "AVISO: no se encontró $DESTINO/venv"
  echo "No se creó otro entorno para no duplicar paquetes."
fi

echo ""
echo "Instalación/copia terminada."
echo "Siguiente comando:"
echo "cd ~/FAUNAVISION && bash iniciar_todo.sh"
