#!/usr/bin/env python3
"""Native Messaging host для Firefox → D-Bus org.screenhelper.Daemon.PushBrowserEvent.

Процесс живёт только пока открыто соединение Firefox, ничего не пишет в stdout
(это канал протокола), не обращается к сети. Если демон не запущен — тихо ждёт
следующего события и не запускает лишнюю активацию через D-Bus.
"""

from __future__ import annotations

import json
import os
import struct
import sys
import time

DBUS_NAME = os.environ.get("SCREENHELPER_DBUS_NAME", "org.screenhelper.Daemon")
DBUS_PATH = "/org/screenhelper/Daemon"


def read_message(stdin):
    header = stdin.buffer.read(4)
    if len(header) < 4:
        return None
    (length,) = struct.unpack("<I", header)
    if length == 0 or length > 1024 * 1024:
        raise ValueError("некорректная длина сообщения")
    data = bytearray()
    while len(data) < length:
        chunk = stdin.buffer.read(length - len(data))
        if not chunk:
            return None
        data.extend(chunk)
    return bytes(data).decode("utf-8")


def main() -> int:
    import dbus
    from dbus.mainloop.glib import DBusGMainLoop

    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    iface = None
    last_key: tuple[str, bool] | None = None
    last_sent = 0.0

    while True:
        try:
            raw = read_message(sys.stdin)
        except Exception:
            return 1
        if raw is None:
            return 0

        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                continue
            domain = str(data.get("domain") or "").strip().lower()[:255]
            focused = bool(data.get("focused"))
            key = (domain, focused)
            now = time.monotonic()
            # Идентичные события (без учёта ts) не чаще раза в 10 с — heartbeat демона живёт 90 с.
            if key == last_key and now - last_sent < 10.0:
                continue

            if not bus.name_has_owner(DBUS_NAME):
                iface = None
                continue
            if iface is None:
                obj = bus.get_object(DBUS_NAME, DBUS_PATH, introspect=False)
                iface = dbus.Interface(obj, DBUS_NAME)

            payload = json.dumps(
                {"domain": domain, "focused": focused}, ensure_ascii=False, separators=(",", ":")
            )
            iface.PushBrowserEvent(payload)
            last_key, last_sent = key, now
        except Exception as exc:
            iface = None
            print(f"screenhelper native_host: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    sys.exit(main())
