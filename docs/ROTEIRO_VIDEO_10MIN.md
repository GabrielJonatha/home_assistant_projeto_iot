# Roteiro Teleprompter — Vídeo de Apresentação (~10 minutos)

**Projeto:** Sistema IoT Inteligente com Agente LLM (Hermes)  
**Dupla:** Gabriel Jonatha e Pedro Henrique  
**Legenda para leitura ao vivo:**
* Texto normal = **O QUE VOCÊ VAI FALAR EM VOZ ALTA**
* Texto entre **`( ... )`** = **APENAS AÇÃO NA TELA (NÃO LER EM VOZ ALTA!)**

---

## (PREPARAÇÃO — FAZER 2 MINUTOS ANTES DE APERTAR GRAVAR)

* (Feche as abas `.env` e `credencial.env` no VS Code para não vazar chave da Groq nem senhas na gravação.)
* (Deixe 3 janelas prontas: **1. Home Assistant**, **2. WhatsApp Web** ou espelhamento do celular, **3. Terminal do Codespace**.)
* (No Home Assistant → **Sensores Virtuais (IoT)**, deixe **Alterar Cenário de Teste** em `normal` e os 3 switches em `OFF`.)
* (No Home Assistant → **Celular Real (SM-A175F)**, clique em **Modo Apresentação (15s)** para ficar `ON`.)
* (No Terminal do Codespace, deixe rodado `docker compose ps` visível para abrir o vídeo.)
* (Abra este roteiro em uma segunda tela ou janela lateral e inicie a gravação!)

---

## BLOCO 1 — Introdução, Containers e Dashboards (`0:00 – 1:00` | ~1 min)

(Mostrar o Terminal do Codespace com `docker compose ps` exibindo os 5 containers `Up`.)

Olá! Eu sou o Gabriel Jonatha, e este é o projeto da Unidade III de Internet das Coisas, desenvolvido em dupla com o Pedro Henrique: um Sistema IoT Inteligente integrando Home Assistant, broker MQTT, WhatsApp e um Agente LLM com ferramentas e camada de segurança.

Para facilitar os testes e garantir reprodutibilidade sem depender de GPU local, toda a nossa infraestrutura está rodando na nuvem no GitHub Codespaces em cinco containers Docker independentes: o broker Mosquitto, o Home Assistant, o sensor virtual, a ponte de WhatsApp e o serviço do Agente LLM, que usa a API da Groq.

(Alternar para o navegador no Home Assistant, abrindo o menu lateral e clicando em **Sensores Virtuais (IoT)**.)

Aqui temos a nossa primeira dashboard, dedicada aos sensores virtuais simulados via MQTT. Podemos ver em tempo real os medidores de temperatura, umidade e luminosidade atualizando a cada cinco segundos, os controles manuais do ventilador, da lâmpada e da bomba de irrigação, um seletor de cenários de teste e os gráficos de histórico das últimas três horas.

(Clicar no menu lateral em **Celular Real (SM-A175F)** e mostrar rapidamente por 10 segundos.)

Além do sensor virtual, também integramos um dispositivo físico real — o meu smartphone Android via Home Assistant Companion App — em uma segunda dashboard dedicada, trazendo temperatura real da bateria, sensor de luz ambiente real e nível de bateria, comparados no mesmo gráfico com o sensor virtual.

---

## BLOCO 2 — Automação Fixa ≥ 30 °C Sem Depender do LLM (`1:00 – 3:00` | ~2 min)

(Voltar para a dashboard **Sensores Virtuais (IoT)** e deixar o WhatsApp visível ao lado ou pronto para alternar.)

Uma decisão central da nossa arquitetura é que regras críticas de segurança nunca dependem da inteligência artificial. Ou seja, se a API da Groq ficar fora do ar, o Home Assistant continua protegendo o ambiente de forma determinística.

(Na dashboard **Sensores Virtuais (IoT)**, clicar em **Alterar Cenário de Teste** e selecionar `onda_de_calor`.)

Vou simular agora uma onda de calor direto pelo dashboard, publicando o cenário `onda_de_calor` via MQTT para o nosso sensor virtual.

(Aguardar alguns segundos mostrando o gauge de **Temperatura** subir gradualmente até ultrapassar `30,0 °C`.)

Veja que a temperatura está subindo rapidamente e a umidade caindo. Assim que a leitura cruza trinta graus Celsius, a automação fixa configurada no arquivo `automations.yaml` do Home Assistant dispara automaticamente.

(Mostrar o switch **Ventilador** mudando sozinho para `ON` no dashboard.)

Perceba que o ventilador acabou de ser ligado sozinho pelo Home Assistant, sem passar pelo Agente LLM. E ao mesmo tempo, o Home Assistant publicou uma mensagem de alerta no tópico MQTT `bot/saida`.

(Alternar para o **WhatsApp** e mostrar a mensagem `🔥 [HOME ASSISTANT] Alerta automático: Temperatura ambiente atingiu >= 30°C. Ventilador ligado!`.)

Aqui no WhatsApp o alerta acabou de chegar em tempo real — e também configuramos o envio de notificação push nativa para o aplicativo do celular. Isso comprova que o fluxo sensor, MQTT, Home Assistant e WhatsApp funciona de ponta a ponta de forma totalmente determinística.

(Voltar ao dashboard **Sensores Virtuais (IoT)**, mudar **Alterar Cenário de Teste** de volta para `normal` e desligar o **Ventilador**.)

Vou voltar o cenário para `normal` e desligar o ventilador para começarmos os testes de controle pelo WhatsApp.

---

## BLOCO 3 — Controle por Comando Direto e Linguagem Natural (`3:00 – 6:00` | ~3 min)

(Deixar o **WhatsApp** em destaque, alternando brevemente para o **Home Assistant** para provar cada acionamento.)

Nosso bot no WhatsApp suporta dois modos de operação: comandos diretos com barra — que servem também como modo de fallback caso a API do LLM falhe — e comandos livres em linguagem natural interpretados pelo Agente LLM.

(No WhatsApp, digitar e enviar: `!iot /status` — explicar o prefixo `!iot ` enquanto aguarda a resposta.)

Como estou enviando mensagens para o meu próprio número conectado no bot, uso o prefixo `!iot` para evitar loops; de outros números autorizados na allowlist, o envio funciona direto sem prefixo.

(Mostrar a resposta do `/status` chegando com temperatura, umidade, luz, atuadores e resumo do celular.)

O comando `/status` responde instantaneamente sem nem chamar o LLM, mostrando todos os sensores, atuadores e o resumo do celular. Agora vou acionar a lâmpada via comando direto de contingência.

(No WhatsApp, digitar e enviar: `!iot /ligar lampada` — mostrar a confirmação e rapidamente mostrar a **Lâmpada** ligada no Home Assistant, depois enviar `!iot /desligar lampada`.)

Lâmpada ligada e refletida no Home Assistant com auto-desligamento de segurança programado, e desligada logo em seguida.

Agora vamos para o diferencial principal: a conversa em linguagem natural com o Agente LLM Hermes, que possui nove ferramentas registradas, suporte a encadeamento de múltiplas chamadas de tool e memória curta de conversa.

(No WhatsApp, digitar e enviar: `!iot Tá quente aí? Dá uma olhada nos sensores e liga o ventilador se passar de 24 graus.`)

Repare nesse pedido condicional. O agente não pode chutar a temperatura: primeiro ele chama a ferramenta `ler_sensor`, analisa que a temperatura atual está acima de vinte e quatro graus, e numa segunda rodada automática do loop de tools ele chama `controlar_dispositivo` para ligar o ventilador.

(Mostrar a resposta natural no WhatsApp e conferir no Home Assistant o **Ventilador** ligado em `ON`.)

Funcionou perfeitamente — ele consultou o dado real, tomou a decisão e acionou o ventilador. Agora vou consultar o histórico armazenado no nosso banco SQLite pedindo também a tendência.

(No WhatsApp, digitar e enviar: `!iot Como foi a temperatura nas últimas 3 horas? Tá subindo ou caindo?`)

(Mostrar a resposta com média, mínimo, máximo e tendência.)

Ele consultou o SQLite através da ferramenta `consultar_historico` e trouxe média, mínimo, máximo e a tendência do período. Agora vou criar um alerta personalizado em linguagem natural.

(No WhatsApp, digitar e enviar: `!iot Me avisa quando a umidade cair abaixo de 40%.`)

(Mostrar a confirmação do alerta criado.)

Esse alerta fica salvo em SQLite — ou seja, mesmo que o servidor reinicie, o alerta continua ativo. E para testar a memória de conversa do agente, vou mandar uma frase curta sem repetir o nome do dispositivo.

(No WhatsApp, digitar e enviar: `!iot Pode desligar ele agora.` — mostrar o agente entendendo pelo contexto que "ele" é o ventilador e desligando.)

Ele manteve o contexto da conversa e desligou o ventilador normalmente.

---

## BLOCO 4 — Segurança, 2FA, Limites e Auditoria (`6:00 – 7:00` | ~1 min)

(Manter o **WhatsApp** aberto e deixar o **Terminal do Codespace** pronto para mostrar o `audit.jsonl`.)

Agora vou demonstrar a camada de segurança — todas as travas rodam em código Python determinístico no backend, e não apenas no prompt do modelo.

(No WhatsApp, digitar e enviar: `!iot Liga a bomba de irrigação por 5 minutos.`)

A bomba de irrigação é classificada como ação crítica. Mesmo eu pedindo explicitamente, o backend bloqueia o acionamento e exige confirmação 2FA com validade de cento e vinte segundos.

(Mostrar a mensagem do bot pedindo confirmação `SIM` ou `NAO`, depois enviar `!iot SIM` e mostrar a bomba ligando no Home Assistant; em seguida desligar com `!iot /desligar bomba`.)

Somente após eu responder `SIM` dentro do prazo é que a bomba é acionada — e já com temporizador automático para desligar em cinco minutos.

Agora vou testar o limite máximo de tempo de acionamento, pedindo cento e vinte minutos, que ultrapassa o teto de trinta minutos configurado no `.env`.

(No WhatsApp, digitar e enviar: `!iot Liga o ventilador por 120 minutos.` — mostrar a resposta ajustando automaticamente para 30 minutos; depois enviar `!iot /desligar ventilador`.)

O sistema não recusa silenciosamente nem deixa ligado para sempre: ele limita automaticamente a trinta minutos e registra o aviso. Além disso, temos filtro de números autorizados na ponte WhatsApp, allowlist estrita de dispositivos e tópicos MQTT, e rate limit de dez mensagens por minuto.

(Alternar para o **Terminal do Codespace** e rodar: `tail -n 10 .runtime_data/shared_data/audit.jsonl`.)

E tudo fica gravado neste log de auditoria em JSON Lines: quem pediu, qual foi a mensagem original, quais ferramentas o LLM decidiu chamar, cada solicitação e confirmação 2FA e qualquer bloqueio ou evento de fallback.

---

## BLOCO 5 — Desafios de Criatividade e Hardware Real (`7:00 – 9:00` | ~2 min)

(Alternar entre **WhatsApp** e a dashboard **Celular Real (SM-A175F)** no Home Assistant.)

Na seção de criatividade, fomos além do mínimo de um desafio e implementamos cinco extensões integradas ao sistema.

Primeiro, a integração com hardware real: o Home Assistant publica continuamente os sensores do meu celular Samsung `SM-A175F` no tópico `casa/celular/estado`, permitindo que o próprio Agente LLM conheça o aparelho.

(No WhatsApp, digitar e enviar: `!iot Qual a bateria, a temperatura e a luminosidade do meu celular agora?`)

(Mostrar a resposta do agente trazendo os dados reais do smartphone e alternar brevemente para a dashboard **Celular Real (SM-A175F)**.)

Aqui na dashboard do celular vemos os mesmos dados reais, o gráfico comparando a temperatura física do aparelho com o sensor virtual, e automações reais: alerta de bateria baixa abaixo de vinte por cento, carga completa acima de noventa e cinco, superaquecimento acima de trinta e oito graus e controle automático da lâmpada usando o sensor de luz real do celular.

(Opcional — se estiver com o celular na mão: cobrir o sensor de luz do celular e clicar no botão **Ler Sensores Agora** na dashboard para mostrar a luminosidade cair abaixo de `30 lx` e acender a **Lâmpada**!)

Em segundo lugar, temos o envio de gráficos em imagem pelo WhatsApp combinado com a integração externa da API de clima Open-Meteo.

(No WhatsApp, digitar e enviar: `!iot Me manda o gráfico recente e compara com o clima lá fora.`)

(Mostrar a imagem PNG do gráfico gerada com Matplotlib chegando no WhatsApp junto com a comparação formatada entre o ambiente interno e o clima real externo.)

O agente gerou a imagem no volume compartilhado, anexou no WhatsApp e cruzou os dados internos com a previsão real externa — já com nosso filtro que limpa tabelas e imagens Markdown para ficar legível no WhatsApp.

Por fim, implementamos modos de contexto — como `dormir`, `ausente` e `estufa` —, detecção automática de anomalias abruptas e falha de sensor, e uma ferramenta de análise comparativa de modelos via comando `/benchmark`.

(No WhatsApp, digitar e enviar: `!iot /benchmark` e mostrar a resposta comparando latência em milissegundos e tool calling dos dois modelos na Groq.)

Aqui vemos em tempo real o tempo de resposta em milissegundos e as tools acionadas pelo modelo primário `openai/gpt-oss-120b` comparado ao secundário `qwen/qwen3.8-27b`.

---

## BLOCO 6 — Arquitetura, Decisões e Aprendizados (`9:00 – 10:00` | ~1 min)

(Abrir no navegador o `README.md` no GitHub ou o `Relatorio_Tecnico_Projeto_IoT_Unidade_III.pdf` exibindo o diagrama da arquitetura.)

Para encerrar, este diagrama resume nossa arquitetura: todos os cinco serviços se comunicam exclusivamente via MQTT, garantindo baixo acoplamento. A ponte WhatsApp não tem lógica de negócio; o Home Assistant concentra visualização, histórico e automações críticas determinísticas; e o Agente LLM concentra a interpretação natural com nove ferramentas, persistência em SQLite e governança rígida.

O maior aprendizado do projeto foi justamente essa fronteira entre inteligência artificial e determinismo: durante os testes, percebemos que não se pode confiar apenas no prompt para impor 2FA ou limites de segurança — colocar essas travas no código Python e manter alertas críticos no Home Assistant tornou a solução muito mais confiável. Além disso, rodar tudo containerizado no GitHub Codespaces com scripts de persistência facilitou conectar o celular real via HTTPS e garantir que qualquer pessoa reproduza o projeto facilmente.

Muito obrigado pela atenção!

(Encerrar a gravação. Depois, desligar o **Modo Apresentação (15s)** no dashboard e rodar `bash scripts/parar_seguro.sh --stop` no Codespace.)
