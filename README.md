# Sistema IoT Inteligente com Agente LLM (Hermes)

Projeto da **Unidade III** desenvolvido em dupla por **Gabriel Jonatha** e **Pedro Henrique**, integrando **Home Assistant**, **Broker MQTT (Mosquitto)**, **Sensores Virtuais + Sensores Reais de Smartphone (Samsung SM-A175F)**, **WhatsApp (`whatsapp-web.js`)** e um **Agente LLM com Tool Calling** (via Groq API) com camada completa de segurança e governança.

> **Documentação e Entregáveis:**
> - 📄 [Relatório Técnico — 2 a 3 páginas (Markdown)](docs/RELATORIO_TECNICO.md) | [PDF pronto](docs/Relatorio_Tecnico_Projeto_IoT_Unidade_III.pdf)
> - 📘 [Guia Explicativo de Códigos, Ferramentas e Escolhas (Markdown)](docs/GUIA_TECNICO_CODIGO_E_ESCOLHAS.md) | [PDF pronto](docs/Guia_Tecnico_Codigo_e_Escolhas.pdf)
> - 🎬 [Roteiro Teleprompter do Vídeo de 10 minutos (Markdown)](docs/ROTEIRO_VIDEO_10MIN.md) | [PDF pronto](docs/Roteiro_Video_10min_Teleprompter.pdf)

---

## 1. Arquitetura

```mermaid
flowchart LR
    SV["Sensor Virtual (Python)"] -->|"casa/telemetria/estado"| MQTT["Broker MQTT (Mosquitto)"]
    CEL["Celular Real (HA Companion App)"] -->|"HTTPS / WebSocket"| HA["Home Assistant (Dashboards + Automações Fixas)"]
    HA <-->|"MQTT (Sensores, Atuadores, casa/celular/estado)"| MQTT
    MQTT <-->|"bot/entrada e bot/saida"| WA["WhatsApp Bridge (Node.js + whatsapp-web.js)"]
    WA <-->|"Mensagens e Gráficos PNG"| USER["Usuário (WhatsApp)"]
    MQTT <-->|"Telemetria, Comandos e bot/*"| AGENT["Agente LLM Hermes (Python + SQLite + Audit)"]
    AGENT <-->|"Function Calling (OpenAI-compat)"| GROQ["API LLM (Groq)"]
    AGENT -->|"Previsão do Tempo"| METEO["Open-Meteo API"]
```

### Separação de responsabilidades
* **Home Assistant (`homeassistant/`):** concentra entidades MQTT, **2 dashboards exportadas** (*Sensores Virtuais* e *Celular Real*), histórico persistente (`recorder`) e **automações determinísticas** (ex.: alerta crítico `≥ 30 °C` e triggers de bateria/temperatura/luz do celular), garantindo que regras críticas nunca dependam do LLM.
* **Mosquitto (`mosquitto/`):** barramento MQTT desacoplado entre sensores, atuadores, Home Assistant, ponte WhatsApp e Agente LLM.
* **Sensor Virtual (`sensor-virtual/`):** simula temperatura, umidade e luminosidade com **4 cenários de teste** (`onda_de_calor`, `queda_umidade`, `anomalia_abrupta`, `falha_sensor`).
* **WhatsApp Bridge (`whatsapp-bridge/`):** atua estritamente como ponte (`bot/entrada` ↔ `bot/saida`), validando `ALLOWED_NUMBERS` e enviando textos e imagens PNG, sem lógica de decisão.
* **Agente LLM (`llm-agent/`):** orquestra o modelo LLM com **9 tools**, loop multi-etapa (encadeamento de ferramentas), memória curta de conversa, banco SQLite persistente (`telemetria.db`) e log de auditoria (`audit.jsonl`).

---

## 2. Estrutura do Repositório

```text
.
├── .devcontainer/devcontainer.json     # Ambiente pronto para GitHub Codespaces (Docker-in-Docker)
├── docker-compose.yml                  # Orquestração dos 5 containers com volumes persistentes
├── .env.example                        # Modelo de variáveis de ambiente (sem segredos)
├── docs/
│   ├── RELATORIO_TECNICO.md            # Documento técnico (2–3 páginas) + Uso responsável de IA
│   └── ROTEIRO_VIDEO_10MIN.md          # Roteiro cronometrado para gravação da apresentação
├── homeassistant/
│   ├── configuration.yaml              # Proxy reverso, recorder, 2 dashboards YAML e entidades MQTT
│   ├── ui-lovelace.yaml                # Dashboard 1: Sensores Virtuais (IoT)
│   ├── ui-lovelace-celular.yaml        # Dashboard 2: Celular Real (SM-A175F)
│   └── automations.yaml                # Automação fixa >= 30°C + triggers do celular + ponte MQTT
├── llm-agent/
│   ├── agent_service.py                # Agente LLM + 9 tools + segurança + fallback + SQLite
│   └── cli_whatsapp_simulator.py       # Simulador CLI local para testes sem WhatsApp
├── mosquitto/config/mosquitto.conf     # Configuração do broker Eclipse Mosquitto
├── sensor-virtual/sensor_sim.py        # Simulador MQTT de telemetria e cenários de falha/calor
├── whatsapp-bridge/index.js            # Ponte WhatsApp Web <-> MQTT (whatsapp-web.js)
└── scripts/
    ├── codespace_boot.sh               # Auto-start de containers e porta 8123 pública no Codespaces
    └── parar_seguro.sh                 # Parada graciosa + snapshot de backup em .runtime_data/
```

---

## 3. Como Executar

### Opção A — Nuvem Gratuita com GitHub Codespaces *(Recomendado)*
1. No GitHub, clique em **`<> Code` → `Codespaces` → `Create codespace on main`**.
2. Edite o arquivo `.env` criado automaticamente a partir de `.env.example` e preencha:
   * `LLM_PRIMARY_API_KEY` e `LLM_SECONDARY_API_KEY` (chave gratuita da [Groq](https://console.groq.com));
   * `ALLOWED_NUMBERS` e `ADMIN_WHATSAPP` (formato `55DDDNUMERO@c.us`).
3. Suba os 5 containers:
   ```bash
   bash scripts/codespace_boot.sh && docker compose up -d --build
   ```
4. Na aba **Ports**, verifique se a porta **`8123` (Home Assistant)** está como **Public** (mantendo protocolo **HTTP**) e abra a URL HTTPS gerada:
   * Crie sua conta no Home Assistant;
   * Vá em **Configurações → Dispositivos e Serviços → Adicionar Integração → MQTT** (`Broker: mosquitto`, `Porta: 1883`);
   * No menu lateral estarão disponíveis as duas dashboards: **Sensores Virtuais (IoT)** e **Celular Real (SM-A175F)**.
5. **Parear o celular (opcional — sensores reais):** no app **Home Assistant Companion**, cole a mesma URL HTTPS da porta `8123`, faça login e ative os sensores desejados (*Temperatura da bateria*, *Sensor de luz*, *Bateria*).
6. **Parear o WhatsApp:**
   ```bash
   docker logs -f iot-whatsapp-bridge
   ```
   Escaneie o QR Code no WhatsApp (*Dispositivos conectados*). A sessão fica salva em `.runtime_data/wa_auth/`.
7. **Encerrar salvando tudo com segurança:**
   ```bash
   bash scripts/parar_seguro.sh --stop
   ```

### Opção B — Local com Docker Compose
```bash
cp .env.example .env
# Edite o .env com sua chave Groq e números autorizados
mkdir -p .runtime_data/{mosquitto_data,mosquitto_log,shared_data,wa_auth,backups}
docker compose up -d --build
```
Acesse o Home Assistant em `http://localhost:8123` e configure a integração MQTT apontando para `mosquitto:1883`.

### Opção C — Simulador CLI (sem precisar escanear WhatsApp)
```bash
docker exec -it iot-llm-agent python cli_whatsapp_simulator.py
```

---

## 4. Variáveis de Ambiente (`.env.example`)

| Variável | Descrição | Padrão |
| :--- | :--- | :--- |
| `MQTT_HOST` / `MQTT_PORT` | Endereço e porta do broker MQTT (sobrescrito para `mosquitto` no Docker) | `127.0.0.1` / `1883` |
| `LLM_PRIMARY_BASE_URL` | Endpoint compatível com OpenAI | `https://api.groq.com/openai/v1` |
| `LLM_PRIMARY_API_KEY` | Chave da API LLM (nunca versionar) | *(obrigatória)* |
| `LLM_PRIMARY_MODEL` | Modelo principal com tool calling | `openai/gpt-oss-120b` |
| `LLM_SECONDARY_MODEL` | Modelo secundário para `/benchmark` | `qwen/qwen3.8-27b` |
| `ALLOWED_NUMBERS` | Lista separada por vírgula de números autorizados (`@c.us`) | *(obrigatória)* |
| `ADMIN_WHATSAPP` | Destinatário padrão de alertas automáticos do HA e anomalias | *(obrigatória)* |
| `MAX_MESSAGES_PER_MINUTE` | Limite de mensagens por minuto por usuário (Rate Limit) | `10` |
| `MAX_DEVICE_DURATION_MIN` | Tempo máximo de acionamento antes do desligamento automático | `30` |
| `CONFIRMATION_TTL_SECONDS` | Tempo de validade de confirmações 2FA pendentes | `120` |
| `LATITUDE` / `LONGITUDE` / `TIMEZONE` | Localização usada na API Open-Meteo e fuso horário | `-5.7945`, `-35.2110`, `America/Fortaleza` |

---

## 5. Ferramentas do Agente (9 Tools) e Comandos

### Tools implementadas
1. `ler_sensor()` — lê temperatura, umidade, luminosidade simulada, cenário, atuadores e resumo do celular.
2. `ler_celular(atualizar)` — lê bateria, carregamento, temperatura real da bateria, luminosidade real (lx), Wi-Fi, passos e armazenamento do Samsung `SM-A175F` (com opção de solicitar atualização instantânea via MQTT → `command_update_sensors`).
3. `consultar_historico(sensor, horas)` — calcula média, mínimo, máximo e **tendência** (`subindo`, `caindo`, `estável`) a partir do SQLite.
4. `controlar_dispositivo(dispositivo, acao, duracao_min)` — aciona `ventilador`, `lampada` ou `bomba_irrigacao` respeitando allowlist, limite máximo de duração e 2FA na bomba.
5. `criar_alerta(metrica, operador, valor)` — cria alertas persistidos em SQLite para sensores virtuais (`temperatura`, `umidade`) e do celular (`bateria_celular`, `temperatura_celular`, `luminosidade_celular`).
6. `listar_dispositivos()` — mostra todos os atuadores, estado atual, flag 2FA e tempo restante de auto-desligamento.
7. `consultar_clima_externo()` — consulta temperatura e umidade externas reais via Open-Meteo API.
8. `definir_modo_contexto(modo)` — aplica regras contextuais (`normal`, `dormir`, `ausente`, `estufa`).
9. `gerar_grafico()` — gera gráfico PNG (Matplotlib) das últimas leituras e anexa automaticamente na resposta do WhatsApp.

### Comandos Diretos (Fallback — funcionam sem o LLM)
> Ao enviar mensagem para si mesmo no WhatsApp, utilize o prefixo **`!iot `** (ex.: `!iot /status`). De outro número em `ALLOWED_NUMBERS`, envie direto.

* `/ajuda` · `/status` · `/celular` · `/dispositivos` · `/grafico` · `/benchmark`
* `/ligar <ventilador|lampada|bomba> [minutos]` · `/desligar <ventilador|lampada|bomba>`

---

## 6. Segurança e Desafios de Criatividade

* **Segurança (Seção 6):** números autorizados (`ALLOWED_NUMBERS`), allowlist estrita em runtime (tools, dispositivos e ações), confirmação 2FA com expiração (120s) para `bomba_irrigacao`, rate limit (`10 msg/min`), auto-desligamento por tempo máximo (`30 min`), log de auditoria completo (`.runtime_data/shared_data/audit.jsonl`), fallback determinístico e credenciais fora do Git (`.gitignore`).
* **Desafios criativos (Seção 7):**
  1. **Envio de imagem:** gráficos de telemetria em PNG gerados sob demanda pelo WhatsApp.
  2. **Integração extra (Hardware Real + Clima):** sensores reais de smartphone (bateria, temperatura e luz ambiente) integrados em dashboard dedicada, triggers automáticas e consulta pelo Agente LLM + previsão do tempo Open-Meteo.
  3. **Cenários por contexto:** modos `normal`, `dormir`, `ausente` e `estufa` persistidos em SQLite.
  4. **Detecção de anomalias e falhas:** alerta automático de salto abrupto de temperatura (`≥ 5 °C` sobre a média recente) e watchdog de sensor offline (`> 25s` sem telemetria).
  5. **Análise comparativa:** `/benchmark` comparando latência e tool calling entre dois modelos LLM na Groq.

---

## 7. Uso Responsável de IA

O desenvolvimento deste projeto contou com apoio de assistentes de código baseados em IA para acelerar a estruturação do ambiente containerizado (`docker-compose.yml` e `.devcontainer` para GitHub Codespaces), refinar a integração de proxy reverso e dashboards YAML do Home Assistant, implementar a camada de segurança/persistência em SQLite do agente em Python e revisar a documentação técnica. Todas as decisões arquiteturais, configuração das credenciais, testes práticos com o broker MQTT, pareamento do smartphone físico (Home Assistant Companion App), integração real com o WhatsApp e validação ponta a ponta dos cenários de segurança foram conduzidos, depurados e verificados manualmente pelos autores (Gabriel Jonatha e Pedro Henrique).
