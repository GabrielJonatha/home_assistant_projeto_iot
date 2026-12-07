# Guia Técnico de Estudo — Códigos, Ferramentas e Decisões de Arquitetura

**Projeto:** Sistema IoT Inteligente com Agente LLM (Hermes)  
**Dupla:** Gabriel Jonatha e Pedro Henrique  
**Objetivo deste documento:** Servir como guia claro e direto para a dupla dominar cada arquivo, ferramenta e escolha de engenharia do projeto antes de gravar o vídeo e responder a eventuais perguntas da banca/professor.

---

## 1. Visão Geral: Por que escolhemos cada tecnologia?

| Tecnologia / Ferramenta | Papel no Projeto | Por que foi escolhida (e alternativa descartada) |
| :--- | :--- | :--- |
| **Docker + Docker Compose** | Orquestra os 5 serviços com rede interna isolada e volumes persistentes | Garante reprodutibilidade ("funciona igual em qualquer máquina"), isola dependências (Python 3.12, Node 20 + Chromium, Home Assistant, Mosquitto) e facilita subida com 1 comando (`docker compose up -d`). |
| **GitHub Codespaces + `.devcontainer`** | Ambiente de execução em nuvem gratuito (8 GB RAM, 60h/mês grátis) | Rodar 5 containers + Chromium localmente pesava e exigia liberar firewall/roteador para o celular. O Codespaces já entrega Docker-in-Docker + URL HTTPS pública na porta `8123` pronta para o Home Assistant Companion App. *(Google Colab não suporta Docker; Render/Railway grátis têm ≤ 512 MB RAM e travariam com HA + Chromium).* |
| **Eclipse Mosquitto (MQTT)** | Barramento central de mensageria leve (TCP 1883) | Padrão da indústria em IoT. Desacopla totalmente sensores, atuadores, Home Assistant, WhatsApp e Agente LLM: se um componente reinicia, os demais continuam rodando e recuperam o último estado via mensagens `retain: true`. |
| **Home Assistant** | Dashboard, histórico (`recorder`), automações fixas e ponte com o smartphone | Exigência da ementa e referência open-source em automação residencial. Mantém **regras críticas fora do LLM** (determinísticas) e permite exportar dashboards YAML versionáveis no Git. |
| **Groq API (`openai/gpt-oss-120b` e `qwen/qwen3.8-27b`)** | Motor LLM com *tool calling* em nuvem (compatível com SDK OpenAI) | Dispensa GPU local cara, entrega latência baixíssima (~300–800 ms) e suporta *function calling* estruturado + comparação direta entre 2 modelos (`/benchmark`). |
| **`whatsapp-web.js` (Node.js + Chromium)** | Ponte WhatsApp ↔ MQTT (`bot/entrada` e `bot/saida`) | Biblioteca sugerida na ementa, sem custo de API e capaz de enviar texto e mídia PNG (`MessageMedia`). Fica isolada como ponte burra para facilitar troca futura pela WhatsApp Cloud API oficial sem alterar uma linha do Agente LLM. |
| **SQLite em modo WAL (`telemetria.db`)** | Persistência de leituras, alertas personalizados, modo de contexto e estado do celular | Zero servidor de banco extra (leve e embarcado em arquivo único). O modo WAL (*Write-Ahead Logging*) permite leituras e escritas concorrentes seguras entre threads e evita corrupção se o Codespace pausar. |
| **Matplotlib (`Agg`)** | Geração de gráficos PNG de telemetria sob demanda | Backend `Agg` renderiza imagens sem interface gráfica dentro do container Linux e salva no volume compartilhado (`shared_data`) para o `whatsapp-bridge` enviar ao usuário. |
| **Open-Meteo API** | Consulta de clima externo real (temperatura e umidade) | Gratuita, rápida e **sem necessidade de chave de API**, permitindo cruzar clima real externo com sensores internos. |
| **Home Assistant Companion App (Samsung SM-A175F)** | Hardware físico real (bateria, temperatura da bateria, sensor de luz real, Wi-Fi) | Eleva o projeto além da simulação pura sem depender de ESP32 físico, provando integração real de hardware via HTTPS/WebSocket + MQTT (`casa/celular/estado`). |

---

## 2. Anatomia do Código (Arquivo por Arquivo)

### 2.1. Orquestração e Nuvem

#### `docker-compose.yml`
* Define os **5 serviços** (`mosquitto`, `homeassistant`, `sensor-virtual`, `llm-agent`, `whatsapp-bridge`) na mesma rede interna Docker, onde o hostname `mosquitto` resolve automaticamente para o broker.
* **Persistência em `./.runtime_data/`:** em vez de volumes nomeados internos do Docker (que seriam perdidos em um *Rebuild Container*), todos os dados vivos (`wa_auth`, `shared_data`, `mosquitto_data`) são montados em `.runtime_data/` dentro do workspace persistente do Codespace (e ignorados pelo `.gitignore`).
* **`stop_grace_period: 15s–30s`:** dá tempo para o Home Assistant, o SQLite e o Chromium fecharem arquivos com segurança antes de encerrar.

#### `.devcontainer/devcontainer.json` e `scripts/`
* Fixa a imagem `ubuntu-24.04` LTS com `docker-in-docker:2` (`"moby": false`, usando Docker CE oficial — evitando incompatibilidade do `moby-cli` no Ubuntu mais recente).
* `postCreateCommand` cria `.env` a partir do `.env.example` no primeiro boot.
* `postStartCommand` executa `scripts/codespace_boot.sh` toda vez que o Codespace acorda da pausa: garante permissões em `.runtime_data/`, sobe os containers (`docker compose up -d`) e roda `gh codespace ports visibility 8123:public` para o app do celular voltar a conectar automaticamente.
* `scripts/parar_seguro.sh`: para todos os containers com `docker compose stop -t 30`, cria backup `.tar.gz` rotativo (mantém os 3 últimos) em `.runtime_data/backups/` e, com `--stop`, pausa o Codespace para economizar a cota de 60h/mês.

---

### 2.2. Sensor Virtual (`sensor-virtual/sensor_sim.py`)
* Script Python leve com `paho-mqtt` que publica um JSON a cada **5 segundos** em `casa/telemetria/estado` (com `retain=True`).
* Escuta dois tipos de tópico:
  * `casa/atuadores/+/set`: atualiza o estado do `ventilador`, `lampada` ou `bomba_irrigacao` e publica a confirmação em `casa/atuadores/<dev>/estado`.
  * `casa/simulacao/cenario_set`: troca o comportamento da simulação ao vivo entre `normal`, `onda_de_calor` (temperatura sobe até 38 °C), `queda_umidade` (cai até 20%), `anomalia_abrupta` (saltos aleatórios de 35–42 °C) e `falha_sensor` (para de publicar, testando nosso watchdog).

---

### 2.3. Home Assistant (`homeassistant/`)

#### `configuration.yaml`
* **`recorder: commit_interval: 5`:** força gravação do banco do HA em disco a cada 5s (protege histórico contra pausas inesperadas do Codespace).
* **`http: use_x_forwarded_for: true` + `trusted_proxies`:** indispensável para aceitar o túnel HTTPS reverso do GitHub Codespaces sem retornar erro `400: Bad Request`.
* **`input_boolean.modo_apresentacao_celular`:** chave virtual que ativa/desativa atualização automática do celular a cada 15s durante demonstrações.
* **`lovelace: dashboards:`** registra **duas dashboards YAML separadas** no menu lateral (`Sensores Virtuais (IoT)` e `Celular Real (SM-A175F)`), usando a sintaxe atual do Home Assistant 2026.
* **`mqtt:`** declara os sensores virtuais, o seletor `select.simulador_de_cenario` (permite disparar cenários direto pela UI) e os 3 switches (`ventilador`, `lampada`, `bomba_irrigacao`).

#### `ui-lovelace.yaml` e `ui-lovelace-celular.yaml`
* **Dashboard 1 (`ui-lovelace.yaml`):** 3 *gauges* com faixas de severidade (verde/amarelo/vermelho em 30 °C), controles dos 3 atuadores, seletor de cenário e 3 gráficos de histórico de 3h.
* **Dashboard 2 (`ui-lovelace-celular.yaml`):** *gauges* reais de temperatura da bateria, luminosidade real e bateria do `SM-A175F`, botão **Ler Sensores Agora** (dispara `command_update_sensors` com `ttl: 0` e `priority: high` para acordar o Android/Samsung imediatamente), botão **Modo Apresentação (15s)**, lista de telemetria (sem GPS nem IP público por privacidade), controles das triggers e gráfico comparativo **Temperatura Real vs. Virtual**.

#### `automations.yaml`
Contém todas as regras **determinísticas (sem LLM)**:
1. **`auto_calor_critico_30c`:** se `sensor.temperatura_ambiente >= 30 °C`, liga `switch.ventilador`, publica alerta no WhatsApp (`bot/saida`) e envia push para o celular (`notify.mobile_app_sm_a175f`).
2. **Triggers do Celular (`SM-A175F`):** bateria baixa (`≤ 20%` fora do carregador), bateria cheia (`≥ 95%` carregando), temperatura alta (`≥ 38 °C` liga ventilador), luz baixa (`< 30 lx` acende lâmpada) e luz alta (`> 200 lx` apaga lâmpada).
3. **`celular_publicar_telemetria_mqtt`:** sempre que um sensor do celular muda (e a cada 1 min + boot), publica um JSON limpo com `retain: true` no tópico `casa/celular/estado`, permitindo que o Agente LLM consulte o smartphone sem precisar de token REST do Home Assistant.
4. **`celular_atualizar_sob_demanda_mqtt` e `celular_modo_apresentacao_refresh`:** enviam `command_update_sensors` com alta prioridade (`ttl: 0`, `priority: high`) ao app Android quando solicitado pelo botão, pelo Modo Apresentação ou pelo Agente LLM via `casa/celular/atualizar`.

---

### 2.4. Ponte WhatsApp (`whatsapp-bridge/index.js`)
* **Princípio da ponte burra:** não interpreta intenção nem decide ações — só conecta WhatsApp ↔ MQTT.
* **Autenticação persistente:** `LocalAuth({ dataPath: './.wwebjs_auth' })` salva a sessão no volume `.runtime_data/wa_auth`, evitando escanear QR Code a cada reinício.
* **Segurança de origem (`isAuthorized`):** valida remetentes contra `ALLOWED_NUMBERS` (suportando `@c.us`, `@lid` e normalização de dígitos para o 9º dígito brasileiro).
* **Anti-loop (`sentMessageIds` + prefixo `!iot `):** ignora IDs de mensagens enviadas pelo próprio bot e exige prefixo `!iot ` quando o usuário envia mensagem para si mesmo (`msg.fromMe`), impedindo loops infinitos.
* **Envio de mídia:** ao receber `imagem_path` em `bot/saida`, lê o PNG do volume compartilhado `/shared_data` (com retry de 250ms contra race condition de disco) e envia via `MessageMedia.fromFilePath`.

---

### 2.5. Agente LLM e Camada de Segurança (`llm-agent/agent_service.py`)

Este é o cérebro do projeto. Seus principais mecanismos são:

1. **Loop Multi-Etapa de *Tool Calling* (`MAX_TOOL_ROUNDS = 4`):**
   * Quando o usuário pede algo composto (*"Tá quente aí? Liga o ventilador se passar de 28°"*), uma única chamada ao LLM não basta. O loop executa a tool da rodada 1 (`ler_sensor`), devolve o JSON real ao modelo e permite que ele decida chamar `controlar_dispositivo` na rodada 2 antes de formular a resposta final.
2. **Memória Curta de Conversa (`historico_chat`):**
   * Mantém em memória as últimas 5 trocas (10 mensagens) por remetente com TTL de 15 minutos, permitindo conversas naturais (*"E a umidade?"*, *"Pode desligar ele"*).
3. **As 9 Tools declaradas (`TOOLS` + `ALLOWED_TOOL_NAMES`):**
   * `ler_sensor`, `ler_celular`, `consultar_historico` (com cálculo de **tendência** comparando a média da primeira metade vs. segunda metade da janela), `controlar_dispositivo`, `criar_alerta`, `listar_dispositivos`, `consultar_clima_externo`, `definir_modo_contexto` e `gerar_grafico`.
4. **Camada de Segurança Determinística (nunca delegada apenas ao prompt):**
   * **Allowlist em runtime:** valida `ALLOWED_TOOL_NAMES`, `ALLOWED_DEVICES` e `ALLOWED_ACTIONS` dentro de `executar_tool()` e `acionar_dispositivo_seguro()`. O LLM nunca controla tópicos MQTT diretamente.
   * **2FA com expiração (`confirmacoes_pendentes`):** `bomba_irrigacao` ON bloqueia e aguarda `SIM` ou `NAO` em até `CONFIRMATION_TTL_SECONDS` (120s).
   * **Rate Limit (`verificar_rate_limit`):** janela deslizante de 60 segundos (`deque` por remetente) bloqueando acima de `MAX_MESSAGES_PER_MINUTE` (10 msg/min).
   * **Tempo máximo de acionamento (`threading.Timer`):** todo acionamento `ON` agenda um timer de desligamento automático limitado a `MAX_DEVICE_DURATION_MIN` (30 min), cancelado se o usuário desligar manualmente antes.
   * **Auditoria completa (`audit.jsonl`):** cada mensagem recebida, decisão do LLM, tool chamada, 2FA, bloqueio e fallback é gravado em JSON Lines.
   * **Fallback operacional (`tratar_comando_direto`):** comandos com `/` (`/status`, `/celular`, `/dispositivos`, `/ligar`, `/desligar`, `/grafico`, `/benchmark`, `/ajuda`) rodam localmente sem chamar a API da Groq; se a Groq der erro ou timeout, o bloco `except` informa o usuário e lista os comandos diretos disponíveis.
5. **Persistência e Confiabilidade:**
   * Thread dedicada por mensagem (`threading.Thread`) para não travar o heartbeat MQTT enquanto espera a Groq; acesso ao SQLite protegido por `db_lock`.
   * Tabelas `leituras`, `alertas` e `estado_kv` (modo de contexto + estado do celular) em SQLite WAL, com handler `SIGTERM`/`SIGINT` que executa `PRAGMA wal_checkpoint(TRUNCATE)` ao parar o container.
   * **Watchdogs proativos:** `verificar_anomalia()` detecta saltos `≥ 5 °C` sobre a média recente; `monitorar_falha_sensor()` alerta se passarem mais de 25s sem telemetria.
   * **Sanitizador WhatsApp (`limpar_markdown_whatsapp`):** remove sintaxes quebradas no WhatsApp (`![img](...)`, tabelas `|---|`, `**negrito**`, `###`) antes de publicar em `bot/saida`.

---

## 3. Perguntas Prováveis do Professor (Cola Rápida)

* **"Por que não colocaram a regra dos 30 °C dentro do Agente LLM?"**  
  *Porque regras críticas de segurança precisam ser determinísticas, rápidas e independentes de internet ou API externa. No Home Assistant, ela continua funcionando mesmo se a Groq cair.*
* **"Como vocês garantem que um usuário não autorizado ou um *prompt injection* não publique num tópico MQTT perigoso?"**  
  *Em duas camadas: primeiro o `whatsapp-bridge` descarta qualquer número fora de `ALLOWED_NUMBERS`; segundo, o `agent_service.py` nunca expõe um comando genérico de publish MQTT ao LLM — ele só aceita as 9 tools da allowlist e valida dispositivo/ação em código Python antes de montar o tópico fixo `casa/atuadores/{dev}/set`.*
* **"Por que o LLM não rodou localmente com Ollama?"**  
  *A ementa permite modelo local ou API de nuvem com tool calling. Usar Groq com `openai/gpt-oss-120b` permitiu rodar todo o ecossistema em nuvem gratuita (GitHub Codespaces, sem GPU) com respostas abaixo de 1 segundo e ainda possibilitou o `/benchmark` comparando dois modelos de grande porte.*
* **"Por que usar MQTT em vez de chamar a API REST do Home Assistant diretamente no agente?"**  
  *O MQTT desacopla todos os serviços em um único barramento assíncrono, dispensa tokens de longa duração do Home Assistant no código do agente e ainda mantém retenção automática (`retain: true`) do último estado dos sensores virtuais e do celular.*
* **"Qual o risco do `whatsapp-web.js` e como vocês mitigaram?"**  
  *Por ser uma biblioteca não oficial, há risco de bloqueio do número e mudanças no WhatsApp Web. Mitigamos isolando a ponte em um container separado (fácil de trocar pela Cloud API da Meta), usando rate limit, recomendando chip secundário e nunca versionando `.wwebjs_auth` no Git.*
