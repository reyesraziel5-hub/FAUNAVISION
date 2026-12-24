#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if [ -f "$DIR/venv/bin/activate" ]; then
  source "$DIR/venv/bin/activate"
elif [ -f "$HOME/FAUNAVISION/venv/bin/activate" ]; then
  source "$HOME/FAUNAVISION/venv/bin/activate"
fi

python limpiar_faunavision.py
