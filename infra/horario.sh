#!/usr/bin/env bash
# Cada hora: contadores de los Shorts publicados en los últimos 8 días (comparación a la misma edad).
# Crontab (root): 5 * * * * /opt/dichoyhecho/infra/horario.sh >> /var/log/dichoyhecho-horario.log 2>&1
set -euo pipefail
cd "$(dirname "$0")"
TOKEN=$(grep -E '^SERVICE_TOKEN=' ../.env 2>/dev/null || grep -E '^SERVICE_TOKEN=' .env)
TOKEN=${TOKEN#SERVICE_TOKEN=}
[ -n "$TOKEN" ] || { echo "Falta SERVICE_TOKEN en .env" >&2; exit 1; }
curl -fsS -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  "http://localhost:8000/jobs/yt_track" -d '{}'
echo
