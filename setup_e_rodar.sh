#!/usr/bin/env bash
set -e

if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "ATENCAO: .env criado a partir do exemplo. Edite sua API Key antes de continuar."
    exit 1
fi

if [ ! -d ".venv" ]; then
    echo "Criando ambiente virtual Python sem dependencia de root..."
    python3 -m venv --without-pip .venv
    source .venv/bin/activate
    curl -sS https://bootstrap.pypa.io/get-pip.py | python3
    pip install -q amqtt paho-mqtt requests matplotlib schedule
else
    source .venv/bin/activate
fi

if [ ! -d "whatsapp-bridge/node_modules" ]; then
    echo "Instalando dependencias Node.js do WhatsApp Bridge..."
    (cd whatsapp-bridge && npm install --silent)
fi

sed -i 's/\r$//' .env
set -a && source .env && set +a
export MQTT_HOST=127.0.0.1
export DATA_DIR=./llm-agent/data
export SHARED_DATA_DIR=../llm-agent/data

pkill -f "amqtt -c broker_local.yaml" 2>/dev/null || true
pkill -f "sensor_sim.py" 2>/dev/null || true
pkill -f "agent_service.py" 2>/dev/null || true

amqtt -c broker_local.yaml > broker.log 2>&1 &
sleep 2
python3 -u sensor-virtual/sensor_sim.py > sensor.log 2>&1 &
python3 -u llm-agent/agent_service.py > agent.log 2>&1 &
sleep 2

echo "Ecossistema iniciado (Broker MQTT + Sensor Virtual + Agente LLM)!"
echo "Para conectar o WhatsApp em outra aba: cd whatsapp-bridge && export PUPPETEER_EXECUTABLE_PATH=\$(which google-chrome chromium chromium-browser 2>/dev/null | head -n 1) && set -a && source ../.env && set +a && export MQTT_HOST=127.0.0.1 && node index.js"
python3 llm-agent/cli_whatsapp_simulator.py
