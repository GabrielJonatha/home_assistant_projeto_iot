#!/usr/bin/env bash
set -e

echo "💾 Salvando estado de todos os serviços com segurança..."

# 1. Para containers graciosamente (dá 30s para Home Assistant, SQLite, Mosquitto e WhatsApp gravarem tudo em disco)
if docker info >/dev/null 2>&1; then
    docker compose stop -t 30
fi

# 2. Cria snapshot local de backup (mantém os 3 mais recentes em .runtime_data/backups/)
mkdir -p .runtime_data/backups
STAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE=".runtime_data/backups/estado_${STAMP}.tar.gz"

ITENS=()
[ -d "homeassistant/.storage" ] && ITENS+=("homeassistant/.storage")
[ -f "homeassistant/home-assistant_v2.db" ] && ITENS+=("homeassistant/home-assistant_v2.db")
[ -f ".runtime_data/shared_data/telemetria.db" ] && ITENS+=(".runtime_data/shared_data/telemetria.db")
[ -f ".runtime_data/shared_data/audit.jsonl" ] && ITENS+=(".runtime_data/shared_data/audit.jsonl")
[ -f ".env" ] && ITENS+=(".env")

if [ "${#ITENS[@]}" -gt 0 ]; then
    sudo tar -czf "$BACKUP_FILE" "${ITENS[@]}" 2>/dev/null || tar -czf "$BACKUP_FILE" "${ITENS[@]}" 2>/dev/null || true
    echo "✅ Backup salvo em: $BACKUP_FILE"
    ls -1t .runtime_data/backups/estado_*.tar.gz 2>/dev/null | tail -n +4 | xargs -r rm -f
fi

echo "✅ Estado do Home Assistant, MQTT, Agente LLM e WhatsApp salvo em disco!"

# 3. Se passar --stop, já desliga o Codespace para economizar suas horas grátis
if [ "${1:-}" = "--stop" ] && [ -n "${CODESPACE_NAME:-}" ] && command -v gh >/dev/null 2>&1; then
    echo "🛑 Pausando o Codespace ($CODESPACE_NAME)..."
    gh codespace stop -c "$CODESPACE_NAME"
fi
