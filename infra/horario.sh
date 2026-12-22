#!/usr/bin/env bash
# Cada 6 horas: contadores de los Shorts publicados en los últimos 8 días (comparación a la misma edad).
# Cada 6 h alcanza para el corte de ~24 h (queda entre 18 y 24 h) y deja dormir a Neon el resto del tiempo.
# El de la mañana lo hace diario.sh (misma corrida, un solo despertar de Neon).
# Crontab (root): 35 1,13,19 * * * /opt/dichoyhecho/infra/horario.sh >> /var/log/dichoyhecho-horario.log 2>&1
set -euo pipefail
cd "$(dirname "$0")"
TOKEN=$(grep -E '^SERVICE_TOKEN=' ../.env 2>/dev/null || grep -E '^SERVICE_TOKEN=' .env)
TOKEN=${TOKEN#SERVICE_TOKEN=}
[ -n "$TOKEN" ] || { echo "Falta SERVICE_TOKEN en .env" >&2; exit 1; }
curl -fsS -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  "http://localhost:8000/jobs/yt_track" -d '{}'
echo
