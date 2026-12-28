"""Фоновый сборщик: python3 -m screenhelper.daemon.

Регистрирует D-Bus-имя org.screenhelper.Daemon и принимает PushEvent от
KWin-скрипта. Повторный запуск не создаёт второй экземпляр.
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys

from .collector import Collector
from .config import DB_FILE, load_config
from .db import Store

log = logging.getLogger("screenhelper.daemon")

DBUS_NAME = "org.screenhelper.Daemon"
DBUS_PATH = "/org/screenhelper/Daemon"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Фоновый сборщик ScreenHelper")
    parser.add_argument("--interval", type=float, default=None, help="интервал резервного опроса, сек")
    parser.add_argument("--duration", type=float, default=None, help="работать N сек и выйти (для тестов)")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg = load_config()
    if args.interval is not None:
        cfg["interval"] = max(0.5, float(args.interval))

    import dbus
    import dbus.service
    from dbus.mainloop.glib import DBusGMainLoop
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()

    holder: dict = {}

    class DaemonObject(dbus.service.Object):
        def __init__(self):
            super().__init__(bus, DBUS_PATH)
            self.bus_name = dbus.service.BusName(DBUS_NAME, bus, do_not_queue=True)

        @dbus.service.method(DBUS_NAME, in_signature="s", out_signature="")
        def PushEvent(self, payload):
            collector = holder.get("collector")
            if collector is not None and hasattr(collector.source, "handle_window_event"):
                collector.source.handle_window_event(payload)

        @dbus.service.method(DBUS_NAME, in_signature="s", out_signature="")
        def PushBrowserEvent(self, payload):
            collector = holder.get("collector")
            if collector is not None:
                collector.on_browser_event(payload)

    try:
        dbus_obj = DaemonObject()
    except dbus.NameExists:
        log.info("демон уже запущен (владелец %s)", DBUS_NAME)
        return 0

    log.info("запуск; БД=%s интервал=%.1fс", DB_FILE, cfg["interval"])
    store = Store()
    store.close_stale_open()  # на случай, если прошлый запуск завершился аварийно
    collector = Collector(store=store, config=cfg)
    holder["collector"] = collector
    log.info("источник: %s (%s)", type(collector.source).__name__,
             "push, без опросов" if collector.push_mode else "опрос")

    import gi
    gi.require_version("GLib", "2.0")
    from gi.repository import GLib
    try:
        gi.require_version("GLibUnix", "2.0")
        from gi.repository import GLibUnix
        add_signal = GLibUnix.signal_add
    except (ValueError, ImportError):
        add_signal = GLib.unix_signal_add

    def handle_signal(signum, _user_data=None):
        log.info("получен сигнал %s, сохраняем данные…", signum)
        collector.stop_flag = True
        if collector.loop is not None:
            collector.loop.quit()
        return GLib.SOURCE_REMOVE

    # Сигналы обрабатываются прямо в цикле GLib — демон не ждёт окончания Python-байткода.
    add_signal(GLib.PRIORITY_HIGH, signal.SIGTERM, handle_signal, signal.SIGTERM)
    add_signal(GLib.PRIORITY_HIGH, signal.SIGINT, handle_signal, signal.SIGINT)
    collector.run(duration=args.duration)
    log.info("остановлен")
    return 0


if __name__ == "__main__":
    sys.exit(main())
