#!/bin/sh
# Импорт в чистый n8n: подключение к базе, сценарии, публикация. Подчинённые сценарии публикуются раньше главных.
set -eu
umask 077
cat > /tmp/credentials.json <<JSON
[{"id": "agent-db", "name": "Agent PostgreSQL", "type": "postgres",
  "data": {"host": "postgres", "port": 5432, "database": "agent", "user": "agent",
           "password": "$AGENT_DB_PASSWORD", "ssl": "disable", "sshTunnel": false}},
 {"id": "model-gateway", "name": "Model gateway", "type": "openAiApi",
  "data": {"apiKey": "local-gateway-needs-no-key", "url": "http://gateway:8000/v1"}}]
JSON
n8n import:credentials --input=/tmp/credentials.json
rm /tmp/credentials.json
n8n import:workflow --separate --input=/workflows
while read -r id; do n8n publish:workflow --id="$id"; done < /workflows/publish-order.txt
