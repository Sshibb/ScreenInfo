"""Push-монитор простоя Wayland через ext_idle_notifier_v1 (ctypes + libwayland).

Без потоков, таймеров опроса и сторонних зависимостей: сокет Wayland подключён
к главному циклу GLib через io_add_watch, а KWin сам присылает события idled/resumed.
Используется get_idle_notification (а не get_input_idle_notification), поэтому
системные ингибиторы простоя (просмотр видео, презентации) учитываются корректно.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import select
import time

log = logging.getLogger(__name__)

_WL_DISPLAY_SYNC = 0
_WL_DISPLAY_GET_REGISTRY = 1
_WL_REGISTRY_BIND = 0
_WL_MARSHAL_FLAG_DESTROY = 1
_EXT_NOTIFIER_GET_IDLE = 1
_EXT_NOTIF_DESTROY = 0


class _WlMessage(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p),
        ("signature", ctypes.c_char_p),
        ("types", ctypes.POINTER(ctypes.c_void_p)),
    ]


class _WlInterface(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p),
        ("version", ctypes.c_int),
        ("method_count", ctypes.c_int),
        ("methods", ctypes.POINTER(_WlMessage)),
        ("event_count", ctypes.c_int),
        ("events", ctypes.POINTER(_WlMessage)),
    ]


class _RegistryListener(ctypes.Structure):
    _fields_ = [("global_", ctypes.c_void_p), ("global_remove", ctypes.c_void_p)]


class _SeatListener(ctypes.Structure):
    _fields_ = [("capabilities", ctypes.c_void_p), ("name", ctypes.c_void_p)]


class _CallbackListener(ctypes.Structure):
    _fields_ = [("done", ctypes.c_void_p)]


class _NotifListener(ctypes.Structure):
    _fields_ = [("idled", ctypes.c_void_p), ("resumed", ctypes.c_void_p)]


_REG_GLOBAL_CB = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32
)
_REG_REMOVE_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
_SEAT_CAP_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
_SYNC_DONE_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
_NOTIF_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)


def _build_interfaces(seat_iface_addr: int) -> tuple:
    """Описание интерфейсов ext_idle_notify строго по XML протокола (версия 1).

    Массивы хранятся в модульных переменных и живут весь процесс — GC их не тронет.
    """
    notif_iface = _WlInterface()
    notifier_iface = _WlInterface()
    notif_addr = ctypes.addressof(notif_iface)
    notifier_addr = ctypes.addressof(notifier_iface)

    t_empty = (ctypes.c_void_p * 1)(notif_addr)
    t_get = (ctypes.c_void_p * 3)(notif_addr, None, seat_iface_addr)

    notif_reqs = (_WlMessage * 1)(_WlMessage(b"destroy", b"", t_empty))
    notif_evts = (
        _WlMessage * 2
    )(_WlMessage(b"idled", b"", t_empty), _WlMessage(b"resumed", b"", t_empty))
    notif_iface.name = b"ext_idle_notification_v1"
    notif_iface.version = 1
    notif_iface.method_count = 1
    notif_iface.methods = notif_reqs
    notif_iface.event_count = 2
    notif_iface.events = notif_evts

    notifier_reqs = (
        _WlMessage * 2
    )(
        _WlMessage(b"destroy", b"", t_empty),
        _WlMessage(b"get_idle_notification", b"nuo", t_get),
    )
    notifier_iface.name = b"ext_idle_notifier_v1"
    notifier_iface.version = 1
    notifier_iface.method_count = 2
    notifier_iface.methods = notifier_reqs
    notifier_iface.event_count = 0
    notifier_iface.events = None

    # Держим все промежуточные массивы живыми на уровне модуля.
    _IFACE_KEEPALIVE.extend(
        [notif_iface, notifier_iface, t_empty, t_get, notif_reqs, notif_evts, notifier_reqs]
    )
    return notif_addr, notifier_addr


_IFACE_KEEPALIVE: list = []


class WaylandIdleMonitor:
    """Push-уведомления о простое через ext_idle_notifier_v1."""

    def __init__(self, timeout_ms: int, on_change, display_name: bytes | None = None):
        import gi
        gi.require_version("GLib", "2.0")
        from gi.repository import GLib
        self._GLib = GLib

        self.on_change = on_change
        self.is_idle = False
        self._timeout_ms = max(1000, int(timeout_ms))
        self._closed = False
        self._source_id = 0
        self._sync_done = False
        self._disp = None
        self._reg = None
        self._seat = None
        self._notifier = None
        self._notif = None
        self._notifier_global: tuple[int, int] | None = None

        libname = ctypes.util.find_library("wayland-client") or "libwayland-client.so.0"
        lib = ctypes.CDLL(libname)
        self._lib = lib

        lib.wl_display_connect.argtypes = [ctypes.c_char_p]
        lib.wl_display_connect.restype = ctypes.c_void_p
        lib.wl_display_disconnect.argtypes = [ctypes.c_void_p]
        lib.wl_display_disconnect.restype = None
        lib.wl_display_get_fd.argtypes = [ctypes.c_void_p]
        lib.wl_display_get_fd.restype = ctypes.c_int
        lib.wl_display_flush.argtypes = [ctypes.c_void_p]
        lib.wl_display_flush.restype = ctypes.c_int
        lib.wl_display_dispatch.argtypes = [ctypes.c_void_p]
        lib.wl_display_dispatch.restype = ctypes.c_int
        lib.wl_display_prepare_read.argtypes = [ctypes.c_void_p]
        lib.wl_display_prepare_read.restype = ctypes.c_int
        lib.wl_display_read_events.argtypes = [ctypes.c_void_p]
        lib.wl_display_read_events.restype = ctypes.c_int
        lib.wl_display_dispatch_pending.argtypes = [ctypes.c_void_p]
        lib.wl_display_dispatch_pending.restype = ctypes.c_int
        lib.wl_display_get_error.argtypes = [ctypes.c_void_p]
        lib.wl_display_get_error.restype = ctypes.c_int
        lib.wl_proxy_get_version.argtypes = [ctypes.c_void_p]
        lib.wl_proxy_get_version.restype = ctypes.c_uint32
        lib.wl_proxy_add_listener.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        lib.wl_proxy_add_listener.restype = ctypes.c_int
        lib.wl_proxy_destroy.argtypes = [ctypes.c_void_p]
        lib.wl_proxy_destroy.restype = None
        # Фиксированные первые 5 аргументов; varargs передаём с явными ctypes-типами.
        lib.wl_proxy_marshal_flags.argtypes = [
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
        ]
        lib.wl_proxy_marshal_flags.restype = ctypes.c_void_p

        self._reg_iface = ctypes.addressof(ctypes.c_void_p.in_dll(lib, "wl_registry_interface"))
        self._cb_iface = ctypes.addressof(ctypes.c_void_p.in_dll(lib, "wl_callback_interface"))
        self._seat_iface = ctypes.addressof(ctypes.c_void_p.in_dll(lib, "wl_seat_interface"))
        self._notif_iface, self._notifier_iface = _build_interfaces(self._seat_iface)

        # Колбэки держим в атрибутах экземпляра — иначе GC освободит их во время работы C.
        self._reg_lis = _RegistryListener()
        self._seat_lis = _SeatListener()
        self._cb_lis = _CallbackListener()
        self._notif_lis = _NotifListener()

        self._cb_global = _REG_GLOBAL_CB(self._on_global)
        self._cb_global_remove = _REG_REMOVE_CB(lambda *args: None)
        self._reg_lis.global_ = ctypes.cast(self._cb_global, ctypes.c_void_p).value
        self._reg_lis.global_remove = ctypes.cast(self._cb_global_remove, ctypes.c_void_p).value

        self._cb_seat_cap = _SEAT_CAP_CB(lambda *args: None)
        self._seat_lis.capabilities = ctypes.cast(self._cb_seat_cap, ctypes.c_void_p).value
        self._seat_lis.name = None

        self._cb_sync_done = _SYNC_DONE_CB(self._on_sync_done)
        self._cb_lis.done = ctypes.cast(self._cb_sync_done, ctypes.c_void_p).value

        self._cb_idled = _NOTIF_CB(self._on_idled)
        self._cb_resumed = _NOTIF_CB(self._on_resumed)
        self._notif_lis.idled = ctypes.cast(self._cb_idled, ctypes.c_void_p).value
        self._notif_lis.resumed = ctypes.cast(self._cb_resumed, ctypes.c_void_p).value

        disp = lib.wl_display_connect(display_name)
        if not disp:
            raise RuntimeError("не удалось подключиться к Wayland display")
        self._disp = disp
        self._fd = lib.wl_display_get_fd(ctypes.c_void_p(disp))
        if self._fd < 0:
            self.close()
            raise RuntimeError("некорректный Wayland fd")

        reg = lib.wl_proxy_marshal_flags(
            ctypes.c_void_p(disp), _WL_DISPLAY_GET_REGISTRY,
            ctypes.c_void_p(self._reg_iface), lib.wl_proxy_get_version(ctypes.c_void_p(disp)),
            0, ctypes.c_void_p(None),
        )
        if not reg:
            self.close()
            raise RuntimeError("wl_display.get_registry не вернул прокси")
        self._reg = reg
        lib.wl_proxy_add_listener(
            ctypes.c_void_p(reg),
            ctypes.cast(ctypes.byref(self._reg_lis), ctypes.c_void_p),
            None,
        )
        self._sync()

        if self._notifier_global is None or self._seat is None:
            self.close()
            raise RuntimeError("в композиторе нет ext_idle_notifier_v1 или wl_seat")

        name, version = self._notifier_global
        notifier = lib.wl_proxy_marshal_flags(
            ctypes.c_void_p(self._reg), _WL_REGISTRY_BIND,
            ctypes.c_void_p(self._notifier_iface), ctypes.c_uint32(version),
            0, ctypes.c_uint32(name), ctypes.c_char_p(b"ext_idle_notifier_v1"),
            ctypes.c_uint32(version), ctypes.c_void_p(None),
        )
        if not notifier:
            self.close()
            raise RuntimeError("не удалось привязать ext_idle_notifier_v1")
        self._notifier = notifier
        self._create_notification(self._timeout_ms)
        self._flush()

        self._source_id = self._GLib.io_add_watch(
            self._fd,
            self._GLib.IO_IN | self._GLib.IO_ERR | self._GLib.IO_HUP,
            self._on_io,
        )

    # ---------- колбэки Wayland ----------

    def _on_global(self, data, reg, name, iface, version):
        nm = (iface or b"").decode("utf-8", "replace")
        if nm == "ext_idle_notifier_v1":
            self._notifier_global = (int(name), min(int(version), 1))
        elif nm == "wl_seat" and self._seat is None:
            seat = self._lib.wl_proxy_marshal_flags(
                ctypes.c_void_p(reg), _WL_REGISTRY_BIND,
                ctypes.c_void_p(self._seat_iface), ctypes.c_uint32(1), 0,
                ctypes.c_uint32(name), ctypes.c_char_p(b"wl_seat"),
                ctypes.c_uint32(1), ctypes.c_void_p(None),
            )
            if seat:
                self._seat = seat
                self._lib.wl_proxy_add_listener(
                    ctypes.c_void_p(seat),
                    ctypes.cast(ctypes.byref(self._seat_lis), ctypes.c_void_p),
                    None,
                )

    def _on_sync_done(self, data, cb, callback_data):
        self._sync_done = True

    def _on_idled(self, data, proxy):
        if not self.is_idle:
            self.is_idle = True
            self._notify()

    def _on_resumed(self, data, proxy):
        if self.is_idle:
            self.is_idle = False
            self._notify()

    def _notify(self):
        try:
            self.on_change(self.is_idle)
        except Exception as exc:
            log.debug("обработчик простоя: %s", exc)

    # ---------- служебные операции ----------

    def _flush(self):
        self._lib.wl_display_flush(ctypes.c_void_p(self._disp))

    def _sync(self, timeout_s: float = 1.5) -> None:
        """Короткий roundtrip при старте с жёстким таймаутом (не блокирует навсегда)."""
        lib = self._lib
        disp = ctypes.c_void_p(self._disp)
        self._sync_done = False
        cb = lib.wl_proxy_marshal_flags(
            disp, _WL_DISPLAY_SYNC, ctypes.c_void_p(self._cb_iface),
            lib.wl_proxy_get_version(disp), 0, ctypes.c_void_p(None),
        )
        if not cb:
            raise RuntimeError("wl_display.sync не вернул callback")
        lib.wl_proxy_add_listener(
            ctypes.c_void_p(cb), ctypes.cast(ctypes.byref(self._cb_lis), ctypes.c_void_p), None
        )
        lib.wl_display_flush(disp)
        deadline = time.monotonic() + timeout_s
        while not self._sync_done:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                lib.wl_proxy_destroy(ctypes.c_void_p(cb))
                raise RuntimeError("таймаут roundtrip при подключении к Wayland")
            ready, _, _ = select.select([self._fd], [], [], remaining)
            if not ready:
                continue
            if lib.wl_display_dispatch(disp) < 0 or lib.wl_display_get_error(disp) != 0:
                lib.wl_proxy_destroy(ctypes.c_void_p(cb))
                raise RuntimeError("ошибка чтения событий Wayland при старте")
        lib.wl_proxy_destroy(ctypes.c_void_p(cb))

    def _create_notification(self, timeout_ms: int) -> None:
        lib = self._lib
        if self._notif is not None:
            lib.wl_proxy_marshal_flags(
                ctypes.c_void_p(self._notif), _EXT_NOTIF_DESTROY, None,
                lib.wl_proxy_get_version(ctypes.c_void_p(self._notif)), _WL_MARSHAL_FLAG_DESTROY,
            )
            self._notif = None
        notif = lib.wl_proxy_marshal_flags(
            ctypes.c_void_p(self._notifier), _EXT_NOTIFIER_GET_IDLE,
            ctypes.c_void_p(self._notif_iface),
            lib.wl_proxy_get_version(ctypes.c_void_p(self._notifier)), 0,
            ctypes.c_void_p(None), ctypes.c_uint32(int(timeout_ms)), ctypes.c_void_p(self._seat),
        )
        if not notif:
            raise RuntimeError("не удалось создать ext_idle_notification_v1")
        self._notif = notif
        lib.wl_proxy_add_listener(
            ctypes.c_void_p(notif),
            ctypes.cast(ctypes.byref(self._notif_lis), ctypes.c_void_p),
            None,
        )

    def set_timeout(self, timeout_ms: int) -> None:
        """Меняет порог простоя на лету (после сохранения настроек)."""
        timeout_ms = max(1000, int(timeout_ms))
        if self._closed or self._disp is None or self._notifier is None:
            return
        if timeout_ms == self._timeout_ms:
            return
        self._timeout_ms = timeout_ms
        self._create_notification(timeout_ms)
        self._flush()
        # Текущее состояние is_idle не сбрасываем: смена порога в настройках —
        # это не ввод пользователя. Реальный ввод придёт событием resumed.

    def _on_io(self, fd, cond) -> bool:
        if self._closed or self._disp is None:
            return False
        lib = self._lib
        disp = ctypes.c_void_p(self._disp)
        try:
            if lib.wl_display_prepare_read(disp) != 0:
                lib.wl_display_dispatch_pending(disp)
            else:
                if lib.wl_display_read_events(disp) != 0:
                    self._fail("read_events")
                    return False
                lib.wl_display_dispatch_pending(disp)
            lib.wl_display_flush(disp)
            if lib.wl_display_get_error(disp) != 0:
                self._fail("display error")
                return False
            return True
        except Exception as exc:
            log.debug("ошибка обработки Wayland-события простоя: %s", exc)
            self._fail("exception")
            return False

    def _fail(self, reason: str) -> None:
        log.warning("монитор простоя Wayland отключён (%s); сбор окон продолжается", reason)
        self._disconnect_display()
        self.is_idle = False
        self._notify()

    def _disconnect_display(self) -> None:
        if self._source_id:
            self._GLib.source_remove(self._source_id)
            self._source_id = 0
        if self._disp is not None:
            self._lib.wl_display_disconnect(ctypes.c_void_p(self._disp))
            self._disp = None
        self._notif = self._notifier = self._seat = self._reg = None

    def close(self) -> None:
        self._closed = True
        self._disconnect_display()
