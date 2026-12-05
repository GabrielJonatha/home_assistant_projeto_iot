# Projeto Unidade III — IoT + Home Assistant + WhatsApp + LLM (Groq)

Pacote pronto para execução tanto em **Desktop com Admin (Docker Compose)** quanto em **Máquinas sem privilégio de Admin (Python `.venv` + `amqtt`)**.

> **Aviso de Segurança:** O arquivo `.env` já está preenchido localmente neste pacote para facilitar seus testes, mas está listado no `.gitignore` para não vazar sua chave da Groq caso você suba o projeto no GitHub.

---

## Modo 1: Desktop com Admin (Windows + Docker Desktop)

1. **Liberar porta 8123 no Firewall do Windows (PowerShell como Administrador):**
   ```powershell
   New-NetFirewallRule -DisplayName "Home Assistant 8123" -Direction Inbound -LocalPort 8123 -Protocol TCP -Action Allow
   ```
2. **Subir os 5 containers:**
   ```powershell
   docker compose up -d --build
   docker compose ps
   ```
3. **Configurar o Home Assistant + Celular:**
   - Acesse `http://localhost:8123` -> crie o usuário -> **Configurações -> Dispositivos e Serviços -> Adicionar Integração -> MQTT** -> Broker: `mosquitto`.
   - Descubra seu IP local com `ipconfig` e conecte o app **Home Assistant** no celular em `http://SEU_IP:8123`.
4. **Conectar WhatsApp ou Simulador CLI:**
   - QR Code WhatsApp: `docker logs -f iot-whatsapp-bridge`
   - Simulador CLI: `docker exec -it iot-llm-agent python cli_whatsapp_simulator.py`
5. **Parar tudo:**
   ```powershell
   docker compose down
   ```

---

## Modo 2: Máquina Linux sem Privilégio de Admin (`.venv` Zero-Root)

```bash
chmod +x setup_e_rodar.sh
./setup_e_rodar.sh
```
Para encerrar os serviços em segundo plano:
```bash
pkill -f "amqtt -c broker_local.yaml" || true
pkill -f "sensor_sim.py" || true
pkill -f "agent_service.py" || true
pkill -f "node index.js" || true
```
