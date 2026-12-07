import os
import re
import sys
import json
import time
import signal
import sqlite3
import threading
import warnings
from collections import defaultdict, deque
import requests
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
warnings.filterwarnings("ignore", category=DeprecationWarning)
import paho.mqtt.client as mqtt

# --- Configurações de Ambiente ---
MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", 1883))

LLM_PRIMARY_BASE_URL = os.getenv("LLM_PRIMARY_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
LLM_PRIMARY_API_KEY = os.getenv("LLM_PRIMARY_API_KEY", "")
LLM_PRIMARY_MODEL = os.getenv("LLM_PRIMARY_MODEL", "openai/gpt-oss-120b")

LLM_SECONDARY_BASE_URL = os.getenv("LLM_SECONDARY_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
LLM_SECONDARY_API_KEY = os.getenv("LLM_SECONDARY_API_KEY", LLM_PRIMARY_API_KEY)
LLM_SECONDARY_MODEL = os.getenv("LLM_SECONDARY_MODEL", "qwen/qwen3.8-27b")

MAX_MESSAGES_PER_MINUTE = int(os.getenv("MAX_MESSAGES_PER_MINUTE", 10))
MAX_DEVICE_DURATION_MIN = int(os.getenv("MAX_DEVICE_DURATION_MIN", 30))
CONFIRMATION_TTL = int(os.getenv("CONFIRMATION_TTL_SECONDS", 120))
MAX_TOOL_ROUNDS = 4

LATITUDE = os.getenv("LATITUDE", "-5.7945")
LONGITUDE = os.getenv("LONGITUDE", "-35.2110")

DATA_DIR = os.getenv("DATA_DIR", "/app/data")
SHARED_DATA_DIR = os.getenv("SHARED_DATA_DIR", "/shared_data")
os.makedirs(DATA_DIR, exist_ok=True)

DB_PATH = os.path.join(DATA_DIR, "telemetria.db")
AUDIT_PATH = os.path.join(DATA_DIR, "audit.jsonl")

# --- Allowlists de Segurança (Runtime) ---
ALLOWED_DEVICES = {"ventilador", "lampada", "bomba_irrigacao"}
ALLOWED_ACTIONS = {"ON", "OFF"}
SENSITIVE_DEVICES = {"bomba_irrigacao"}
DEVICE_ALIASES = {
    "ventilador": "ventilador",
    "lampada": "lampada",
    "lâmpada": "lampada",
    "luz": "lampada",
    "bomba": "bomba_irrigacao",
    "bomba_irrigacao": "bomba_irrigacao",
    "bomba_agua": "bomba_irrigacao",
    "irrigacao": "bomba_irrigacao",
}

# --- Banco SQLite Thread-Safe ---
db_lock = threading.Lock()
state_lock = threading.Lock()

conn = sqlite3.connect(DB_PATH, check_same_thread=False)
with db_lock:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("""
    CREATE TABLE IF NOT EXISTS leituras (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts INTEGER,
        temperatura REAL,
        umidade REAL,
        luminosidade INTEGER
    )
    """)
    conn.execute("""
    CREATE TABLE IF NOT EXISTS alertas (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        remetente TEXT,
        metrica TEXT,
        operador TEXT,
        valor REAL
    )
    """)
    conn.execute("""
    CREATE TABLE IF NOT EXISTS estado_kv (
        chave TEXT PRIMARY KEY,
        valor TEXT
    )
    """)
    conn.commit()
    _rows_al = conn.execute("SELECT id, remetente, metrica, operador, valor FROM alertas").fetchall()
    _row_modo = conn.execute("SELECT valor FROM estado_kv WHERE chave = 'modo_contexto'").fetchone()
    _row_cel = conn.execute("SELECT valor FROM estado_kv WHERE chave = 'estado_celular'").fetchone()

# --- Estado em Memória (restaurado do SQLite) ---
ultimo_estado = {
    "temperatura": 25.5,
    "umidade": 58.0,
    "luminosidade": 200,
    "cenario": "normal",
    "atuadores": {
        "ventilador": "OFF",
        "lampada": "OFF",
        "bomba_irrigacao": "OFF",
    },
}
try:
    estado_celular = json.loads(_row_cel[0]) if _row_cel else {}
except Exception:
    estado_celular = {}
alertas_ativos = [
    {"id": r[0], "remetente": r[1], "metrica": r[2], "operador": r[3], "valor": r[4]}
    for r in _rows_al
]
confirmacoes_pendentes = {}
modo_contexto = _row_modo[0] if _row_modo else "normal"
rate_limit_tracker = defaultdict(deque)
historico_chat = defaultdict(lambda: deque(maxlen=10))
HISTORICO_TTL_SECONDS = 900
device_timers = {}
device_timer_info = {}

# Watchdog de anomalia e falha de sensor
ultima_leitura_ts = time.time()
sensor_offline_alertado = False
ultima_anomalia_alerta_ts = 0.0
historico_recente_temp = deque(maxlen=12)


# --- Auditoria e Mensageria ---
def registrar_auditoria(remetente, acao, detalhes):
    entry = {
        "ts": int(time.time()),
        "remetente": remetente,
        "acao": acao,
        "detalhes": detalhes,
    }
    with db_lock:
        with open(AUDIT_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def limpar_markdown_whatsapp(texto):
    """Converte formatação Markdown pesada para texto limpo e nativo do WhatsApp."""
    if not texto:
        return ""
    # Remove links/imagens Markdown tipo ![alt](url)
    texto = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", texto)
    # Converte links [label](url) para label (url)
    texto = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", texto)
    # Converte títulos ### Título em *Título*
    texto = re.sub(r"(?m)^#{1,6}\s+(.+)$", r"*\1*", texto)
    # Converte **negrito** em *negrito* (padrão WhatsApp)
    texto = re.sub(r"\*\*(.+?)\*\*", r"*\1*", texto)
    # Limpa tabelas Markdown quebradas
    linhas_limpas = []
    for linha in texto.splitlines():
        st = linha.strip()
        if re.match(r"^\|?[\s:\-]+\|[\s:\-\|]+$", st):
            continue
        if st.startswith("|") and st.endswith("|"):
            celulas = [c.strip() for c in st.strip("|").split("|") if c.strip()]
            if celulas:
                linhas_limpas.append("• " + " — ".join(celulas))
            continue
        linhas_limpas.append(linha)
    texto = "\n".join(linhas_limpas)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def enviar_resposta(destinatario, texto, imagem_path=None):
    payload = {
        "origem": "h4_llm_agent",
        "destinatario": destinatario,
        "texto": limpar_markdown_whatsapp(texto),
    }
    if imagem_path:
        payload["imagem_path"] = imagem_path
    mqtt_client.publish("bot/saida", json.dumps(payload, ensure_ascii=False))


def normalizar_dispositivo(nome):
    if not isinstance(nome, str):
        return None
    chave = nome.strip().lower().replace(" ", "_")
    return DEVICE_ALIASES.get(chave)


def verificar_rate_limit(remetente):
    agora = time.time()
    with state_lock:
        janela = rate_limit_tracker[remetente]
        while janela and (agora - janela[0]) > 60:
            janela.popleft()
        if len(janela) >= MAX_MESSAGES_PER_MINUTE:
            return False
        janela.append(agora)
        return True


def cancelar_timer_dispositivo(dev):
    with state_lock:
        timer = device_timers.pop(dev, None)
        device_timer_info.pop(dev, None)
    if timer:
        timer.cancel()


def acionar_dispositivo_seguro(dev, acao, remetente, duracao_min=None):
    """Publica comando no tópico MQTT estrito da allowlist e agenda auto-desligamento se ON."""
    if dev not in ALLOWED_DEVICES or acao not in ALLOWED_ACTIONS:
        registrar_auditoria(remetente, "bloqueio_allowlist", {"dispositivo": dev, "acao": acao})
        return {"status": "BLOQUEADO", "erro": "Dispositivo ou ação fora da allowlist permitida."}

    mqtt_client.publish(f"casa/atuadores/{dev}/set", acao)
    with state_lock:
        ultimo_estado.setdefault("atuadores", {})[dev] = acao

    if acao == "OFF":
        cancelar_timer_dispositivo(dev)
        return {"status": "EXECUTADO", "dispositivo": dev, "acao": "OFF"}

    # Limite de tempo máximo de acionamento (Seção 6)
    try:
        duracao = float(duracao_min) if duracao_min is not None else float(MAX_DEVICE_DURATION_MIN)
    except (TypeError, ValueError):
        duracao = float(MAX_DEVICE_DURATION_MIN)

    duracao_limitada = max(0.5, min(duracao, float(MAX_DEVICE_DURATION_MIN)))
    foi_limitado = duracao > MAX_DEVICE_DURATION_MIN

    cancelar_timer_dispositivo(dev)

    def auto_desligar():
        mqtt_client.publish(f"casa/atuadores/{dev}/set", "OFF")
        with state_lock:
            ultimo_estado.setdefault("atuadores", {})[dev] = "OFF"
            device_timers.pop(dev, None)
            device_timer_info.pop(dev, None)
        registrar_auditoria(remetente, "auto_desligamento", {"dispositivo": dev, "duracao_min": duracao_limitada})
        enviar_resposta(
            remetente,
            f"⏱️ *Segurança (Tempo Máximo):* Atuador *{dev}* desligado automaticamente após {duracao_limitada:g} min.",
        )

    timer = threading.Timer(duracao_limitada * 60.0, auto_desligar)
    timer.daemon = True
    timer.start()

    with state_lock:
        device_timers[dev] = timer
        device_timer_info[dev] = {
            "desliga_em": int(time.time() + duracao_limitada * 60),
            "duracao_min": duracao_limitada,
        }

    resp = {
        "status": "EXECUTADO",
        "dispositivo": dev,
        "acao": "ON",
        "duracao_min": duracao_limitada,
        "limite_maximo_min": MAX_DEVICE_DURATION_MIN,
    }
    if foi_limitado:
        resp["aviso"] = f"Duração ajustada ao limite máximo de segurança ({MAX_DEVICE_DURATION_MIN} min)."
    return resp


def gerar_grafico():
    with db_lock:
        cur = conn.execute("SELECT ts, temperatura, umidade FROM leituras ORDER BY ts DESC LIMIT 60")
        rows = cur.fetchall()[::-1]
    if not rows:
        return None
    xs = list(range(len(rows)))
    temps = [r[1] for r in rows]
    hums = [r[2] for r in rows]

    fig, ax1 = plt.subplots(figsize=(7, 3.8))
    ax1.plot(xs, temps, color="tab:red", linewidth=2, label="Temperatura (°C)")
    ax1.set_ylabel("Temperatura (°C)", color="tab:red")
    ax1.set_xlabel("Leituras recentes")
    ax1.grid(True, linestyle="--", alpha=0.35)
    ax2 = ax1.twinx()
    ax2.plot(xs, hums, color="tab:blue", linewidth=2, label="Umidade (%)")
    ax2.set_ylabel("Umidade (%)", color="tab:blue")
    plt.title("Histórico Recente de Telemetria IoT")
    fig.tight_layout()

    filename = f"grafico_{int(time.time())}.png"
    local_path = os.path.join(DATA_DIR, filename)
    shared_path = os.path.join(SHARED_DATA_DIR, filename)
    plt.savefig(local_path)
    plt.close(fig)
    return shared_path


def consultar_clima_externo():
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={LATITUDE}&longitude={LONGITUDE}&current=temperature_2m,relative_humidity_2m"
    )
    try:
        r = requests.get(url, timeout=8)
        r.raise_for_status()
        cur = r.json().get("current", {})
        return {
            "temperatura_externa": cur.get("temperature_2m"),
            "umidade_externa": cur.get("relative_humidity_2m"),
        }
    except Exception as e:
        return {"erro": str(e)}


def calcular_tendencia(valores, tolerancia=0.3):
    if len(valores) < 2:
        return "insuficiente"
    meio = max(1, len(valores) // 2)
    media_inicio = sum(valores[:meio]) / meio
    media_fim = sum(valores[meio:]) / len(valores[meio:])
    diff = media_fim - media_inicio
    if diff > tolerancia:
        return f"subindo (+{diff:.1f})"
    if diff < -tolerancia:
        return f"caindo ({diff:.1f})"
    return "estável"


# --- Declaração de Ferramentas (Allowlist de Tools) ---
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "ler_sensor",
            "description": "Lê os valores atuais de temperatura, umidade, luminosidade, cenário ativo, modo de contexto e estado dos atuadores.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nome": {
                        "type": "string",
                        "description": "Opcional: sensor específico (temperatura, umidade, luminosidade ou todos).",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_historico",
            "description": "Consulta média, mínimo, máximo e tendência das leituras recentes de temperatura e umidade.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sensor": {
                        "type": "string",
                        "enum": ["temperatura", "umidade", "todos"],
                        "description": "Qual métrica consultar (padrão: todos).",
                    },
                    "horas": {
                        "type": "number",
                        "description": "Quantidade de horas para trás (ex: 3).",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "controlar_dispositivo",
            "description": (
                "Liga ou desliga um atuador permitido (ventilador, lampada ou bomba_irrigacao). "
                "SEMPRE chame esta ferramenta quando o usuário pedir para ligar ou desligar qualquer atuador "
                "(inclusive bomba_irrigacao); o backend gerencia automaticamente a confirmação 2FA e o tempo máximo."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "dispositivo": {
                        "type": "string",
                        "enum": ["ventilador", "lampada", "bomba_irrigacao"],
                    },
                    "acao": {"type": "string", "enum": ["ON", "OFF"]},
                    "duracao_min": {
                        "type": "number",
                        "description": f"Duração opcional em minutos para desligamento automático (máximo {MAX_DEVICE_DURATION_MIN} min).",
                    },
                },
                "required": ["dispositivo", "acao"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "criar_alerta",
            "description": (
                "Registra um alerta automático personalizado para sensores do ambiente (temperatura, umidade) "
                "ou do celular real Samsung SM-A175F (bateria_celular, temperatura_celular, luminosidade_celular)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "metrica": {
                        "type": "string",
                        "enum": [
                            "temperatura",
                            "umidade",
                            "bateria_celular",
                            "temperatura_celular",
                            "luminosidade_celular",
                        ],
                    },
                    "operador": {"type": "string", "enum": ["maior", "menor"]},
                    "valor": {"type": "number"},
                },
                "required": ["metrica", "operador", "valor"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ler_celular",
            "description": (
                "Lê todos os sensores reais do celular do usuário (Samsung SM-A175F conectado via Home Assistant): "
                "porcentagem de bateria, se está carregando, tipo de carregador, potência, saúde da bateria, "
                "temperatura real da bateria (°C), sensor de luz ambiente real (lx), sinal e velocidade Wi-Fi, "
                "brilho da tela, passos e armazenamento interno."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "atualizar": {
                        "type": "boolean",
                        "description": "Se true, solicita ao celular uma nova leitura imediata antes de responder.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "listar_dispositivos",
            "description": "Lista todos os dispositivos controláveis existentes, seu estado atual (ON/OFF) e eventuais temporizadores ativos.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_clima_externo",
            "description": "Consulta a temperatura e umidade reais externas via API Open-Meteo.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "definir_modo_contexto",
            "description": "Ativa um modo de operação contextual (normal, dormir, ausente ou estufa) com regras específicas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "modo": {"type": "string", "enum": ["normal", "dormir", "ausente", "estufa"]}
                },
                "required": ["modo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gerar_grafico",
            "description": "Gera uma imagem com o gráfico recente de temperatura e umidade para enviar ao usuário no WhatsApp.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ajustar_brilho_celular",
            "description": "Ajusta em tempo real o brilho da tela do celular Samsung SM-A175F (de 0% a 100%) via Home Assistant.",
            "parameters": {
                "type": "object",
                "properties": {
                    "percentual": {
                        "type": "number",
                        "description": "Nível de brilho desejado de 0 a 100 (ex: 100 para máximo, 15 para baixo).",
                    }
                },
                "required": ["percentual"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "falar_no_celular",
            "description": "Faz o celular Samsung SM-A175F falar uma frase em voz alta (Text-to-Speech / TTS) em tempo real.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mensagem": {
                        "type": "string",
                        "description": "Texto curto em português que o celular deve falar em voz alta (máximo 200 caracteres).",
                    }
                },
                "required": ["mensagem"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ajustar_som_celular",
            "description": "Controla o modo de campainha (normal, vibrate ou silent) e/ou o volume de mídia (0% a 100%) do celular Samsung SM-A175F em tempo real.",
            "parameters": {
                "type": "object",
                "properties": {
                    "modo": {
                        "type": "string",
                        "enum": ["normal", "vibrate", "silent"],
                        "description": "Opcional: modo da campainha (normal, vibrate ou silent).",
                    },
                    "volume_pct": {
                        "type": "number",
                        "description": "Opcional: volume de mídia de 0 a 100%.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "controlar_nao_perturbe",
            "description": "Ativa ou desativa o modo Não Perturbe (Do Not Disturb) no celular Samsung SM-A175F em tempo real.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ativo": {
                        "type": "boolean",
                        "description": "true para ativar Não Perturbe, false para desativar.",
                    }
                },
                "required": ["ativo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "enviar_notificacao_celular",
            "description": "Envia uma notificação push instantânea com título e mensagem na tela do celular Samsung SM-A175F.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string", "description": "Título curto da notificação."},
                    "mensagem": {"type": "string", "description": "Corpo da notificação."},
                },
                "required": ["titulo", "mensagem"],
            },
        },
    },
]

ALLOWED_TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


def executar_tool(nome, args, remetente, contexto_turno):
    global modo_contexto

    if nome not in ALLOWED_TOOL_NAMES:
        registrar_auditoria(remetente, "bloqueio_allowlist_tool", {"tool": nome, "args": args})
        return {"erro": f"Tool '{nome}' não está na allowlist permitida."}

    if nome == "ler_sensor":
        with state_lock:
            res = {
                "ambiente_virtual_iot": dict(ultimo_estado),
                "celular_real_sm_a175f": dict(estado_celular) if estado_celular else {"status": "aguardando_telemetria"},
                "modo_contexto": modo_contexto,
            }
        registrar_auditoria(remetente, "tool:ler_sensor", {"args": args, "resultado": res})
        return res

    if nome == "ler_celular":
        if args.get("atualizar"):
            mqtt_client.publish("casa/celular/atualizar", "now")
            time.sleep(2.5)
        with state_lock:
            res = (
                dict(estado_celular)
                if estado_celular
                else {
                    "status": "SEM_DADOS_AINDA",
                    "mensagem": "Ainda não recebi telemetria do celular SM-A175F via MQTT (aguarde 1 min ou atualize o app Home Assistant).",
                }
            )
        registrar_auditoria(remetente, "tool:ler_celular", {"args": args, "resultado": res})
        return res

    if nome == "listar_dispositivos":
        agora = time.time()
        with state_lock:
            atuadores = dict(ultimo_estado.get("atuadores", {}))
            timers_fmt = {
                dev: max(0, round((info["desliga_em"] - agora) / 60.0, 1))
                for dev, info in device_timer_info.items()
            }
        res = {
            "dispositivos": {
                dev: {
                    "estado": atuadores.get(dev, "OFF"),
                    "critico_2fa": dev in SENSITIVE_DEVICES,
                    "auto_desliga_em_min": timers_fmt.get(dev),
                }
                for dev in sorted(ALLOWED_DEVICES)
            },
            "modo_contexto": modo_contexto,
        }
        registrar_auditoria(remetente, "tool:listar_dispositivos", res)
        return res

    if nome == "consultar_historico":
        try:
            horas = max(0.1, min(float(args.get("horas", 3)), 168.0))
        except (TypeError, ValueError):
            horas = 3.0
        limite_ts = int(time.time() - horas * 3600)
        with db_lock:
            rows = conn.execute(
                "SELECT temperatura, umidade FROM leituras WHERE ts >= ? ORDER BY ts ASC",
                (limite_ts,),
            ).fetchall()

        temps = [r[0] for r in rows if r[0] is not None]
        hums = [r[1] for r in rows if r[1] is not None]

        if not temps:
            res = {"amostras": 0, "mensagem": "Ainda não há leituras registradas nesse período."}
        else:
            res = {
                "horas": horas,
                "amostras": len(rows),
                "temp_media": round(sum(temps) / len(temps), 1),
                "temp_min": round(min(temps), 1),
                "temp_max": round(max(temps), 1),
                "temp_tendencia": calcular_tendencia(temps, tolerancia=0.3),
                "umidade_media": round(sum(hums) / len(hums), 1) if hums else None,
                "umidade_min": round(min(hums), 1) if hums else None,
                "umidade_max": round(max(hums), 1) if hums else None,
                "umidade_tendencia": calcular_tendencia(hums, tolerancia=1.0) if hums else "insuficiente",
            }
        registrar_auditoria(remetente, "tool:consultar_historico", {"args": args, "resultado": res})
        return res

    if nome == "controlar_dispositivo":
        dev = normalizar_dispositivo(args.get("dispositivo", ""))
        acao = str(args.get("acao", "")).strip().upper()
        duracao_min = args.get("duracao_min")

        if dev not in ALLOWED_DEVICES or acao not in ALLOWED_ACTIONS:
            res = {
                "status": "BLOQUEADO",
                "erro": f"Parâmetros fora da allowlist (dispositivo={args.get('dispositivo')}, acao={acao}).",
            }
            registrar_auditoria(remetente, "bloqueio_allowlist", {"args": args})
            return res

        # Regra contextual: no modo 'dormir', avisar ao tentar acender lâmpada ou respeitar segurança
        if dev in SENSITIVE_DEVICES and acao == "ON":
            try:
                dur_efetiva = float(duracao_min) if duracao_min is not None else min(10.0, float(MAX_DEVICE_DURATION_MIN))
            except (TypeError, ValueError):
                dur_efetiva = min(10.0, float(MAX_DEVICE_DURATION_MIN))
            dur_efetiva = max(0.5, min(dur_efetiva, float(MAX_DEVICE_DURATION_MIN)))

            with state_lock:
                confirmacoes_pendentes[remetente] = {
                    "dev": dev,
                    "acao": acao,
                    "duracao_min": dur_efetiva,
                    "expira": time.time() + CONFIRMATION_TTL,
                }
            res = {
                "status": "AGUARDANDO_CONFIRMACAO",
                "dispositivo": dev,
                "duracao_min": dur_efetiva,
                "expira_em_segundos": CONFIRMATION_TTL,
                "mensagem": (
                    f"Ação crítica bloqueada por segurança (2FA). Pergunte exatamente ao usuário: "
                    f"'Confirma ligar {dev} por {dur_efetiva:g} min? Responda SIM ou NAO (expira em {CONFIRMATION_TTL}s).'"
                ),
            }
            registrar_auditoria(remetente, "2fa_solicitado", res)
            return res

        res = acionar_dispositivo_seguro(dev, acao, remetente, duracao_min=duracao_min)
        registrar_auditoria(remetente, "tool:controlar_dispositivo", {"args": args, "resultado": res})
        return res

    if nome == "criar_alerta":
        metrica = args.get("metrica")
        operador = args.get("operador")
        metricas_permitidas = {
            "temperatura",
            "umidade",
            "bateria_celular",
            "temperatura_celular",
            "luminosidade_celular",
        }
        if metrica not in metricas_permitidas or operador not in {"maior", "menor"}:
            registrar_auditoria(remetente, "bloqueio_allowlist", {"tool": "criar_alerta", "args": args})
            return {"status": "BLOQUEADO", "erro": "Métrica ou operador inválido."}
        valor = float(args["valor"])
        with db_lock:
            cur = conn.execute(
                "INSERT INTO alertas (remetente, metrica, operador, valor) VALUES (?, ?, ?, ?)",
                (remetente, metrica, operador, valor),
            )
            alerta_id = cur.lastrowid
            conn.commit()
        alerta = {
            "id": alerta_id,
            "remetente": remetente,
            "metrica": metrica,
            "operador": operador,
            "valor": valor,
        }
        with state_lock:
            alertas_ativos.append(alerta)
        res = {"status": "ALERTA_CRIADO", "alerta": {"metrica": metrica, "operador": operador, "valor": valor}}
        registrar_auditoria(remetente, "tool:criar_alerta", res)
        return res

    if nome == "consultar_clima_externo":
        res = consultar_clima_externo()
        registrar_auditoria(remetente, "tool:consultar_clima_externo", res)
        return res

    if nome == "definir_modo_contexto":
        modo = str(args.get("modo", "")).strip().lower()
        if modo not in {"normal", "dormir", "ausente", "estufa"}:
            return {"status": "BLOQUEADO", "erro": "Modo desconhecido."}
        modo_contexto = modo
        with db_lock:
            conn.execute(
                "INSERT OR REPLACE INTO estado_kv (chave, valor) VALUES ('modo_contexto', ?)",
                (modo_contexto,),
            )
            conn.commit()
        acoes_modo = []
        if modo == "dormir":
            acionar_dispositivo_seguro("lampada", "OFF", remetente)
            acoes_modo.append("lampada=OFF")
        elif modo == "ausente":
            for d in sorted(ALLOWED_DEVICES):
                acionar_dispositivo_seguro(d, "OFF", remetente)
                acoes_modo.append(f"{d}=OFF")
        elif modo == "estufa":
            acionar_dispositivo_seguro("ventilador", "OFF", remetente)
            acoes_modo.append("ventilador=OFF")
        res = {"status": "MODO_ATIVADO", "modo": modo_contexto, "acoes_aplicadas": acoes_modo}
        registrar_auditoria(remetente, "tool:definir_modo_contexto", res)
        return res

    if nome == "gerar_grafico":
        img = gerar_grafico()
        if img:
            contexto_turno["imagem_path"] = img
            res = {
                "status": "GRAFICO_ANEXADO_AUTOMATICAMENTE",
                "instrucao": "A imagem PNG do gráfico já será anexada automaticamente nesta resposta do WhatsApp. NÃO inclua caminhos de arquivo, links nem sintaxe ![...](...).",
            }
        else:
            res = {"status": "SEM_DADOS", "mensagem": "Ainda não há leituras suficientes para gerar o gráfico."}
        registrar_auditoria(remetente, "tool:gerar_grafico", res)
        return res

    if nome == "ajustar_brilho_celular":
        try:
            pct = max(0, min(100, int(round(float(args["percentual"])))))
        except (KeyError, TypeError, ValueError):
            return {"status": "BLOQUEADO", "erro": "Percentual de brilho inválido."}
        nivel_255 = max(0, min(255, int(round(pct * 255 / 100.0))))
        mqtt_client.publish("casa/celular/brilho/set", str(nivel_255))
        res = {"status": "EXECUTADO", "percentual": pct, "nivel_android_0_255": nivel_255}
        registrar_auditoria(remetente, "tool:ajustar_brilho_celular", res)
        return res

    if nome == "falar_no_celular":
        msg_tts = str(args.get("mensagem", "")).strip()[:200]
        if not msg_tts:
            return {"status": "BLOQUEADO", "erro": "Mensagem vazia para TTS."}
        mqtt_client.publish("casa/celular/tts/set", msg_tts)
        res = {"status": "EXECUTADO", "tts_text": msg_tts}
        registrar_auditoria(remetente, "tool:falar_no_celular", res)
        return res

    if nome == "ajustar_som_celular":
        modo = args.get("modo")
        vol_pct = args.get("volume_pct")
        acoes = {}
        if modo is not None:
            modo_str = str(modo).strip().lower()
            if modo_str not in {"normal", "vibrate", "silent"}:
                registrar_auditoria(remetente, "bloqueio_allowlist", {"tool": "ajustar_som_celular", "modo": modo})
                return {"status": "BLOQUEADO", "erro": "Modo de som inválido. Use normal, vibrate ou silent."}
            mqtt_client.publish("casa/celular/som/set", modo_str)
            acoes["modo_campainha"] = modo_str
        if vol_pct is not None:
            try:
                pct = max(0, min(100, int(round(float(vol_pct)))))
            except (TypeError, ValueError):
                return {"status": "BLOQUEADO", "erro": "Volume inválido."}
            nivel_15 = max(0, min(15, int(round(pct * 15 / 100.0))))
            mqtt_client.publish("casa/celular/volume/set", str(nivel_15))
            acoes["volume_pct"] = pct
            acoes["nivel_android_0_15"] = nivel_15
        if not acoes:
            return {"status": "BLOQUEADO", "erro": "Informe modo e/ou volume_pct."}
        res = {"status": "EXECUTADO", **acoes}
        registrar_auditoria(remetente, "tool:ajustar_som_celular", res)
        return res

    if nome == "controlar_nao_perturbe":
        ativo = bool(args.get("ativo", False))
        comando_dnd = "priority_only" if ativo else "off"
        mqtt_client.publish("casa/celular/dnd/set", comando_dnd)
        res = {"status": "EXECUTADO", "nao_perturbe": ativo, "comando": comando_dnd}
        registrar_auditoria(remetente, "tool:controlar_nao_perturbe", res)
        return res

    if nome == "enviar_notificacao_celular":
        titulo = str(args.get("titulo", "Alerta Hermes IoT")).strip()[:80]
        mensagem = str(args.get("mensagem", "")).strip()[:250]
        if not mensagem:
            return {"status": "BLOQUEADO", "erro": "Mensagem vazia."}
        mqtt_client.publish("casa/celular/notificar/set", json.dumps({"titulo": titulo, "mensagem": mensagem}, ensure_ascii=False))
        res = {"status": "EXECUTADO", "titulo": titulo, "mensagem": mensagem}
        registrar_auditoria(remetente, "tool:enviar_notificacao_celular", res)
        return res

    return {"erro": "Tool desconhecida"}


def chamar_llm(base_url, api_key, model, messages, use_tools=True):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0.35,
    }
    if use_tools:
        body["tools"] = TOOLS
        body["tool_choice"] = "auto"
    r = requests.post(f"{base_url}/chat/completions", headers=headers, json=body, timeout=25)
    r.raise_for_status()
    return r.json()


def tratar_comando_direto(remetente, texto):
    """Comandos diretos que funcionam mesmo em modo fallback (sem depender do LLM)."""
    partes = texto.strip().split()
    cmd = partes[0].lower()

    if cmd == "/ajuda":
        enviar_resposta(
            remetente,
            "🛠️ *Comandos Diretos (Funcionam mesmo em Fallback):*\n"
            "• `/status` — Leituras atuais, celular e modo\n"
            "• `/celular` — Todos os sensores reais do Samsung SM-A175F\n"
            "• `/dispositivos` — Estado dos atuadores\n"
            "• `/ligar <ventilador|lampada|bomba> [min]`\n"
            "• `/desligar <ventilador|lampada|bomba>`\n"
            "• `/grafico` — Envia gráfico recente\n"
            "• `/benchmark` — Compara modelos LLM",
        )
        return True

    if cmd == "/celular":
        with state_lock:
            cel = dict(estado_celular)
        registrar_auditoria(remetente, "comando_direto:/celular", cel)
        if not cel:
            enviar_resposta(remetente, "📱 Ainda aguardando a primeira leitura MQTT do celular Samsung SM-A175F.")
            return True
        carreg = "Sim (" + str(cel.get("carregador", "?")) + ")" if cel.get("carregando") else "Não"
        luz = f"{cel['luminosidade_real_lx']} lx" if cel.get("luminosidade_real_lx", -1) >= 0 else "não habilitado"
        enviar_resposta(
            remetente,
            f"📱 *Celular Real ({cel.get('modelo', 'SM-A175F')}):*\n"
            f"🔋 Bateria: *{cel.get('bateria_pct')}%* | Carregando: {carreg} ({cel.get('potencia_w')} W)\n"
            f"🌡️ Temp. Bateria: *{cel.get('temperatura_bateria_c')}°C*\n"
            f"☀️ Luz Real: *{luz}*\n"
            f"📶 Wi-Fi: {cel.get('wifi_sinal_dbm')} dBm ({cel.get('wifi_velocidade_mbps')} Mbps)\n"
            f"👣 Passos: {cel.get('passos')} | 💾 Armazenamento: {cel.get('armazenamento_pct')}%",
        )
        return True

    if cmd == "/status":
        with state_lock:
            st = dict(ultimo_estado)
            atu = st.get("atuadores", {})
            cel = dict(estado_celular)
        registrar_auditoria(remetente, "comando_direto:/status", st)
        linha_cel = (
            f"\n📱 Celular ({cel.get('modelo', 'SM-A175F')}): 🔋 {cel.get('bateria_pct')}% | 🌡️ {cel.get('temperatura_bateria_c')}°C"
            if cel
            else ""
        )
        enviar_resposta(
            remetente,
            f"📊 *Status Atual:*\n"
            f"🌡️ Temp (Ambiente): {st.get('temperatura')}°C\n"
            f"💧 Umidade: {st.get('umidade')}%\n"
            f"💡 Luz (Virtual): {st.get('luminosidade')} lx\n"
            f"🧪 Cenário: {st.get('cenario', 'normal')}\n"
            f"⚙️ Modo: {modo_contexto}\n"
            f"🔌 Atuadores: Ventilador={atu.get('ventilador', 'OFF')} | Lâmpada={atu.get('lampada', 'OFF')} | Bomba={atu.get('bomba_irrigacao', 'OFF')}"
            f"{linha_cel}",
        )
        return True

    if cmd == "/dispositivos":
        res = executar_tool("listar_dispositivos", {}, remetente, {})
        linhas = ["🔌 *Dispositivos Disponíveis:*"]
        for dev, info in res["dispositivos"].items():
            extra = f" (desliga em {info['auto_desliga_em_min']} min)" if info["auto_desliga_em_min"] is not None else ""
            crit = " [2FA]" if info["critico_2fa"] else ""
            linhas.append(f"• `{dev}`{crit}: *{info['estado']}*{extra}")
        enviar_resposta(remetente, "\n".join(linhas))
        return True

    if cmd in {"/ligar", "/desligar"}:
        if len(partes) < 2:
            enviar_resposta(remetente, f"Uso: `{cmd} <ventilador|lampada|bomba> [minutos]`")
            return True
        dev = normalizar_dispositivo(partes[1])
        if not dev:
            registrar_auditoria(remetente, "bloqueio_allowlist", {"comando": texto})
            enviar_resposta(remetente, "🚫 Dispositivo não permitido. Use: `ventilador`, `lampada` ou `bomba`.")
            return True
        acao = "ON" if cmd == "/ligar" else "OFF"
        dur = None
        if len(partes) >= 3 and acao == "ON":
            try:
                dur = float(partes[2])
            except ValueError:
                dur = None

        if dev in SENSITIVE_DEVICES and acao == "ON":
            dur_efetiva = max(0.5, min(dur or 10.0, float(MAX_DEVICE_DURATION_MIN)))
            with state_lock:
                confirmacoes_pendentes[remetente] = {
                    "dev": dev,
                    "acao": "ON",
                    "duracao_min": dur_efetiva,
                    "expira": time.time() + CONFIRMATION_TTL,
                }
            registrar_auditoria(remetente, "2fa_solicitado", {"via": "comando_direto", "dev": dev, "duracao_min": dur_efetiva})
            enviar_resposta(
                remetente,
                f"🔐 *Confirmação de Segurança (2FA):*\nConfirma ligar *{dev}* por {dur_efetiva:g} min?\nResponda *SIM* ou *NAO* (expira em {CONFIRMATION_TTL}s).",
            )
            return True

        res = acionar_dispositivo_seguro(dev, acao, remetente, duracao_min=dur)
        registrar_auditoria(remetente, f"comando_direto:{cmd}", res)
        extra = f" (auto-desligamento em {res['duracao_min']:g} min)" if acao == "ON" else ""
        enviar_resposta(remetente, f"✅ Comando direto executado: *{dev}* -> *{acao}*{extra}.")
        return True

    if cmd == "/grafico":
        img = gerar_grafico()
        registrar_auditoria(remetente, "comando_direto:/grafico", {"gerado": bool(img)})
        if img:
            enviar_resposta(remetente, "📈 Gráfico recente de telemetria:", imagem_path=img)
        else:
            enviar_resposta(remetente, "Ainda não há dados suficientes para gerar o gráfico.")
        return True

    if cmd == "/benchmark":
        prompt_test = [{"role": "user", "content": "Leia o sensor atual e diga se está acima de 28°C."}]
        res_txt = "⚡ *Benchmark Comparativo de Modelos (Groq):*\n"
        resultados_log = []
        for label, url, key, mod in [
            ("Primário", LLM_PRIMARY_BASE_URL, LLM_PRIMARY_API_KEY, LLM_PRIMARY_MODEL),
            ("Secundário", LLM_SECONDARY_BASE_URL, LLM_SECONDARY_API_KEY, LLM_SECONDARY_MODEL),
        ]:
            t0 = time.time()
            try:
                resp = chamar_llm(url, key, mod, prompt_test)
                dt = round((time.time() - t0) * 1000)
                tcalls = resp["choices"][0]["message"].get("tool_calls", [])
                nomes_tc = [c["function"]["name"] for c in tcalls]
                res_txt += f"• *{label}* (`{mod}`): {dt} ms | Tools: {nomes_tc}\n"
                resultados_log.append({"label": label, "model": mod, "ms": dt, "tools": nomes_tc})
            except Exception as e:
                res_txt += f"• *{label}* (`{mod}`): Erro ({e})\n"
                resultados_log.append({"label": label, "model": mod, "erro": str(e)})
        registrar_auditoria(remetente, "comando_direto:/benchmark", resultados_log)
        enviar_resposta(remetente, res_txt)
        return True

    return False


def processar_mensagem(remetente, texto):
    texto = (texto or "").strip()
    if not texto:
        return

    print(f"[H4-Agent] Processando mensagem de {remetente}: '{texto}'")
    registrar_auditoria(remetente, "mensagem_recebida", {"texto": texto})

    # 1. Rate Limit (mensagens por minuto)
    if not verificar_rate_limit(remetente):
        registrar_auditoria(remetente, "bloqueio_rate_limit", {"limite_min": MAX_MESSAGES_PER_MINUTE})
        enviar_resposta(
            remetente,
            f"⏳ *Limite de Segurança Atingido:* máximo de {MAX_MESSAGES_PER_MINUTE} mensagens por minuto. Aguarde alguns segundos e tente novamente.",
        )
        return

    txt_lower = texto.lower()

    # 2. Fluxo de Confirmação 2FA
    with state_lock:
        pend = confirmacoes_pendentes.get(remetente)

    if pend:
        if time.time() > pend["expira"]:
            with state_lock:
                confirmacoes_pendentes.pop(remetente, None)
            if txt_lower in {"sim", "confirmar", "s"}:
                registrar_auditoria(remetente, "2fa_expirado", pend)
                enviar_resposta(remetente, "⌛ Confirmação 2FA expirada por segurança. Solicite o acionamento novamente.")
                return
        elif txt_lower in {"sim", "confirmar", "s"}:
            with state_lock:
                confirmacoes_pendentes.pop(remetente, None)
            res = acionar_dispositivo_seguro(
                pend["dev"],
                pend["acao"],
                remetente,
                duracao_min=pend.get("duracao_min"),
            )
            registrar_auditoria(remetente, "2fa_confirmado", res)
            enviar_resposta(
                remetente,
                f"✅ Confirmação 2FA aceita! Atuador *{pend['dev']}* alterado para *{pend['acao']}* "
                f"(auto-desligamento em {res.get('duracao_min', MAX_DEVICE_DURATION_MIN):g} min).",
            )
            return
        elif txt_lower in {"nao", "não", "cancelar", "n"}:
            with state_lock:
                confirmacoes_pendentes.pop(remetente, None)
            registrar_auditoria(remetente, "2fa_cancelado", pend)
            enviar_resposta(remetente, "❌ Ação crítica cancelada com segurança.")
            return

    # 3. Comandos Diretos (independentes do LLM / modo fallback)
    if texto.startswith("/"):
        if tratar_comando_direto(remetente, texto):
            return

    # 4. Orquestração com Agente LLM (memória curta + loop multi-etapa para encadeamento de tools)
    local_label = "estufa" if modo_contexto == "estufa" else "ambiente monitorado"
    system_prompt = (
        f"Você é o Hermes, assistente inteligente de IoT conversacional, natural e prestativo em português do Brasil.\n"
        f"Contexto atual: {local_label} | Modo de contexto: {modo_contexto} | Tempo máximo de acionamento: {MAX_DEVICE_DURATION_MIN} min.\n"
        f"MAPA DO ECOSSISTEMA QUE VOCÊ MONITORA E CONTROLA:\n"
        f"• *Sensores Virtuais do Ambiente (MQTT):* temperatura (°C), umidade (%), luminosidade simulada (lx) e cenário de simulação — consulte com `ler_sensor` ou histórico com `consultar_historico`.\n"
        f"• *Celular Real do Usuário (Samsung SM-A175F via Home Assistant):* bateria (%), carregando/carregador/potência, saúde da bateria, temperatura real da bateria (°C), sensor de luz real do ambiente (lx), sinal/velocidade Wi-Fi, brilho da tela, passos e armazenamento — consulte com `ler_celular` (use `atualizar=true` se o usuário pedir para atualizar agora).\n"
        f"• *Controles Ao Vivo no Celular Real:* você pode ajustar o brilho da tela (`ajustar_brilho_celular`), fazer o celular falar em voz alta (`falar_no_celular`), mudar modo de som/volume (`ajustar_som_celular`), ativar/desativar Não Perturbe (`controlar_nao_perturbe`) e enviar notificação push (`enviar_notificacao_celular`). (Obs.: lanterna/flash e ligar/desligar Wi-Fi são bloqueados pelo Android — explique isso claramente se pedirem.)\n"
        f"• *Clima Externo Real (Open-Meteo):* temperatura e umidade reais da cidade — consulte com `consultar_clima_externo`.\n"
        f"• *Atuadores Controláveis:* `ventilador`, `lampada` e `bomba_irrigacao` (ação crítica com 2FA) — controle com `controlar_dispositivo` e liste com `listar_dispositivos`.\n"
        f"REGRAS DE AÇÃO E SEGURANÇA:\n"
        f"1. SEMPRE chame as tools reais antes de responder sobre qualquer sensor, celular, clima ou dispositivo. Nunca invente valores.\n"
        f"2. Se o usuário perguntar sobre o telefone/celular (bateria, temperatura, luz real, Wi-Fi, passos, armazenamento), chame `ler_celular` imediatamente!\n"
        f"3. Quando o usuário pedir para ligar ou desligar QUALQUER dispositivo (inclusive bomba_irrigacao), VOCÊ DEVE CHAMAR `controlar_dispositivo` imediatamente — nunca peça confirmação 2FA por conta própria sem chamar a tool, pois é a tool que registra a trava 2FA no sistema.\n"
        f"4. Em pedidos condicionais (ex.: 'tá quente aí? liga o ventilador se passar de 28°'), chame `ler_sensor` (ou `ler_celular`) primeiro e, se a condição for verdadeira, chame `controlar_dispositivo` na rodada seguinte.\n"
        f"5. Se `controlar_dispositivo` retornar `AGUARDANDO_CONFIRMACAO`, avise claramente o usuário para responder SIM (ou !iot SIM se estiver falando consigo mesmo) ou NAO.\n"
        f"REGRAS DE FORMATAÇÃO PARA WHATSAPP:\n"
        f"• NUNCA use tabelas Markdown (|---|---|), NUNCA use `![imagem](...)`, NUNCA use `**negrito**` (no WhatsApp use apenas um asterisco: *negrito*) e NUNCA use títulos com `###`.\n"
        f"• Responda em tom humano, claro e amigável, usando emojis e tópicos curtos (`•`)."
    )

    agora = time.time()
    with state_lock:
        hist_recente = [
            {"role": item["role"], "content": item["content"]}
            for item in historico_chat[remetente]
            if (agora - item["ts"]) <= HISTORICO_TTL_SECONDS
        ]

    messages = [{"role": "system", "content": system_prompt}] + hist_recente + [
        {"role": "user", "content": texto}
    ]
    contexto_turno = {"imagem_path": None}
    tools_chamadas = []

    try:
        final_text = "Ação concluída."
        for _ in range(MAX_TOOL_ROUNDS):
            resp = chamar_llm(LLM_PRIMARY_BASE_URL, LLM_PRIMARY_API_KEY, LLM_PRIMARY_MODEL, messages)
            msg = resp["choices"][0]["message"]
            tool_calls = msg.get("tool_calls") or []

            if not tool_calls:
                final_text = msg.get("content") or "Sem resposta."
                break

            messages.append(msg)
            for tc in tool_calls:
                fn = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                tools_chamadas.append({"tool": fn, "args": args})
                resultado = executar_tool(fn, args, remetente, contexto_turno)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": json.dumps(resultado, ensure_ascii=False),
                })
        else:
            # Se atingiu o limite de rodadas, pede síntese final sem novas tools
            resp_final = chamar_llm(
                LLM_PRIMARY_BASE_URL, LLM_PRIMARY_API_KEY, LLM_PRIMARY_MODEL, messages, use_tools=False
            )
            final_text = resp_final["choices"][0]["message"].get("content") or "Ações executadas com sucesso."

        final_text = limpar_markdown_whatsapp(final_text)
        with state_lock:
            ts_now = time.time()
            historico_chat[remetente].append({"role": "user", "content": texto, "ts": ts_now})
            historico_chat[remetente].append({"role": "assistant", "content": final_text, "ts": ts_now})

        registrar_auditoria(
            remetente,
            "llm_decisao",
            {"texto_usuario": texto, "tools_chamadas": tools_chamadas, "resposta": final_text},
        )
        enviar_resposta(remetente, final_text, imagem_path=contexto_turno.get("imagem_path"))
    except Exception as e:
        print(f"[H4-Agent] [FALLBACK ACIONADO] Falha na API LLM ({e}).")
        registrar_auditoria(remetente, "fallback_acionado", {"erro": str(e), "texto": texto})
        enviar_resposta(
            remetente,
            "⚠️ *[MODO DE CONTINGÊNCIA / FALLBACK ATIVO]*\n"
            "Não foi possível contatar o LLM no momento, mas as automações do Home Assistant continuam ativas.\n"
            "Você pode usar comandos diretos:\n"
            "• `/status` | `/dispositivos` | `/grafico`\n"
            "• `/ligar ventilador` | `/desligar ventilador`\n"
            "• `/ligar lampada` | `/desligar lampada`\n"
            "• `/ligar bomba 10` | `/desligar bomba`",
        )


def verificar_anomalia(temp):
    global ultima_anomalia_alerta_ts
    if temp is None:
        return
    agora = time.time()
    if len(historico_recente_temp) >= 5:
        media = sum(historico_recente_temp) / len(historico_recente_temp)
        desvio = abs(temp - media)
        # Alerta se houver salto abrupto >= 5°C em relação à média recente (cooldown 90s)
        if desvio >= 5.0 and (agora - ultima_anomalia_alerta_ts) > 90:
            ultima_anomalia_alerta_ts = agora
            registrar_auditoria("SYSTEM", "anomalia_detectada", {"temp": temp, "media_recente": round(media, 1)})
            enviar_resposta(
                "ADMIN",
                f"⚠️ *DETECÇÃO DE ANOMALIA:* Temperatura saltou para *{temp}°C* "
                f"(média recente: {media:.1f}°C, variação de {desvio:.1f}°C). Verifique o ambiente ou o sensor!",
            )
    historico_recente_temp.append(temp)


def monitorar_falha_sensor():
    """Thread watchdog que detecta se o sensor parou de publicar (cenário falha_sensor)."""
    global sensor_offline_alertado
    while True:
        time.sleep(5)
        atraso = time.time() - ultima_leitura_ts
        if atraso > 25 and not sensor_offline_alertado:
            sensor_offline_alertado = True
            registrar_auditoria("SYSTEM", "falha_sensor_detectada", {"segundos_sem_dados": int(atraso)})
            enviar_resposta(
                "ADMIN",
                f"🚨 *ALERTA DE SENSOR OFFLINE:* Nenhuma telemetria recebida há {int(atraso)}s. Possível falha no sensor!",
            )


def on_connect(client, userdata, flags, rc):
    print(f"[H4-Agent] Conectado ao Broker MQTT ({MQTT_HOST}:{MQTT_PORT}) com código {rc}")
    client.subscribe("casa/telemetria/estado")
    client.subscribe("casa/celular/estado")
    client.subscribe("casa/atuadores/+/estado")
    client.subscribe("bot/entrada")


def on_message(client, userdata, msg):
    global ultima_leitura_ts, sensor_offline_alertado

    if msg.topic.startswith("casa/atuadores/") and msg.topic.endswith("/estado"):
        dev = msg.topic.split("/")[2]
        val = msg.payload.decode("utf-8", errors="ignore").strip().upper()
        if dev in ALLOWED_DEVICES and val in ALLOWED_ACTIONS:
            with state_lock:
                ultimo_estado.setdefault("atuadores", {})[dev] = val
        return

    try:
        data = json.loads(msg.payload.decode("utf-8", errors="ignore"))
    except Exception:
        return

    if msg.topic == "casa/telemetria/estado":
        ultima_leitura_ts = time.time()
        if sensor_offline_alertado:
            sensor_offline_alertado = False
            enviar_resposta("ADMIN", "✅ *Sensor Restabelecido:* telemetria voltou a ser recebida normalmente.")

        with state_lock:
            atu_atual = ultimo_estado.get("atuadores", {})
            if isinstance(data.get("atuadores"), dict):
                atu_atual.update(data["atuadores"])
            ultimo_estado.update(data)
            ultimo_estado["atuadores"] = atu_atual

        temp = data.get("temperatura")
        umid = data.get("umidade")
        lum = data.get("luminosidade")

        with db_lock:
            conn.execute(
                "INSERT INTO leituras (ts, temperatura, umidade, luminosidade) VALUES (?, ?, ?, ?)",
                (int(time.time()), temp, umid, lum),
            )
            conn.commit()

        verificar_anomalia(temp)

        with state_lock:
            alertas_copia = list(alertas_ativos)

        for al in alertas_copia:
            val = data.get(al["metrica"])
            if val is None:
                continue
            disparou = (al["operador"] == "maior" and val > al["valor"]) or (
                al["operador"] == "menor" and val < al["valor"]
            )
            if disparou:
                enviar_resposta(
                    al["remetente"],
                    f"🚨 *ALERTA PERSONALIZADO:* {al['metrica']} atingiu *{val}* "
                    f"(limite configurado: {al['operador']} que {al['valor']}).",
                )
                registrar_auditoria(al["remetente"], "alerta_disparado", {"alerta": al, "valor_atual": val})
                with state_lock:
                    if al in alertas_ativos:
                        alertas_ativos.remove(al)
                if al.get("id") is not None:
                    with db_lock:
                        conn.execute("DELETE FROM alertas WHERE id = ?", (al["id"],))
                        conn.commit()

    elif msg.topic == "casa/celular/estado":
        with state_lock:
            estado_celular.clear()
            estado_celular.update(data)
            alertas_copia = list(alertas_ativos)
        with db_lock:
            conn.execute(
                "INSERT OR REPLACE INTO estado_kv (chave, valor) VALUES ('estado_celular', ?)",
                (json.dumps(data, ensure_ascii=False),),
            )
            conn.commit()

        mapa_cel = {
            "bateria_celular": data.get("bateria_pct"),
            "temperatura_celular": data.get("temperatura_bateria_c"),
            "luminosidade_celular": data.get("luminosidade_real_lx"),
        }
        for al in alertas_copia:
            if al["metrica"] not in mapa_cel:
                continue
            val = mapa_cel[al["metrica"]]
            if val is None or val < 0:
                continue
            disparou = (al["operador"] == "maior" and val > al["valor"]) or (
                al["operador"] == "menor" and val < al["valor"]
            )
            if disparou:
                enviar_resposta(
                    al["remetente"],
                    f"🚨 *ALERTA PERSONALIZADO (CELULAR):* {al['metrica']} atingiu *{val}* "
                    f"(limite configurado: {al['operador']} que {al['valor']}).",
                )
                registrar_auditoria(al["remetente"], "alerta_disparado", {"alerta": al, "valor_atual": val})
                with state_lock:
                    if al in alertas_ativos:
                        alertas_ativos.remove(al)
                if al.get("id") is not None:
                    with db_lock:
                        conn.execute("DELETE FROM alertas WHERE id = ?", (al["id"],))
                        conn.commit()

    elif msg.topic == "bot/entrada":
        remetente = data.get("remetente", "ADMIN")
        texto = data.get("texto", "")
        threading.Thread(target=processar_mensagem, args=(remetente, texto), daemon=True).start()


mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id="h4-llm-agent-orchestrator")
mqtt_client.on_connect = on_connect
mqtt_client.on_message = on_message

while True:
    try:
        mqtt_client.connect(MQTT_HOST, MQTT_PORT, 60)
        break
    except Exception as e:
        print(f"[H4-Agent] Aguardando Broker MQTT ({e})...")
        time.sleep(2)

def encerrar_graciosamente(signum, frame):
    print(f"[H4-Agent] Sinal {signum} recebido — salvando banco SQLite e encerrando com segurança...")
    try:
        with db_lock:
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.close()
    except Exception as e:
        print(f"[H4-Agent] Aviso ao encerrar SQLite: {e}")
    try:
        mqtt_client.disconnect()
    except Exception:
        pass
    sys.exit(0)


signal.signal(signal.SIGTERM, encerrar_graciosamente)
signal.signal(signal.SIGINT, encerrar_graciosamente)

threading.Thread(target=monitorar_falha_sensor, daemon=True).start()
mqtt_client.loop_forever()
