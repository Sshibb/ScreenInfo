"""Сбор интервалов: события от KWin и минимальный I/O в SQLite.

Каждый непрерывный интервал — одна строка в БД: она открывается при смене
окна/состояния и периодически обновляется через UPDATE (каждые ~15 с),
а не плодит десятки строк на одно окно.

Защиты от мусора:
- смена заголовка окна обновляет заголовок текущей строки, а не создаёт новый интервал;
- короткие мерцания фокуса A→B→A (< 1 с, например Alt+Tab или всплывающее меню)
  склеиваются обратно в интервал A без записи лишней строки;
- интервалы разрезаются по локальной полуночи;
- после сна/зависания время простоя системы не приписывается последнему окну.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import replace

from . import config as config_module
from .config import is_ignored, load_config
from .db import Interval, Store, split_by_local_midnight
from .sources import WindowSample, auto_source

log = logging.getLogger(__name__)

BROWSER_KEYWORDS = ("firefox", "chrome", "chromium", "brave", "vivaldi", "edge")
BROWSER_TTL_SECONDS = 90.0       # с запасом на 3 пропущенных heartbeat расширения
FLICKER_MAX_SECONDS = 1.0
CHECKPOINT_SECONDS = 15.0
SLEEP_GAP_SECONDS = 60.0         # разрыв между heartbeat, означающий сон/зависание


class Collector:
    def __init__(self, store: Store | None = None, source=None, config: dict | None = None):
        self.store = store or Store()
        self._explicit_config = config is not None
        self.config = config or load_config()
        self.interval = float(self.config.get("interval", 2.0))
        self.source = source if source is not None else auto_source(self.on_sample)
        self.push_mode = hasattr(self.source, "handle_window_event")
        self._current_start: float | None = None
        self._current_key: tuple | None = None
        self._current_item: Interval | None = None
        self._open_id: int | None = None
        self._last_closed: tuple | None = None   # (key, row_id, start, end, item)
        self._last_touch: float = 0.0
        self._last_heartbeat: float | None = None
        self._paused_cached: bool = False
        self._paused_at: float = 0.0
        self._browser_domain: str = ""
        self._browser_focused: bool = False
        self._browser_ts: float = 0.0
        self.stop_flag = False
        self.loop = None

    def reload_config(self) -> None:
        # Не перетираем явно переданный конфиг, пока файла настроек ещё нет.
        if self._explicit_config and not config_module.CONFIG_FILE.exists():
            return
        self.config = load_config()
        self._explicit_config = False
        self.interval = float(self.config.get("interval", 2.0))
        if self._current_item is not None and self._is_ignored(self._current_item):
            # Приложение добавили в игнор-лист во время открытого интервала:
            # удаляем живую строку, чтобы не оставлять частично записанные данные.
            if self._open_id is not None:
                try:
                    self.store.delete_row(self._open_id)
                except Exception as exc:
                    log.warning("не удалось удалить игнорируемый интервал: %s", exc)
            self._reset_current()

    def _is_ignored(self, item: Interval) -> bool:
        return is_ignored(item.app_id, item.app_name, self.config.get("ignored_apps") or [])

    def _reset_current(self) -> None:
        self._current_start = None
        self._current_key = None
        self._current_item = None
        self._open_id = None
        self._last_closed = None

    def _paused(self, now: float) -> bool:
        if now - self._paused_at >= 2.0:
            try:
                self._paused_cached = self.store.paused()
            except Exception as exc:
                log.debug("paused(): %s", exc)
            self._paused_at = now
        return self._paused_cached

    @staticmethod
    def _to_interval(sample: WindowSample) -> Interval:
        return Interval(
            app_id=sample.app_id,
            app_name=sample.app_name,
            window_title=sample.window_title,
            category=sample.category,
            state=sample.state,
            activity=sample.activity,
            desktop=sample.desktop,
            pid=sample.pid,
            domain="",
        )

    @staticmethod
    def _key(item: Interval) -> tuple:
        # Заголовок окна не входит в ключ — иначе плеер/редактор дробил бы интервал на секунды.
        return (item.state, item.app_id, item.activity, item.desktop, item.domain)

    @staticmethod
    def _flicker_same(k1: tuple | None, k2: tuple | None) -> bool:
        """Совпадение для склейки мерцания: пустой desktop/domain считаем «неизвестным»."""
        if k1 is None or k2 is None:
            return False
        if k1[0] != k2[0] or k1[1] != k2[1] or k1[2] != k2[2]:
            return False
        if k1[3] and k2[3] and k1[3] != k2[3]:
            return False
        if k1[4] and k2[4] and k1[4] != k2[4]:
            return False
        return True

    # ---------- работа с открытой строкой в БД ----------

    def _write_segment(self, row_id: int | None, start: float, end: float,
                       item: Interval, is_open: bool) -> int | None:
        if end <= start:
            if row_id is not None and not is_open:
                try:
                    self.store.delete_row(row_id)
                except Exception:
                    pass
            return row_id
        if row_id is None:
            return self.store.insert_row(start, end, item, is_open=is_open)
        self.store.update_row(row_id, start, end, item, is_open=is_open)
        return row_id

    def _sync_open(self, end: float, keep_open: bool) -> int | None:
        """Записывает текущий интервал до `end` с разрезом по полуночи. Возвращает id живой строки."""
        if self._current_item is None or self._current_start is None:
            return None
        start = self._current_start
        item = self._current_item
        pieces = split_by_local_midnight(start, end)
        row_id = self._open_id
        try:
            if not pieces:
                if row_id is not None and not keep_open:
                    self.store.delete_row(row_id)
                return row_id if keep_open else None

            # Все куски, кроме последнего, закрываются точно в полуночь.
            closed_ids: list[int] = []
            for seg_start, seg_end in pieces[:-1]:
                rid = row_id if not closed_ids else None
                rid = self._write_segment(rid, seg_start, seg_end, item, is_open=False)
                if rid is not None:
                    closed_ids.append(rid)
                row_id = None

            last_start, last_end = pieces[-1]
            if closed_ids:
                # Переход через полночь: последний кусок — отдельная строка.
                row_id = None
            self._open_id = self._write_segment(row_id, last_start, last_end, item, is_open=keep_open)
            if closed_ids and keep_open:
                # Для живого хвоста начало сегодняшней полуночи.
                self._current_start = last_start
            self._last_touch = end
            return self._open_id
        except Exception as exc:
            log.warning("не удалось записать интервал: %s", exc)
            return self._open_id

    def _begin(self, now: float, item: Interval) -> None:
        self._current_start = now
        self._current_item = item
        self._current_key = self._key(item)
        self._open_id = None
        try:
            self._open_id = self.store.insert_row(now, now, item, is_open=True)
            self._last_touch = now
        except Exception as exc:
            log.warning("не удалось открыть интервал в БД: %s", exc)

    def _close_current(self, now: float, incoming_key: tuple | None = None,
                       clear_last: bool = False) -> bool:
        """Закрывает текущий интервал. Возвращает True, если он склеен с предыдущим
        (мерцание A→B→A) и остаётся открытым — тогда вызывающему НЕ нужен _begin."""
        if self._current_item is None or self._current_start is None:
            return False
        duration = now - self._current_start

        # Мерцание фокуса A→B→A: схлопываем короткий переход B обратно в A.
        prev = self._last_closed
        if (
            incoming_key is not None
            and prev is not None
            and not clear_last
            and self._flicker_same(incoming_key, prev[0])
            and 0 <= duration < FLICKER_MAX_SECONDS
            and prev[2] <= now
            and len(split_by_local_midnight(self._current_start, now)) == 1
        ):
            prev_key, prev_id, prev_start, prev_end, prev_item = prev
            # prev мог быть разрезан по полуночи — тогда не трогаем.
            if prev_id is not None and split_by_local_midnight(prev_start, now) and \
                    len(split_by_local_midnight(prev_start, prev_end)) == 1:
                try:
                    if self._open_id is not None:
                        self.store.delete_row(self._open_id)
                    self._open_id = prev_id
                    self._current_start = prev_start
                    self._current_key = prev_key
                    self._current_item = prev_item
                    self._last_closed = None
                    self._sync_open(now, keep_open=True)
                    return True
                except Exception as exc:
                    log.debug("склейка мерцания: %s", exc)

        last_start = self._current_start
        self._sync_open(now, keep_open=False)
        self._last_closed = (self._current_key, self._open_id, last_start, now, self._current_item)
        self._current_start = None
        self._current_key = None
        self._current_item = None
        self._open_id = None
        if clear_last:
            self._last_closed = None
        return False

    def flush(self, end: float | None = None) -> None:
        now = end if end is not None else time.time()
        self.reload_config()
        self._close_current(now, clear_last=True)

    # ---------- события ----------

    def on_sample(self, sample: WindowSample | None, now: float | None = None) -> None:
        """Обрабатывает одно событие (от KWin-скрипта, сигнала или опроса)."""
        if sample is None or self.stop_flag:
            return
        now = now if now is not None else time.time()
        # Настройки читаются из кэша по mtime: проверяем перед любым событием,
        # чтобы изменение игнор-листа применилось до следующей записи/закрытия.
        self.reload_config()

        if self._paused(now):
            self.flush(now)
            return

        item = self._to_interval(sample)
        if (
            any(word in item.app_id for word in BROWSER_KEYWORDS)
            and self._browser_focused
            and now - self._browser_ts < BROWSER_TTL_SECONDS
        ):
            item = replace(item, domain=self._browser_domain)

        if self._is_ignored(item):
            # Игнорируемые приложения не пишутся в БД и не склеиваются с соседними.
            if self._current_item is not None or self._current_start is not None:
                self._close_current(now, clear_last=True)
            else:
                self._last_closed = None
            return

        key = self._key(item)
        if key == self._current_key and self._current_item is not None:
            # Обновляем только заголовок/имя в памяти; в БД уйдёт при touch или закрытии.
            if item.window_title != self._current_item.window_title or item.app_name != self._current_item.app_name:
                self._current_item = replace(
                    self._current_item,
                    window_title=item.window_title,
                    app_name=item.app_name,
                    category=item.category,
                )
            return

        if not self._close_current(now, incoming_key=key):
            self._begin(now, item)

    def tick(self, now: float | None = None) -> None:
        """Только страховка/резервный режим; в push-режиме не опрашивает KWin."""
        self.on_sample(self.source.poll(), now)

    def on_browser_event(self, payload: str) -> None:
        """Событие от расширения Firefox: активный домен и фокус окна браузера."""
        try:
            data = json.loads(str(payload))
        except (ValueError, TypeError) as exc:
            log.debug("некорректный PushBrowserEvent: %s", exc)
            return
        domain = str(data.get("domain", "") or "").strip().lower()
        focused = bool(data.get("focused", False))
        changed = (domain != self._browser_domain or focused != self._browser_focused)
        self._browser_domain = domain
        self._browser_focused = focused
        self._browser_ts = time.time()
        # Мгновенно меняем строку БД только при смене вкладки внутри уже активного браузера;
        # при потере фокуса границу интервала ставит событие KWin (без лишних микро-строк).
        if (
            changed and focused and self.push_mode and not self.stop_flag
            and self._current_item is not None
            and any(word in self._current_item.app_id for word in BROWSER_KEYWORDS)
        ):
            self.on_sample(self.source.poll())

    def checkpoint(self, now: float | None = None) -> None:
        """Раз в ~15 с сохраняет открытый интервал в ту же строку (UPDATE)."""
        self.reload_config()
        if self._current_item is None or self._current_start is None:
            return
        now = now if now is not None else time.time()
        if now - self._last_touch < CHECKPOINT_SECONDS and self._open_id is not None:
            return
        self._sync_open(now, keep_open=True)

    def _on_tick(self, loop=None):
        if self.stop_flag:
            if loop is not None:
                loop.quit()
            return False
        try:
            now = time.time()
            self.reload_config()
            if self._last_heartbeat is not None and now - self._last_heartbeat > SLEEP_GAP_SECONDS:
                # Система спала или главный цикл блокировался: не приписываем сон окну.
                self._close_current(self._last_heartbeat + 10.0, clear_last=True)
            self._last_heartbeat = now
            self.tick(now)
            self.checkpoint(now)
        except Exception as exc:
            log.warning("ошибка сбора: %s", exc)
        return True

    def run(self, duration: float | None = None) -> None:
        import gi
        gi.require_version("GLib", "2.0")
        from gi.repository import GLib

        self.tick()
        loop = GLib.MainLoop()
        self.loop = loop
        # В push-режиме heartbeat раз в 5 с проверяет паузу, раз в 15 с пишет checkpoint.
        period_ms = 5_000 if self.push_mode else int(max(0.5, self.interval) * 1000)
        GLib.timeout_add(period_ms, self._on_tick, loop)
        if duration is not None:
            def stop_after_duration():
                self.stop_flag = True
                loop.quit()
                return False
            GLib.timeout_add(int(duration * 1000), stop_after_duration)
        try:
            loop.run()
        finally:
            self.flush()
            self.store.close()
            close_source = getattr(self.source, "close", None)
            if callable(close_source):
                try:
                    close_source()
                except Exception:
                    pass
