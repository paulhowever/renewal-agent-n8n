#!/bin/sh
# Отдельный проект Compose с пустыми томами: проверяем импорт с нуля и один диалог. Удаляем только своё.
set -eu
export PG_PORT=55442 CRM_PORT=18111 CALENDAR_PORT=18112 GATEWAY_PORT=18113 N8N_PORT=15688 MODEL_MODE=stub
clean="docker compose --env-file local.env -p renewal-agent-clean"
trap '$clean down -v >/dev/null 2>&1' EXIT
# Второй запуск — на работающем стенде: импорт выключает вебхуки живого n8n, и раньше они отвечали 404.
for start in 1 2; do
  echo "== make up, запуск $start"
  make up COMPOSE="$clean"
  uv run --frozen python -m stand.demo
done
