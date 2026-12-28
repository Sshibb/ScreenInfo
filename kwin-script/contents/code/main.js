// KWin-скрипт ScreenHelper: присылает событие только при смене активного окна
// (или его заголовка/рабочего стола/активности). Без опросов и без удержания
// ссылок на закрытые окна. Рабочий стол помечается как type="desktop",
// служебные окна (панели, всплывающие подсказки, уведомления) игнорируются.
const SH_SERVICE = "org.screenhelper.Daemon";
const SH_PATH = "/org/screenhelper/Daemon";
const SH_INTERFACE = "org.screenhelper.Daemon";

let lastPayload = "";
let watchedWindow = null;
let debounceTimer = null;

if (typeof QTimer !== "undefined") {
    debounceTimer = new QTimer();
    debounceTimer.interval = 80;
    debounceTimer.singleShot = true;
    debounceTimer.timeout.connect(function () { sendNow(); });
}

let lastDesktopName = "";

function currentDesktopName() {
    try {
        const d = workspace.currentDesktop;
        if (d && d.name) {
            lastDesktopName = d.name;
            return d.name;
        }
    } catch (e) {}
    return lastDesktopName;
}

function isServiceWindow(win) {
    try {
        return Boolean(
            win.popupWindow || win.tipWindow || win.dock ||
            win.specialWindow || win.notification
        );
    } catch (e) {
        return false;
    }
}

function isDesktopWindow(win) {
    try {
        return Boolean(win && win.desktopWindow);
    } catch (e) {
        return false;
    }
}

function buildPayload() {
    let win = null;
    try {
        win = workspace.activeWindow;
    } catch (e) {
        win = null;
    }

    // activeWindow === null — переходный момент между окнами, а не рабочий стол.
    // Игнорируем, чтобы не создавать микро-интервалы «Рабочий стол» на миллисекунды.
    if (!win) {
        return null;
    }

    // Окно рабочего стола plasmashell имеет desktopWindow=true и не является приложением.
    if (isDesktopWindow(win)) {
        return JSON.stringify({
            type: "desktop",
            activity: workspace.currentActivity || "",
            desktop: currentDesktopName()
        });
    }

    if (isServiceWindow(win)) {
        return null;
    }

    return JSON.stringify({
        type: "window",
        caption: win.caption || "",
        desktopFileName: win.desktopFileName || "",
        resourceClass: win.resourceClass || "",
        resourceName: win.resourceName || "",
        pid: win.pid || 0,
        activity: workspace.currentActivity || "",
        desktop: currentDesktopName()
    });
}

function sendNow() {
    let payload = null;
    try {
        payload = buildPayload();
    } catch (e) {
        return;
    }
    if (payload === null || payload === lastPayload) {
        return;
    }
    lastPayload = payload;
    callDBus(SH_SERVICE, SH_PATH, SH_INTERFACE, "PushEvent", payload);
}

function requestSend() {
    if (debounceTimer) {
        debounceTimer.start();
    } else {
        sendNow();
    }
}

function onCaptionChanged() {
    // Отправляем только если изменилось активное окно.
    try {
        if (workspace.activeWindow === watchedWindow) {
            requestSend();
        }
    } catch (e) {}
}

function attachToActiveWindow() {
    if (watchedWindow !== null) {
        try {
            watchedWindow.captionChanged.disconnect(onCaptionChanged);
        } catch (e) {}
        watchedWindow = null;
    }
    try {
        const win = workspace.activeWindow;
        if (win && !isDesktopWindow(win) && !isServiceWindow(win)) {
            watchedWindow = win;
            win.captionChanged.connect(onCaptionChanged);
        }
    } catch (e) {
        watchedWindow = null;
    }
    requestSend();
}

workspace.windowActivated.connect(attachToActiveWindow);
workspace.windowRemoved.connect(function (win) {
    if (win === watchedWindow) {
        attachToActiveWindow();
    }
});
workspace.currentActivityChanged.connect(requestSend);
workspace.currentDesktopChanged.connect(requestSend);

attachToActiveWindow();
