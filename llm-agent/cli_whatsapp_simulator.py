import os
import json
import time
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)
import paho.mqtt.client as mqtt

MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", 1883))
ADMIN_WHATSAPP = os.getenv("ADMIN_WHATSAPP", "5584999999999@c.us")

def on_connect(client, userdata, flags, rc):
    client.subscribe("bot/saida")

def on_message(client, userdata, msg):
    raw = msg.payload.decode("utf-8", errors="ignore").strip()
    if not raw:
        return
    try:
        data = json.loads(raw)
        texto = data.get("texto")
        if texto:
            print(f"\n📲 [WHATSAPP RECEBIDO ({data.get('origem', 'bot')})]:\n{texto}\n> ", end="", flush=True)
    except Exception:
        print(f"\n📲 [WHATSAPP RECEBIDO]:\n{raw}\n> ", end="", flush=True)

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id="cli-whatsapp-tester")
client.on_connect = on_connect
client.on_message = on_message
client.connect(MQTT_HOST, MQTT_PORT, 60)
client.loop_start()

print("=================================================================")
print(" SIMULADOR INTERATIVO WHATSAPP <-> MQTT (SUBAGENTES HYDROGEN)")
print(" Comandos especiais de teste: !calor | !umidade | !anomalia | !falha | !normal")
print("=================================================================")

while True:
    try:
        txt = input("> ").strip()
    except (EOFError, KeyboardInterrupt):
        break
    if not txt:
        continue
    if txt in ["!calor", "!umidade", "!anomalia", "!falha", "!normal"]:
        mapa = {
            "!calor": "onda_de_calor",
            "!umidade": "queda_umidade",
            "!anomalia": "anomalia_abrupta",
            "!falha": "falha_sensor",
            "!normal": "normal"
        }
        client.publish("casa/simulacao/cenario_set", mapa[txt])
        print(f"[Simulador] Cenário alterado para '{mapa[txt]}'")
        continue

    client.publish("bot/entrada", json.dumps({
        "msg_id": f"sim-{int(time.time())}",
        "remetente": ADMIN_WHATSAPP,
        "texto": txt,
        "timestamp": int(time.time() * 1000)
    }))
