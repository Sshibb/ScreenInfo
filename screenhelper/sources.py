"""Источники данных об активном окне и состоянии сеанса.

Основной режим (KDE Plasma, Wayland/X11): KWin-скрипт сам присылает события
смены окна через D-Bus PushEvent. Демон подписан на сигналы блокировки экрана
и простоя, поэтому периодических опросов нет вообще — нагрузка ≈ 0.

Резервный режим: редкий опрос KWin.queryWindowInfo() (на Wayland он тяжёлый)
или X11 _NET_ACTIVE_WINDOW через xprop.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .config import load_config, resolve_app

log = logging.getLogger(__name__)

try:
    import dbus
    from dbus.mainloop.glib import DBusGMainLoop
    HAVE_DBUS = True
except ImportError:
    dbus = None
    HAVE_DBUS = False


@dataclass(frozen=True)
class WindowSample:
    app_id: str
    app_name: str
    window_title: str = ""
    icon_name: str = ""
    category: str = "Прочее"
    state: str = "active"       # active | idle | locked
    activity: str = ""
    desktop: str = ""
    pid: int | None = None
    showing_desktop: bool = False


def locked_sample(activity: str = "", desktop: str = "") -> WindowSample:
    return WindowSample(
        app_id="__locked__",
        app_name="Экран заблокирован",
        category="Система",
        state="locked",
        activity=activity,
        desktop=desktop,
    )


def desktop_sample(activity: str = "", desktop: str = "", state: str = "active") -> WindowSample:
    return WindowSample(
        app_id="__desktop__",
        app_name="Рабочий стол",
        category="Система",
        state=state,
        activity=activity,
        desktop=desktop,
        showing_desktop=True,
    )


class KdeSource:
    """Общая часть: кэш состояния по D-Bus-сигналам + сборка WindowSample."""

    REFRESH_CACHED_EVERY = 60.0   # только страховка на случай пропущенного сигнала

    def __init__(self, on_state_changed=None):
        if not HAVE_DBUS:
            raise RuntimeError("python3-dbus не установлен")
        DBusGMainLoop(set_as_default=True)
        self._on_state_changed = on_state_changed
        self._bus = dbus.SessionBus()
        self._kwin = dbus.Interface(self._bus.get_object("org.kde.KWin", "/KWin"), "org.kde.KWin")
        self._query = self._kwin.get_dbus_method("queryWindowInfo")
        self._ss = dbus.Interface(
            self._bus.get_object("org.freedesktop.ScreenSaver", "/ScreenSaver"),
            "org.freedesktop.ScreenSaver",
        )
        self._activities = dbus.Interface(
            self._bus.get_object("org.kde.ActivityManager", "/ActivityManager/Activities"),
            "org.kde.ActivityManager.Activities",
        )
        self._vdm = dbus.Interface(
            self._bus.get_object("org.kde.KWin", "/VirtualDesktopManager"),
            "org.kde.KWin.VirtualDesktopManager",
        )

        self._screensaver_active = False
        self._showing_desktop = False
        self._idle_monitor = None
        self._idle_timeout_ms = 0
        self._idle_failed_at = -1000.0
        self._activity_uid = ""
        self._activity_name = ""
        self._desktop_names: dict[str, str] = {}
        self._last_full = 0.0
        self._last_script_check = 0.0
        self._subscriptions: list = []

        self._subscribe()
        self._refresh_cached()
        self._ensure_idle_monitor()

    def _sig(self, handler, *, signal_name, dbus_interface, bus_name, path=None):
        kwargs = dict(signal_name=signal_name, dbus_interface=dbus_interface, bus_name=bus_name)
        if path is not None:
            kwargs["path"] = path
        try:
            self._bus.add_signal_receiver(handler, **kwargs)
            self._subscriptions.append((handler, kwargs))
        except Exception as exc:
            log.debug("подписка на %s недоступна: %s", signal_name, exc)

    def _state_changed(self):
        if self._on_state_changed is not None:
            self._on_state_changed()

    def _subscribe(self):
        self._sig(self._on_screensaver, signal_name="ActiveChanged",
                  dbus_interface="org.freedesktop.ScreenSaver",
                  bus_name="org.freedesktop.ScreenSaver")
        self._sig(self._on_kwin_props, signal_name="PropertiesChanged",
                  dbus_interface="org.freedesktop.DBus.Properties",
                  bus_name="org.kde.KWin", path="/KWin")
        self._sig(self._on_activity_changed, signal_name="CurrentActivityChanged",
                  dbus_interface="org.kde.ActivityManager.Activities",
                  bus_name="org.kde.ActivityManager")
        self._sig(lambda *_: (self._desktop_names.clear(), self._state_changed()),
                  signal_name="desktopDataChanged",
                  dbus_interface="org.kde.KWin.VirtualDesktopManager",
                  bus_name="org.kde.KWin")
        self._sig(self._on_showing_desktop, signal_name="showingDesktopChanged",
                  dbus_interface="org.kde.KWin",
                  bus_name="org.kde.KWin", path="/KWin")

    def _on_showing_desktop(self, showing):
        val = bool(showing)
        if val != self._showing_desktop:
            self._showing_desktop = val
            self._state_changed()

    # ---------- простой Wayland (push, ext_idle_notifier_v1) ----------

    def _ensure_idle_monitor(self) -> None:
        if os.environ.get("XDG_SESSION_TYPE") == "x11":
            return
        try:
            timeout_s = float(load_config().get("idle_timeout", 120))
        except (TypeError, ValueError):
            timeout_s = 120.0
        timeout_ms = int(max(5.0, min(3600.0, timeout_s)) * 1000)
        if self._idle_monitor is not None:
            if timeout_ms != self._idle_timeout_ms:
                try:
                    self._idle_monitor.set_timeout(timeout_ms)
                    self._idle_timeout_ms = timeout_ms
                    log.info("порог простоя обновлён: %d с", timeout_ms // 1000)
                except Exception as exc:
                    log.debug("не удалось изменить порог простоя: %s", exc)
            return
        now = time.monotonic()
        if now - self._idle_failed_at < 60.0:
            return
        try:
            from .idle import WaylandIdleMonitor
            self._idle_monitor = WaylandIdleMonitor(timeout_ms, self._on_idle_changed)
            self._idle_timeout_ms = timeout_ms
            log.info("простой отслеживается push-событиями Wayland (порог %d с)", timeout_ms // 1000)
        except Exception as exc:
            self._idle_monitor = None
            self._idle_failed_at = now
            log.warning("монитор простоя Wayland недоступен (%s); повтор через 60 с", exc)

    def _on_idle_changed(self, idle: bool) -> None:
        self._state_changed()

    def _idle_active(self) -> bool:
        return bool(self._idle_monitor is not None and self._idle_monitor.is_idle)

    def close(self) -> None:
        if self._idle_monitor is not None:
            self._idle_monitor.close()
            self._idle_monitor = None

    def _on_screensaver(self, active):
        if bool(active) != self._screensaver_active:
            self._screensaver_active = bool(active)
            self._state_changed()

    def _on_kwin_props(self, iface, changed, invalidated):
        if "showingDesktop" in changed:
            val = bool(changed["showingDesktop"])
            if val != self._showing_desktop:
                self._showing_desktop = val
                self._state_changed()

    def _on_activity_changed(self, uid):
        self._activity_uid = str(uid)
        try:
            self._activity_name = str(self._activities.ActivityName(uid))
        except Exception:
            self._activity_name = ""
        self._state_changed()

    def _get_prop(self, path: str, iface: str, prop: str):
        obj = dbus.Interface(self._bus.get_object("org.kde.KWin", path),
                             "org.freedesktop.DBus.Properties")
        return obj.Get(iface, prop)

    def _refresh_cached(self) -> None:
        now = time.monotonic()
        if now - self._last_full < self.REFRESH_CACHED_EVERY:
            return
        self._last_full = now
        try:
            self._screensaver_active = bool(self._ss.GetActive())
        except Exception:
            pass
        try:
            self._showing_desktop = bool(
                self._get_prop("/KWin", "org.kde.KWin", "showingDesktop")
            )
        except Exception:
            pass
        try:
            uid = str(self._activities.CurrentActivity())
            if uid != self._activity_uid:
                self._activity_uid = uid
                try:
                    self._activity_name = str(self._activities.ActivityName(uid))
                except Exception:
                    self._activity_name = ""
        except Exception:
            pass
        try:
            self._desktop_names = {
                str(entry[0]): str(entry[2]) for entry in self._vdm.desktops
            }
        except Exception:
            pass

        # Раз в 5 минут проверяем, жив ли KWin-скрипт (если KWin перезапускался — поднимем).
        if isinstance(self, KWinPushSource) and now - self._last_script_check >= 300.0:
            self._last_script_check = now
            try:
                script_loaded = False
                if self._bus.name_has_owner("org.kde.KWin"):
                    scripting = dbus.Interface(
                        self._bus.get_object("org.kde.KWin", "/Scripting"),
                        "org.kde.kwin.Scripting",
                    )
                    script_loaded = bool(scripting.isScriptLoaded("screenhelper"))
                if not script_loaded:
                    kwin_reload_script()
            except Exception as exc:
                log.debug("проверка KWin-скрипта: %s", exc)

    def _desktop_name(self, uid: str) -> str:
        if not uid:
            return ""
        return self._desktop_names.get(uid, uid)

    def _build_sample(self, info: dict | None) -> WindowSample:
        activity = self._activity_name
        desktop = (info or {}).get("desktopName", "")
        if not desktop and info:
            desktops = info.get("desktops") or [""]
            desktop = self._desktop_name(str(desktops[0]))

        if self._screensaver_active:
            return locked_sample(activity, desktop)
        state = "idle" if self._idle_active() else "active"
        if self._showing_desktop or not info or info.get("__desktop__"):
            return desktop_sample(activity, desktop, state=state)

        desktop_file = str(info.get("desktopFile", "") or "")
        resource_class = str(info.get("resourceClass", "") or "")
        resource_name = str(info.get("resourceName", "") or "")
        caption = str(info.get("caption", "") or "")
        try:
            pid = int(info["pid"]) if info.get("pid") else None
        except (TypeError, ValueError):
            pid = None
        app = resolve_app(
            desktop_file=desktop_file,
            resource_class=resource_class,
            resource_name=resource_name,
            fallback_title=caption,
        )
        title = caption if load_config().get("capture_titles", True) else ""
        return WindowSample(
            app_id=app.app_id,
            app_name=app.name,
            window_title=title,
            icon_name=app.icon_name,
            category=app.category,
            state=state,
            activity=activity,
            desktop=desktop,
            pid=pid,
        )

    def poll(self) -> WindowSample | None:
        """Резервный опрос (медленный на Wayland)."""
        self._ensure_idle_monitor()
        try:
            self._refresh_cached()
            return self._build_sample(dict(self._query() or {}))
        except Exception as exc:
            log.debug("KWin queryWindowInfo недоступен: %s", exc)
            return None


def kwin_reload_script() -> bool:
    """Перезапускает KWin-скрипт, чтобы он сразу прислал текущее окно демону."""
    try:
        target = Path.home() / ".local/share/kwin/scripts/screenhelper/contents/code/main.js"
        if not target.is_file():
            return False
        scripting = dbus.Interface(
            dbus.SessionBus().get_object("org.kde.KWin", "/Scripting"),
            "org.kde.kwin.Scripting",
        )
        if scripting.isScriptLoaded("screenhelper"):
            scripting.unloadScript("screenhelper")
        script_id = int(scripting.loadScript(str(target)))
        if script_id >= 0:
            scripting.start()
        return script_id >= 0
    except Exception as exc:
        log.debug("перезапуск KWin-скрипта: %s", exc)
        return False


class KWinPushSource(KdeSource):
    """Основной режим: KWin-скрипт присылает JSON через org.screenhelper.Daemon.PushEvent."""

    def __init__(self, on_event):
        self._on_event = on_event
        self._last_info: dict | None = None
        # Не дёргаем тяжёлый queryWindowInfo: KWin-скрипт сам пришлёт
        # текущее окно сразу после перезапуска.
        super().__init__(on_state_changed=self._emit)
        kwin_reload_script()

    def handle_window_event(self, payload: str) -> None:
        try:
            data = json.loads(str(payload))
        except (ValueError, TypeError) as exc:
            log.debug("некорректный PushEvent: %s", exc)
            return
        self._refresh_cached()
        prev_desktop = (self._last_info or {}).get("desktopName", "")
        desk_name = data.get("desktop") or prev_desktop
        if data.get("type") == "desktop":
            self._last_info = {"__desktop__": True, "desktopName": desk_name}
        else:
            self._last_info = {
                "caption": data.get("caption", ""),
                "desktopFile": data.get("desktopFileName", ""),
                "resourceClass": data.get("resourceClass", ""),
                "resourceName": data.get("resourceName", ""),
                "pid": data.get("pid"),
                "desktopName": desk_name,
            }
        uid = str(data.get("activity", "") or "")
        if uid and uid != self._activity_uid:
            self._activity_uid = uid
            try:
                self._activity_name = str(self._activities.ActivityName(uid))
            except Exception:
                self._activity_name = ""
        self._emit()

    def _emit(self):
        try:
            self._on_event(self.poll())
        except Exception as exc:
            log.warning("ошибка обработки события: %s", exc)

    def poll(self) -> WindowSample | None:
        self._ensure_idle_monitor()  # внутри кэш конфига по mtime — без I/O на каждый тик
        self._refresh_cached()       # внутри троттлинг 60 с
        if self._last_info is None and not self._showing_desktop and not self._screensaver_active:
            # Окно ещё не пришло от KWin-скрипта — это не рабочий стол, просто ждём push.
            return None
        return self._build_sample(self._last_info)


class X11Source:
    """Fallback для X11: _NET_ACTIVE_WINDOW через xprop + ScreenSaver idle time."""

    def __init__(self):
        if not HAVE_DBUS:
            raise RuntimeError("python3-dbus не установлен")
        DBusGMainLoop(set_as_default=True)
        self._bus = dbus.SessionBus()
        self._ss = dbus.Interface(
            self._bus.get_object("org.freedesktop.ScreenSaver", "/ScreenSaver"),
            "org.freedesktop.ScreenSaver",
        )

    def _idle_seconds(self) -> int:
        try:
            return int(self._ss.GetSessionIdleTime())
        except Exception:
            return 0

    def poll(self) -> WindowSample | None:
        try:
            active = bool(self._ss.GetActive())
        except Exception:
            active = False
        if active:
            return locked_sample()
        try:
            wid = subprocess.check_output(
                ["xprop", "-root", "_NET_ACTIVE_WINDOW"], text=True, timeout=1.0
            ).strip().split()[-1]
            if wid == "0x0":
                return desktop_sample()
            props = subprocess.check_output(
                ["xprop", "-id", wid, "WM_CLASS", "_NET_WM_NAME", "_NET_WM_PID"],
                text=True, timeout=1.0,
            )
        except (OSError, subprocess.SubprocessError, IndexError):
            return None

        wm_class = ""
        title = ""
        pid = None
        for line in props.splitlines():
            if line.startswith("WM_CLASS("):
                parts = line.split("=", 1)[-1].strip().strip('"').split('", "')
                wm_class = parts[-1].strip('"') if parts else ""
            elif line.startswith("_NET_WM_NAME("):
                title = line.split("=", 1)[-1].strip().strip('"')
            elif line.startswith("_NET_WM_PID("):
                try:
                    pid = int(line.split("=", 1)[-1].strip())
                except ValueError:
                    pass
        app = resolve_app(resource_class=wm_class, fallback_title=title)
        idle_timeout = float(load_config().get("idle_timeout", 120))
        state = "idle" if self._idle_seconds() >= idle_timeout else "active"
        if not load_config().get("capture_titles", True):
            title = ""
        return WindowSample(
            app_id=app.app_id,
            app_name=app.name,
            window_title=title,
            icon_name=app.icon_name,
            category=app.category,
            state=state,
            pid=pid,
        )


class NullSource:
    def poll(self) -> WindowSample | None:
        return None


def auto_source(on_event=None):
    """Выбирает push-режим KWin, если установлен KWin-скрипт, иначе резерв."""
    if HAVE_DBUS:
        try:
            bus = dbus.SessionBus(private=True)
            has_kwin = bus.name_has_owner("org.kde.KWin")
            bus.close()
        except Exception as exc:
            log.debug("поиск KWin: %s", exc)
            has_kwin = False

        script_dir = Path.home() / ".local/share/kwin/scripts/screenhelper"
        if has_kwin and on_event is not None and script_dir.is_dir():
            # KWinPushSource сам перезагрузит скрипт через kwin_reload_script() —
            # это надёжно и если KWin недавно перезапускался и потерял скрипт.
            try:
                return KWinPushSource(on_event)
            except Exception as exc:
                log.debug("KWinPushSource: %s", exc)
        if has_kwin:
            try:
                return KdeSource()
            except Exception as exc:
                log.debug("KdeSource: %s", exc)
        if os.environ.get("XDG_SESSION_TYPE") == "x11":
            try:
                return X11Source()
            except Exception as exc:
                log.debug("X11Source: %s", exc)
    log.warning("Источник активного окна недоступен; сбор статистики отключён")
    return NullSource()
