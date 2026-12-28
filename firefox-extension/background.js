// Отправляет активный домен демону ScreenHelper через Native Messaging.
// Никаких сетевых запросов: только локальный stdin/stdout процесса native_host.py.
const HOST_NAME = "screenhelper";
const HEARTBEAT_MS = 15000;
const RESEND_MS = 20000;

let port = null;
let reconnectTimer = null;
let lastKey = "";
let lastSent = 0;

function scheduleReconnect() {
    if (reconnectTimer === null) {
        reconnectTimer = setTimeout(() => {
            reconnectTimer = null;
            connect();
            report(true);
        }, 2000);
    }
}

function connect() {
    if (port !== null) {
        return;
    }
    try {
        const p = browser.runtime.connectNative(HOST_NAME);
        p.onDisconnect.addListener(() => {
            if (port === p) {
                port = null;
            }
            scheduleReconnect();
        });
        port = p;
    } catch (e) {
        port = null;
        scheduleReconnect();
    }
}

function domainOf(url) {
    if (!url || !/^https?:\/\//i.test(url)) {
        return "";
    }
    try {
        return new URL(url).hostname.replace(/^www\./i, "").toLowerCase();
    } catch (e) {
        return "";
    }
}

async function report(force = false) {
    if (!port) {
        if (!reconnectTimer) {
            connect();
        }
        return;
    }
    let domain = "";
    let focused = false;
    try {
        const wins = await browser.windows.getAll({ populate: false });
        focused = wins.some(w => w.focused);
        const tabs = await browser.tabs.query({ active: true, currentWindow: true });
        const tab = tabs[0];
        if (tab && focused && !tab.incognito) {
            domain = domainOf(tab.url);
        }
    } catch (e) {
        return;
    }

    // Дедупликация по (domain, focused) — поле ts специально не сравниваем.
    const key = domain + "\n" + (focused ? "1" : "0");
    const now = Date.now();
    if (key === lastKey && now - lastSent < RESEND_MS) {
        return;
    }

    lastKey = key;
    lastSent = now;
    try {
        port.postMessage(JSON.stringify({ domain, focused, ts: now / 1000 }));
    } catch (e) {
        port = null;
        scheduleReconnect();
    }
}

browser.tabs.onActivated.addListener(() => report(true));
browser.tabs.onUpdated.addListener((tabId, changeInfo) => {
    if (changeInfo.url || changeInfo.status === "complete") {
        report(true);
    }
});
browser.windows.onFocusChanged.addListener(() => report(true));
setInterval(() => report(false), HEARTBEAT_MS);
browser.runtime.onStartup.addListener(() => { connect(); report(true); });
browser.runtime.onInstalled.addListener(() => { connect(); report(true); });

connect();
report(true);
