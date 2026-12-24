#!/usr/bin/env bash
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
if [ -n "$IP" ]; then
  echo "IP de la Raspberry: $IP"
  echo "Página FAUNAVISION: http://$IP:5000"
else
  echo "No se encontró una IP de red."
fi
