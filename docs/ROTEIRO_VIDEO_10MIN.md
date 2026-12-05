# Roteiro Cronometrado do Vídeo (~10 minutos)

> **Peso na nota:** 4 de 10 pontos (40%).  
> **Critério Excelente:** *"Claro, no tempo, inclui falhas e segurança, explica decisões."*

---

## Checklist Pré-Gravação (2 minutos antes de apertar REC)

1. **Privacidade:** feche as abas `.env` e `credencial.env` no VS Code para não vazar chave da Groq nem senhas no vídeo.
2. **Estado inicial limpo:**
   * Na dashboard **Sensores Virtuais (IoT)**, deixe **Alterar Cenário de Teste** em **`normal`** e os 3 atuadores em **`OFF`**.
   * Na dashboard **Celular Real (SM-A175F)**, ative o botão **Modo Apresentação (15s)** para os sensores do celular atualizarem rápido durante a gravação.
3. **Janelas lado a lado (ou troca rápida):**
   * Janela 1: **Home Assistant** (com abas *Sensores Virtuais* e *Celular Real*).
   * Janela 2: **WhatsApp Web** (ou espelhamento do celular) para mostrar as mensagens chegando ao vivo.
   * Janela 3: **Terminal do Codespace** com `tail -f .runtime_data/shared_data/audit.jsonl` pronto para provar a auditoria e o *tool calling*.
4. **Áudio:** faça um teste de 5 segundos para confirmar microfone limpo.

---

## Bloco 1 — Sensor Publicando e Dashboards Atualizando (`0:00 – 1:00` | 1 min)

* **O que mostrar na tela:**
  * Rápido `docker compose ps` no terminal do Codespace (mostrando os 5 containers rodando na nuvem).
  * Dashboard **Sensores Virtuais (IoT)** no Home Assistant: aponte os 3 medidores (*gauges*) atualizando a cada 5s, os controles dos atuadores e os gráficos das últimas 3h.
  * Passe brevemente na segunda dashboard **Celular Real (SM-A175F)** mostrando que o sistema também integra hardware físico real (temperatura da bateria, luz ambiente real e bateria do smartphone).
* **O que falar (resumo):**
  > *"Olá! Este é o projeto da Unidade III — Sistema IoT Inteligente com Agente LLM. Toda a stack roda em 5 containers Docker no GitHub Codespaces: Mosquitto MQTT, Home Assistant, Sensor Virtual, Ponte WhatsApp e o Agente LLM Hermes via Groq. Aqui temos duas dashboards separadas por contexto: a dos sensores virtuais simulados em MQTT e uma segunda dedicada aos sensores reais do meu smartphone via Companion App."*

---

## Bloco 2 — Automação Fixa Disparando Alerta no WhatsApp (`1:00 – 3:00` | 2 min)

* **O que fazer na tela:**
  1. Na dashboard **Sensores Virtuais (IoT)**, mude **Alterar Cenário de Teste** de `normal` para **`onda_de_calor`**.
  2. Mostre a temperatura subindo no gauge até cruzar **`30 °C`**.
  3. Mostre o **Ventilador** mudando para **ON** sozinho e o alerta **`🔥 [HOME ASSISTANT] Alerta automático: Temperatura ambiente atingiu >= 30°C...`** chegando no WhatsApp (e como push no celular).
  4. Volte o cenário para **`normal`** e desligue o ventilador.
* **O que falar (resumo):**
  > *"Um ponto chave da nossa arquitetura é que regras críticas de segurança não dependem da IA. Ao ativar o cenário 'onda_de_calor', assim que a temperatura passa de 30 °C, uma automação fixa do Home Assistant liga o ventilador imediatamente e publica o alerta no tópico MQTT `bot/saida`, que chega no WhatsApp e por push no celular — funcionando mesmo se a API do LLM estiver fora do ar."*

---

## Bloco 3 — Controle por Comando Direto e Linguagem Natural (`3:00 – 6:00` | 3 min)

* **Parte A — Comandos Diretos / Fallback (`~1 min`):**
  * Envie no WhatsApp:
    ```text
    !iot /status
    !iot /ligar lampada
    ```
  * Mostre a **Lâmpada** acendendo no dashboard do Home Assistant e explique que esses comandos com `/` funcionam em modo **Fallback** mesmo se a API do LLM cair.
  * Desligue com `!iot /desligar lampada`.

* **Parte B — Linguagem Natural + Encadeamento de Tools + Memória (`~2 min`):**
  * Envie mensagens naturais (mostrando o Home Assistant reagindo ao vivo):
    1. **Ação condicional (encadeamento de 2 tools):**
       ```text
       !iot Tá quente aí? Dá uma olhada nos sensores e liga o ventilador se passar de 24 graus.
       ```
       *(Mostre no dashboard o Ventilador ligando e explique que o LLM chamou `ler_sensor` na rodada 1 e `controlar_dispositivo` na rodada 2!)*
    2. **Histórico com tendência:**
       ```text
       !iot Como foi a temperatura nas últimas 3 horas? Tá subindo ou caindo?
       ```
    3. **Alerta personalizado + Memória de conversa:**
       ```text
       !iot Me avisa quando a umidade cair abaixo de 40%.
       ```
       *(E uma pergunta curta de continuidade, ex.: `!iot Pode desligar o ventilador agora.` — provando a memória curta de conversa!)*

---

## Bloco 4 — Segurança, Recusa, 2FA e Auditoria (`6:00 – 7:00` | 1 min)

* **O que fazer na tela:**
  1. **Confirmação 2FA na ação crítica:**
     ```text
     !iot Liga a bomba de irrigação por 5 minutos.
     ```
     * Mostre o bot **bloqueando** e pedindo confirmação 2FA.
     * Responda `!iot SIM` → mostre a **Bomba de Irrigação** ligando no Home Assistant com auto-desligamento programado para 5 min! *(Depois desligue com `!iot /desligar bomba`.)*
  2. **Limite de tempo máximo (30 min):**
     ```text
     !iot Liga o ventilador por 120 minutos.
     ```
     * Mostre que o backend limita automaticamente ao teto de segurança de **30 minutos**.
  3. **Log de Auditoria ao vivo:**
     * Mostre rapidamente o terminal com `audit.jsonl` exibindo quem pediu, qual texto chegou, quais tools o agente chamou, o evento `2fa_solicitado` e `2fa_confirmado`.
* **O que falar (resumo):**
  > *"Todas as travas de segurança ficam no código Python e não apenas no prompt: lista de números autorizados na ponte WhatsApp, allowlist estrita de dispositivos e tools, 2FA com validade de 120 segundos para a bomba, rate limit de 10 mensagens por minuto, auto-desligamento em no máximo 30 minutos e auditoria completa em `audit.jsonl`."*

---

## Bloco 5 — Desafios de Criatividade e Hardware Real (`7:00 – 9:00` | 2 min)

* **O que fazer na tela (escolha 3 rápidas que dão alto impacto visual):**
  1. **Hardware Real do Celular no Agente LLM + Sensor de Luz:**
     * Envie no WhatsApp:
       ```text
       !iot Qual a bateria, a temperatura e a luminosidade do meu celular agora?
       ```
     * Mostre a dashboard **Celular Real (SM-A175F)** e o gráfico comparando a temperatura real da bateria com a temperatura virtual.
     * *(Opcional ao vivo: cubra o sensor de luz do celular e clique em **Ler Sensores Agora** — abaixo de 30 lx a Lâmpada acende sozinha e avisa no WhatsApp!)*
  2. **Envio de Gráfico PNG + Clima Externo (Open-Meteo):**
     ```text
     !iot Me manda o gráfico recente e compara com o clima lá fora.
     ```
     * Mostre a imagem PNG chegando no WhatsApp com a análise comparativa limpa.
  3. **Análise Comparativa de Modelos (`/benchmark`) e Falha/Anomalia:**
     ```text
     !iot /benchmark
     ```
     * Mostre a comparação de tempo de resposta (ms) e *tool calling* entre os dois modelos na Groq (`openai/gpt-oss-120b` vs `qwen/qwen3.8-27b`). Mencione também os cenários `anomalia_abrupta` e `falha_sensor` com watchdog automático.

---

## Bloco 6 — Arquitetura, Decisões e Aprendizados (`9:00 – 10:00` | 1 min)

* **O que mostrar na tela:** abra o diagrama de arquitetura no `README.md` (ou `docs/RELATORIO_TECNICO.md`).
* **O que falar (resumo):**
  > *"Para fechar, nossa arquitetura desacopla todos os módulos via MQTT: a ponte WhatsApp não toma decisões, o Home Assistant garante as automações determinísticas e os dashboards, e o Agente LLM fica isolado em Python com 9 tools, SQLite persistente e travas rígidas de segurança. Rodar tudo containerizado no GitHub Codespaces com persistência local facilitou conectar o celular real via HTTPS e garantir reprodutibilidade. O principal aprendizado foi separar o que deve ser flexível com IA do que precisa ser 100% determinístico por segurança. Obrigado!"*

---

### Dica Final Pós-Gravação
* Lembre de desligar o **Modo Apresentação (15s)** no dashboard do celular após gravar e rodar `bash scripts/parar_seguro.sh --stop` no Codespace para salvar tudo e pausar sua cota.
* Para gerar o **PDF de 2–3 páginas** a partir de `docs/RELATORIO_TECNICO.md`: abra o arquivo no VS Code (com a extensão *Markdown PDF*) ou abra no GitHub e use **Imprimir → Salvar como PDF**!
