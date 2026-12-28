"""Разовый снимок состояния устройства (вызывается только при открытой вкладке).

Не блокирует GUI-поток: CPU% считается по дельте времени процессора без sleep,
а D-Bus соединения и интерфейсы кэшируются между обновлениями.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import time

import psutil

BATTERY_STATES = {
    0: "неизвестно", 1: "заряжается", 2: "разряжается", 3: "разряжена",
    4: "полная", 5: "ожидает зарядку", 6: "ожидает разрядку",
}


@dataclass
class DeviceSnapshot:
    cpu_percent: float = 0.0
    ram_percent: float = 0.0
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    load_avg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    battery_percent: int | None = None
    battery_state: str = "нет батареи"
    battery_time: str = ""
    power_profile: str = ""
    on_battery: bool = False
    output_name: str = ""
    top_processes: list[tuple[str, int, float, float]] = field(default_factory=list)


_SYS_BUS = None
_SESS_BUS = None
_UPOWER_IFACE = None
_PM_IFACE = None
_FDO_PM_IFACE = None
_KWIN_IFACE = None
_PREV_PROC_CPU: dict[int, float] = {}
_PREV_CPU_TS: float = 0.0


def _system_bus():
    global _SYS_BUS
    if _SYS_BUS is None:
        import dbus
        _SYS_BUS = dbus.SystemBus()
    return _SYS_BUS


def _session_bus():
    global _SESS_BUS
    if _SESS_BUS is None:
        import dbus
        _SESS_BUS = dbus.SessionBus()
    return _SESS_BUS


def _reset_dbus_cache() -> None:
    global _SYS_BUS, _SESS_BUS, _UPOWER_IFACE, _PM_IFACE, _FDO_PM_IFACE, _KWIN_IFACE
    _SYS_BUS = _SESS_BUS = None
    _UPOWER_IFACE = _PM_IFACE = _FDO_PM_IFACE = _KWIN_IFACE = None


def _upower_device_props():
    global _UPOWER_IFACE
    import dbus
    bus = _system_bus()
    if _UPOWER_IFACE is None:
        _UPOWER_IFACE = dbus.Interface(
            bus.get_object("org.freedesktop.UPower", "/org/freedesktop/UPower", introspect=False),
            "org.freedesktop.UPower",
        )
    path = str(_UPOWER_IFACE.GetDisplayDevice())
    return dbus.Interface(
        bus.get_object("org.freedesktop.UPower", path, introspect=False),
        "org.freedesktop.DBus.Properties",
    )


def _battery() -> tuple[int | None, str, str]:
    global _UPOWER_IFACE
    try:
        props = _upower_device_props()
        if not bool(props.Get("org.freedesktop.UPower.Device", "IsPresent")):
            return (None, "нет батареи", "")
        pct = int(round(float(props.Get("org.freedesktop.UPower.Device", "Percentage"))))
        state = int(props.Get("org.freedesktop.UPower.Device", "State"))
        to_empty = float(props.Get("org.freedesktop.UPower.Device", "TimeToEmpty"))
        to_full = float(props.Get("org.freedesktop.UPower.Device", "TimeToFull"))
        secs = int(to_empty if state == 2 else to_full)
        label = BATTERY_STATES.get(state, "неизвестно")
        if secs > 0:
            h, m = divmod(secs // 60, 60)
            label += f" · ~{h} ч {m:02d} мин"
        return (pct, label, "")
    except Exception:
        _UPOWER_IFACE = None
        return (None, "нет данных UPower", "")


def _kde_power() -> tuple[str, bool]:
    global _PM_IFACE, _FDO_PM_IFACE
    try:
        import dbus
        bus = _session_bus()
        if _PM_IFACE is None:
            _PM_IFACE = dbus.Interface(
                bus.get_object("org.kde.Solid.PowerManagement", "/org/kde/Solid/PowerManagement",
                               introspect=False),
                "org.kde.Solid.PowerManagement",
            )
        if _FDO_PM_IFACE is None:
            _FDO_PM_IFACE = dbus.Interface(
                bus.get_object("org.freedesktop.PowerManagement", "/org/freedesktop/PowerManagement",
                               introspect=False),
                "org.freedesktop.PowerManagement",
            )
        profile = str(_PM_IFACE.currentProfile())
        on_battery = bool(_FDO_PM_IFACE.GetPowerSaveStatus())
        return (profile, on_battery)
    except Exception:
        _PM_IFACE = _FDO_PM_IFACE = None
        return ("", False)


def _output_name() -> str:
    global _KWIN_IFACE
    try:
        import dbus
        if _KWIN_IFACE is None:
            _KWIN_IFACE = dbus.Interface(
                _session_bus().get_object("org.kde.KWin", "/KWin", introspect=False),
                "org.kde.KWin",
            )
        return str(_KWIN_IFACE.activeOutputName())
    except Exception:
        _KWIN_IFACE = None
        return ""


def snapshot() -> DeviceSnapshot:
    global _PREV_CPU_TS, _PREV_PROC_CPU
    s = DeviceSnapshot()
    now = time.monotonic()
    dt = now - _PREV_CPU_TS if _PREV_CPU_TS else 0.0

    # Системный CPU% без блокировки: интервал None сравнивает с прошлым вызовом.
    s.cpu_percent = max(0.0, min(100.0, float(psutil.cpu_percent(interval=None))))

    procs = []
    next_times: dict[int, float] = {}
    ncpu = max(1, psutil.cpu_count(logical=True) or 1)
    for p in psutil.process_iter(["pid", "name", "cpu_times", "memory_info"]):
        try:
            info = p.info
            ct = info["cpu_times"]
            total_cpu = (ct.user + ct.system) if ct is not None else 0.0
            pid = int(info["pid"])
            next_times[pid] = total_cpu
            if dt > 0.05 and pid in _PREV_PROC_CPU:
                cpu_pct = max(0.0, (total_cpu - _PREV_PROC_CPU[pid]) / dt * 100.0 / ncpu)
                # Округляем доли <0.05% к нулю, чтобы фоновые спящие процессы не шумели.
                cpu_pct = 0.0 if cpu_pct < 0.05 else min(cpu_pct, 100.0)
            else:
                cpu_pct = 0.0
            rss = (info["memory_info"].rss if info["memory_info"] else 0) / (1024 ** 2)
            procs.append((info["name"] or "?", pid, cpu_pct, rss))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    _PREV_PROC_CPU = next_times
    _PREV_CPU_TS = now

    vm = psutil.virtual_memory()
    s.ram_percent = vm.percent
    s.ram_used_gb = vm.used / (1024 ** 3)
    s.ram_total_gb = vm.total / (1024 ** 3)
    try:
        s.load_avg = psutil.getloadavg()
    except Exception:
        pass
    s.battery_percent, s.battery_state, s.battery_time = _battery()
    s.power_profile, s.on_battery = _kde_power()
    s.output_name = _output_name()

    s.top_processes = sorted(procs, key=lambda x: x[3], reverse=True)[:10]
    return s
