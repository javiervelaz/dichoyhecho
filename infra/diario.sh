#!/usr/bin/env bash
# Ingesta diaria: actas nuevas desde ArgentinaDatos, detección de casos, métricas de YouTube y resumen por Telegram (~7:35).
# Crontab (root): 30 7 * * * /opt/dichoyhecho/infra/diario.sh >> /var/log/dichoyhecho-diario.log 2>&1
set -euo pipefail
cd "$(dirname "$0")"
TOKEN=$(grep -E '^SERVICE_TOKEN=' ../.env 2>/dev/null || grep -E '^SERVICE_TOKEN=' .env)
TOKEN=${TOKEN#SERVICE_TOKEN=}
[ -n "$TOKEN" ] || { echo "Falta SERVICE_TOKEN en .env" >&2; exit 1; }
post() {
  curl -fsS -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
    "http://localhost:8000/jobs/$1" -d '{}'
  echo
}
date -Is
post import_argentinadatos
post link_persons
post detect_cases
post detect_longs
post yt_track
post yt_analytics
post daily_digest
