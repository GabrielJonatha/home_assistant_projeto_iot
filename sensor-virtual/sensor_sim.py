import os
import time
import json
import random
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)
import paho.mqtt.client as mqtt

MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", 1883))

estado = {
    "temperatura": 25.5,
    "umidade": 58.0,
    "luminosidade": 320,
    "cenario": "normal",
    "atuadores": {
        "ventilador": "OFF",
        "lampada": "OFF",
        "bomba_irrigacao": "OFF"
    }
}

def on_connect(client, userdata, flags, rc):
    print(f"[H2-Sensor] Conectado ao Broker MQTT ({MQTT_HOST}:{MQTT_PORT}) rc={rc}")
    client.subscribe("casa/atuadores/+/set")
    client.subscribe("casa/simulacao/cenario_set")

def on_message(client, userdata, msg):
    topic = msg.topic
    payload = msg.payload.decode("utf-8", errors="ignore").strip()
    if topic == "casa/simulacao/cenario_set":
        estado["cenario"] = payload
        print(f"[H2-Sensor] Cenário alterado para: {payload}")
    elif topic.startswith("casa/atuadores/") and topic.endswith("/set"):
        dev = topic.split("/")[2]
        if dev in estado["atuadores"]:
            cmd = "ON" if payload.upper() == "ON" else "OFF"
            estado["atuadores"][dev] = cmd
            client.publish(f"casa/atuadores/{dev}/estado", cmd, retain=True)
            print(f"[H2-Sensor] Atuador '{dev}' alterado para {cmd}")

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id="h2-sensor-virtual")
client.on_connect = on_connect
client.on_message = on_message

while True:
    try:
        client.connect(MQTT_HOST, MQTT_PORT, 60)
        break
    except Exception as e:
        print(f"[H2-Sensor] Aguardando Broker MQTT ({e})...")
        time.sleep(2)

client.loop_start()

for dev, val in estado["atuadores"].items():
    client.publish(f"casa/atuadores/{dev}/estado", val, retain=True)

while True:
    cenario = estado["cenario"]
    if cenario == "falha_sensor":
        time.sleep(5)
        continue

    if cenario == "onda_de_calor":
        estado["temperatura"] = min(38.0, estado["temperatura"] + 0.75)
        estado["umidade"] = max(25.0, estado["umidade"] - 1.2)
    elif cenario == "queda_umidade":
        estado["umidade"] = max(20.0, estado["umidade"] - 3.5)
    elif cenario == "anomalia_abrupta":
        estado["temperatura"] = round(random.uniform(35.0, 42.0), 1)
    else:
        alvo_t = 24.5 if estado["atuadores"]["ventilador"] == "ON" else 25.5
        estado["temperatura"] += (alvo_t - estado["temperatura"]) * 0.2 + random.uniform(-0.15, 0.15)
        estado["umidade"] += (58.0 - estado["umidade"]) * 0.2 + random.uniform(-0.4, 0.4)

    estado["luminosidade"] = 650 if estado["atuadores"]["lampada"] == "ON" else 180

    payload = {
        "temperatura": round(estado["temperatura"], 1),
        "umidade": round(estado["umidade"], 1),
        "luminosidade": int(estado["luminosidade"]),
        "cenario": cenario,
        "atuadores": estado["atuadores"],
        "timestamp": int(time.time())
    }
    client.publish("casa/telemetria/estado", json.dumps(payload), retain=True)
    print(f"[H2-Sensor] Telemetria: T={payload['temperatura']}°C | U={payload['umidade']}% | L={payload['luminosidade']}lx | Cenário={cenario}")
    time.sleep(5)
