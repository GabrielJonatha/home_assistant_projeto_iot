# Relatório Técnico — Sistema IoT Inteligente com Agente LLM (Hermes)

**Disciplina:** Internet das Coisas (IoT) — Projeto Unidade III  
**Autores (Dupla):** Gabriel Jonatha e Pedro Henrique  
**Data:** Dezembro de 2026  
**Repositório:** https://github.com/GabrielJonatha/home_assistant_projeto_iot  

---

## 1. Objetivo e Arquitetura da Solução

O sistema integra monitoramento IoT em tempo real, automação determinística, comunicação via WhatsApp e interpretação de linguagem natural por meio de um Agente LLM com *function calling*. A arquitetura foi projetada em **5 containers Docker** desacoplados via **MQTT** e executada em nuvem no **GitHub Codespaces**, com persistência de estado em disco (`.runtime_data/` e `homeassistant/`) e acesso externo HTTPS tanto pelo navegador quanto pelo aplicativo móvel **Home Assistant Companion**.

```mermaid
flowchart LR
    SV["Sensor Virtual (Python)"] -->|"casa/telemetria/estado"| MQTT["Broker MQTT (Mosquitto)"]
    CEL["Smartphone Real (Samsung SM-A175F)"] -->|"HTTPS / WebSocket"| HA["Home Assistant (2 Dashboards + Automações Fixas)"]
    HA <-->|"MQTT (Atuadores, Alertas e casa/celular/estado)"| MQTT
    MQTT <-->|"bot/entrada e bot/saida"| WA["WhatsApp Bridge (Node.js / whatsapp-web.js)"]
    WA <-->|"Texto e Gráficos PNG"| USER["Usuário (WhatsApp)"]
    MQTT <-->|"Telemetria, Comandos e bot/*"| AGENT["Agente LLM Hermes (Python + SQLite + Audit)"]
    AGENT <-->|"Tool Calling"| GROQ["Groq API (openai/gpt-oss-120b)"]
    AGENT -->|"Clima Real"| METEO["Open-Meteo API"]
```

### Princípios Arquiteturais Adotados
1. **Separação entre ponte e inteligência:** o serviço `whatsapp-bridge` (Node.js) realiza apenas o transporte de mensagens e imagens entre WhatsApp e os tópicos MQTT `bot/entrada` e `bot/saida`, sem lógica de negócio.
2. **Regras críticas fora do LLM:** automações de segurança — como ligar o ventilador e disparar alerta quando a temperatura atinge `≥ 30 °C`, além das triggers de bateria, temperatura e luminosidade do celular — rodam de forma determinística no **Home Assistant**, mantendo o sistema operacional mesmo diante de indisponibilidade da API LLM.
3. **Duas fontes de telemetria em dashboards separadas:** o Home Assistant expõe duas dashboards YAML dedicadas: **Sensores Virtuais (IoT)** (com seletor de cenários `normal`, `onda_de_calor`, `queda_umidade`, `anomalia_abrupta` e `falha_sensor`) e **Celular Real (SM-A175F)** (sensores físicos de temperatura da bateria, luminosidade real, bateria e Wi-Fi, além de gráfico comparativo entre sensor virtual e físico).

---

## 2. Ferramentas (Tools) Implementadas no Agente LLM

O agente (`llm-agent/agent_service.py`) utiliza um **loop multi-etapa de tool calling** (até 4 rodadas por turno) combinado com **memória curta de conversa** (últimas 5 interações com TTL de 15 minutos). Isso permite resolver pedidos compostos em uma única mensagem — como *"Tá quente aí? Liga o ventilador se passar de 28°"* (Rodada 1: `ler_sensor`; Rodada 2: `controlar_dispositivo`) — e acompanhar perguntas de continuidade.

| Tool | Parâmetros | Função |
| :--- | :--- | :--- |
| `ler_sensor` | `nome?` | Retorna temperatura, umidade, luminosidade simulada, cenário, atuadores e resumo do celular. |
| `ler_celular` | `atualizar?` | Consulta os sensores reais do Samsung `SM-A175F` (bateria, carga, temperatura, luz real, Wi-Fi, passos, armazenamento) recebidos via `casa/celular/estado`. Se `atualizar=true`, solicita leitura imediata (`command_update_sensors`). |
| `consultar_historico` | `sensor?`, `horas?` | Consulta o banco SQLite (`telemetria.db`) e retorna média, mínimo, máximo e **tendência** (`subindo`, `caindo` ou `estável`). |
| `controlar_dispositivo` | `dispositivo`, `acao`, `duracao_min?` | Aciona `ventilador`, `lampada` ou `bomba_irrigacao` respeitando allowlist, duração máxima e confirmação 2FA na bomba. |
| `criar_alerta` | `metrica`, `operador`, `valor` | Persiste alertas personalizados em SQLite para sensores virtuais (`temperatura`, `umidade`) e do celular (`bateria_celular`, `temperatura_celular`, `luminosidade_celular`). |
| `listar_dispositivos` | — | Lista todos os atuadores, estado atual (`ON`/`OFF`), indicador de 2FA e tempo restante de auto-desligamento. |
| `consultar_clima_externo` | — | Consulta temperatura e umidade externas reais via API Open-Meteo para comparação com o ambiente interno. |
| `definir_modo_contexto` | `modo` | Aplica regras contextuais persistidas (`normal`, `dormir`, `ausente`, `estufa`) ajustando atuadores automaticamente. |
| `gerar_grafico` | — | Gera gráfico PNG (Matplotlib) das últimas 60 leituras no volume compartilhado e anexa automaticamente na resposta do WhatsApp. |

---

## 3. Decisões de Segurança e Governança

Todas as medidas de segurança foram implementadas em código determinístico no backend (independentes da obediência do modelo LLM), protegendo o sistema contra alucinações, *prompt injection* e uso indevido:

| Medida | Implementação Técnica |
| :--- | :--- |
| **Números autorizados** | Filtro estrito em `whatsapp-bridge/index.js` via variável `ALLOWED_NUMBERS` (com normalização para `@c.us`/`@lid`); mensagens de desconhecidos são descartadas e logadas. |
| **Allowlist de ações e tópicos** | O agente valida `ALLOWED_TOOL_NAMES`, `ALLOWED_DEVICES` (`ventilador`, `lampada`, `bomba_irrigacao`) e `ALLOWED_ACTIONS` (`ON`, `OFF`) em runtime no Python; nunca aceita tópicos MQTT arbitrários do LLM. |
| **Confirmação 2FA** | Ligar `bomba_irrigacao` (via LLM ou comando direto) bloqueia a execução e cria pendência com expiração (`CONFIRMATION_TTL_SECONDS=120`), exigindo resposta explícita `SIM` ou `NAO`. |
| **Limites operacionais** | **Rate limit** em janela deslizante de 60s (`MAX_MESSAGES_PER_MINUTE=10` por remetente) e **tempo máximo de acionamento** (`MAX_DEVICE_DURATION_MIN=30`) com `threading.Timer` que desliga automaticamente o atuador e notifica o usuário. |
| **Log de auditoria** | Registro estruturado em JSON Lines (`audit.jsonl`) contendo timestamp, remetente, mensagem original, tools escolhidas, argumentos, recusas/bloqueios, confirmações 2FA, auto-desligamentos e eventos de fallback. |
| **Fallback determinístico** | Em caso de falha na API da Groq, o bot entra em modo de contingência aceitando comandos diretos (`/status`, `/celular`, `/dispositivos`, `/ligar`, `/desligar`, `/grafico`, `/benchmark`, `/ajuda`), enquanto o Home Assistant mantém todas as automações ativas. |
| **Proteção de segredos** | Chaves de API, credenciais, banco de dados e sessão `.wwebjs_auth` ficam isolados em `.env` e `.runtime_data/`, excluídos do versionamento via `.gitignore`. |

---

## 4. Desafios de Criatividade e Aprendizados

Foram implementados **5 desafios criativos** (a ementa exige pelo menos 1):
1. **Integração de Hardware Real (Smartphone Android):** pareamento do `SM-A175F` via Home Assistant Companion App, com dashboard dedicada, triggers determinísticas (bateria baixa `≤ 20%`, carga completa `≥ 95%`, superaquecimento `≥ 38 °C`, controle automático da lâmpada pelo sensor de luz real `< 30 lx` / `> 200 lx`), atualização instantânea com prioridade alta (`ttl: 0`, `priority: high`) e exposição ao Agente LLM via MQTT (`casa/celular/estado`).
2. **Envio de Imagem pelo WhatsApp:** geração sob demanda de gráficos PNG (Matplotlib) tanto pelo comando `/grafico` quanto em linguagem natural, com sanitização automática de Markdown para formatação nativa do WhatsApp.
3. **Integração Externa (Open-Meteo):** cruzamento de temperatura/umidade internas com dados climáticos reais externos.
4. **Detecção de Anomalias e Falha de Sensor:** monitoramento contínuo que detecta saltos abruptos de temperatura (`≥ 5 °C` sobre a média recente) e watchdog que alerta após 25 segundos sem telemetria (`falha_sensor`).
5. **Cenários por Contexto e Análise Comparativa:** modos `normal`/`dormir`/`ausente`/`estufa` persistidos em SQLite (WAL) e comando `/benchmark` comparando latência e assertividade de *tool calling* entre `openai/gpt-oss-120b` e `qwen/qwen3.8-27b`.

**Principais aprendizados:** manter regras críticas no Home Assistant e travas de segurança (allowlist, 2FA e limites) no código Python — em vez de confiar apenas em instruções de prompt — provou-se essencial durante os testes reais (por exemplo, impedindo que o modelo pedisse confirmação 2FA sem registrar a pendência no backend). Além disso, a containerização com persistência em volume do workspace viabilizou operar toda a arquitetura na nuvem (GitHub Codespaces) com custo zero e rápida recuperação após pausas.

---

## 5. Uso Responsável de IA

Durante o desenvolvimento deste projeto, assistentes de código baseados em IA foram utilizados como apoio para estruturar a configuração do ambiente em nuvem (`.devcontainer` para GitHub Codespaces e `docker-compose.yml`), ajustar a configuração de proxy reverso e dashboards YAML do Home Assistant, implementar rotinas de persistência em SQLite, sanitização de Markdown e camada de segurança no `agent_service.py`, bem como organizar a documentação técnica. Todas as escolhas de arquitetura, configuração de chaves e números autorizados, integração prática com o smartphone real, testes ao vivo no WhatsApp e validação completa ponta a ponta das regras de segurança e cenários de falha foram conduzidos e verificados diretamente pelos autores (Gabriel Jonatha e Pedro Henrique).
