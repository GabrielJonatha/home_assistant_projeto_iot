#!/usr/bin/env bash
set -e

# Garante diretórios persistentes no workspace (sobrevivem a pausa e rebuild do Codespace)
mkdir -p .runtime_data/mosquitto_data .runtime_data/mosquitto_log .runtime_data/shared_data .runtime_data/wa_auth .runtime_data/backups
chmod -R a+rwx .runtime_data/mosquitto_data .runtime_data/mosquitto_log .runtime_data/shared_data .runtime_data/wa_auth 2>/dev/null || true

# Aguarda o daemon Docker subir dentro do Codespace (até 30s)
for _ in $(seq 1 15); do
    if docker info >/dev/null 2>&1; then
        break
    fi
    sleep 2
done

# Sobe os containers automaticamente se o .env já estiver configurado
if [ -f ".env" ] && docker info >/dev/null 2>&1; then
    docker compose up -d >/dev/null 2>&1 || true
fi

# Mantém a porta 8123 (Home Assistant) sempre Public quando o Codespace acorda
if [ -n "${CODESPACE_NAME:-}" ] && command -v gh >/dev/null 2>&1; then
    (
        sleep 5
        gh codespace ports visibility 8123:public -c "$CODESPACE_NAME" >/dev/null 2>&1 || true
    ) &
fi
