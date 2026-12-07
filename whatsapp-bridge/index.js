const { Client, LocalAuth, MessageMedia } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');
const mqtt = require('mqtt');
const fs = require('fs');

const MQTT_HOST = process.env.MQTT_HOST || 'mosquitto';
const MQTT_PORT = process.env.MQTT_PORT || '1883';
const ALLOWED_NUMBERS = (process.env.ALLOWED_NUMBERS || '')
    .split(',')
    .map(n => n.trim())
    .filter(Boolean);
const ALLOWED_DIGITS = new Set(ALLOWED_NUMBERS.map(n => n.replace(/\D/g, '')).filter(Boolean));
const ADMIN_WHATSAPP = process.env.ADMIN_WHATSAPP || ALLOWED_NUMBERS[0] || '';

const mqttClient = mqtt.connect(`mqtt://${MQTT_HOST}:${MQTT_PORT}`, {
    clientId: 'h3-whatsapp-bridge',
    reconnectPeriod: 3000
});

const waClient = new Client({
    authStrategy: new LocalAuth({ dataPath: './.wwebjs_auth' }),
    puppeteer: {
        executablePath: process.env.PUPPETEER_EXECUTABLE_PATH || '/usr/bin/chromium',
        headless: true,
        args: [
            '--no-sandbox',
            '--disable-setuid-sandbox',
            '--disable-dev-shm-usage',
            '--disable-gpu',
            '--no-first-run',
            '--no-zygote'
        ]
    }
});

let waReady = false;
const sentMessageIds = new Set();

function isAuthorized(senderId, rawFrom) {
    if (ALLOWED_NUMBERS.length === 0) return true;
    if (ALLOWED_NUMBERS.includes(senderId) || ALLOWED_NUMBERS.includes(rawFrom)) return true;
    const digitsSender = (senderId || '').replace(/\D/g, '');
    const digitsRaw = (rawFrom || '').replace(/\D/g, '');
    return (digitsSender && ALLOWED_DIGITS.has(digitsSender)) || (digitsRaw && ALLOWED_DIGITS.has(digitsRaw));
}

function trackSentMessage(sentMsg) {
    const id = sentMsg && sentMsg.id && sentMsg.id._serialized;
    if (!id) return;
    sentMessageIds.add(id);
    if (sentMessageIds.size > 200) {
        const first = sentMessageIds.values().next().value;
        sentMessageIds.delete(first);
    }
}

console.log('[H3-Bridge] Inicializando Chromium + WhatsApp Web...');

waClient.on('loading_screen', (percent, message) => {
    console.log(`[H3-Bridge] Carregando WhatsApp Web: ${percent}% (${message})`);
});

waClient.on('qr', (qr) => {
    console.log('\n============================================================');
    console.log('[H3-Bridge] ESCANEIE O QR CODE ABAIXO NO SEU WHATSAPP:');
    console.log('============================================================\n');
    qrcode.generate(qr, { small: true });
});

waClient.on('authenticated', () => {
    console.log('[H3-Bridge] Sessão autenticada com sucesso (.wwebjs_auth salva).');
});

waClient.on('auth_failure', (msg) => {
    waReady = false;
    console.error(`[H3-Bridge] Falha na autenticação WhatsApp: ${msg}`);
});

waClient.on('disconnected', (reason) => {
    waReady = false;
    console.warn(`[H3-Bridge] WhatsApp desconectado (${reason}). Reinicie ou escaneie o QR novamente se necessário.`);
});

waClient.on('ready', () => {
    waReady = true;
    console.log('[H3-Bridge] WhatsApp conectado e operacional!');
    console.log(`[H3-Bridge] Números autorizados: ${ALLOWED_NUMBERS.length} | Admin: ${ADMIN_WHATSAPP || 'não definido'}`);
});

waClient.on('message_create', async (msg) => {
    if (msg.id && sentMessageIds.has(msg.id._serialized)) return;
    if (msg.from.endsWith('@g.us') || msg.from === 'status@broadcast') return;

    let texto = (msg.body || '').trim();
    if (!texto) return;

    let remetenteFinal = msg.from;

    if (msg.fromMe) {
        if (!texto.toLowerCase().startsWith('!iot ')) return;
        texto = texto.slice(5).trim();
        if (!texto) return;
        remetenteFinal = ADMIN_WHATSAPP || msg.to || msg.from;
    } else {
        let senderId = msg.from;
        try {
            const contact = await msg.getContact();
            if (contact && contact.number) {
                senderId = `${contact.number}@c.us`;
            }
        } catch (e) {}

        if (!isAuthorized(senderId, msg.from)) {
            console.warn(`[H3-Bridge] [SEGURANÇA] Mensagem ignorada de não autorizado: ${senderId} (raw: ${msg.from})`);
            return;
        }
        if (texto.toLowerCase().startsWith('!iot ')) {
            texto = texto.slice(5).trim();
            if (!texto) return;
        } else if (!texto.startsWith('/')) {
            // Conversa normal sem prefixo !iot ou comando / — bot ignora
            return;
        }
        remetenteFinal = msg.from;
    }

    const payload = {
        msg_id: msg.id._serialized,
        remetente: remetenteFinal,
        texto: texto,
        timestamp: Date.now()
    };

    console.log(`[H3-Bridge] WhatsApp -> MQTT (bot/entrada) de ${remetenteFinal}: "${texto}"`);
    mqttClient.publish('bot/entrada', JSON.stringify(payload));
});

mqttClient.on('connect', () => {
    console.log(`[H3-Bridge] Conectado ao MQTT em ${MQTT_HOST}:${MQTT_PORT}`);
    mqttClient.subscribe('bot/saida');
});

mqttClient.on('error', (err) => {
    console.error(`[H3-Bridge] Erro MQTT: ${err.message}`);
});

mqttClient.on('message', async (topic, message) => {
    if (topic !== 'bot/saida') return;

    try {
        const data = JSON.parse(message.toString());
        let destino = (data.destinatario === 'ADMIN' || !data.destinatario)
            ? ADMIN_WHATSAPP
            : data.destinatario;

        if (!destino) return;
        if (!destino.includes('@')) {
            destino = `${destino.replace(/\D/g, '')}@c.us`;
        }

        if (!waReady) {
            console.log(`[H3-Bridge] [AGUARDANDO QR] Mensagem para ${destino}:\n${data.texto}`);
            return;
        }

        if (data.imagem_path) {
            if (!fs.existsSync(data.imagem_path)) {
                await new Promise(r => setTimeout(r, 250));
            }
            if (fs.existsSync(data.imagem_path)) {
                const media = MessageMedia.fromFilePath(data.imagem_path);
                const sent = await waClient.sendMessage(destino, media, { caption: data.texto || '' });
                trackSentMessage(sent);
                console.log(`[H3-Bridge] Gráfico enviado via WhatsApp para ${destino}`);
                return;
            }
        }

        if (data.texto) {
            const sent = await waClient.sendMessage(destino, data.texto);
            trackSentMessage(sent);
            console.log(`[H3-Bridge] Texto enviado via WhatsApp para ${destino}`);
        }
    } catch (err) {
        console.error('[H3-Bridge] Erro ao processar bot/saida:', err.message);
    }
});

waClient.initialize();
