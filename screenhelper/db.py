"""Хранилище интервалов в SQLite (WAL, минимальные записи на диск)."""

from __future__ import annotations

import os
import sqlite3
import stat
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from .config import DB_FILE, CATEGORIES, canonical_app_id, display_app_name, load_config

DIR_MODE = 0o700
FILE_MODE = 0o600

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at   REAL    NOT NULL,
    ended_at     REAL    NOT NULL,
    duration     REAL    NOT NULL,
    app_id       TEXT    NOT NULL,
    app_name     TEXT    NOT NULL,
    window_title TEXT    NOT NULL DEFAULT '',
    category     TEXT    NOT NULL DEFAULT 'Прочее',
    state        TEXT    NOT NULL DEFAULT 'active',
    activity     TEXT    NOT NULL DEFAULT '',
    desktop      TEXT    NOT NULL DEFAULT '',
    domain       TEXT    NOT NULL DEFAULT '',
    open         INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at);
CREATE INDEX IF NOT EXISTS idx_sessions_app     ON sessions(app_id, started_at);

CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Interval:
    app_id: str
    app_name: str
    window_title: str = ""
    category: str = "Прочее"
    state: str = "active"       # active | idle | locked
    activity: str = ""
    desktop: str = ""
    pid: int | None = None
    domain: str = ""


@dataclass
class Summary:
    screen: float = 0.0         # экран включён и не заблокирован (active + idle)
    active: float = 0.0         # пользователь активен
    idle: float = 0.0
    locked: float = 0.0
    by_app: list[tuple[str, str, str, float]] = field(default_factory=list)
    by_category: dict[str, float] = field(default_factory=dict)
    by_domain: dict[str, float] = field(default_factory=dict)
    by_hour: list[float] = field(default_factory=lambda: [0.0] * 24)
    by_day: dict[str, float] = field(default_factory=dict)
    switches: int = 0
    sessions: int = 0


def split_by_local_midnight(start: float, end: float) -> list[tuple[float, float]]:
    """Режет интервал по локальной полуночи, чтобы дневная статистика была точной."""
    if end <= start:
        return []
    pieces: list[tuple[float, float]] = []
    cur = start
    while cur < end:
        dt = datetime.fromtimestamp(cur)
        next_midnight = (datetime(dt.year, dt.month, dt.day) + timedelta(days=1)).timestamp()
        stop = min(end, next_midnight)
        if stop > cur:
            pieces.append((cur, stop))
        cur = stop
    return pieces


def _secure_dir(path: Path) -> None:
    """Создаёт каталог данных или исправляет права уже существующего."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        path.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
    else:
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise OSError(f"каталог данных должен быть обычным каталогом: {path}")
    os.chmod(path, DIR_MODE)


def _secure_file(path: Path) -> None:
    """Создаёт файл с правами 0600 или исправляет права существующего."""
    flags = os.O_CREAT | os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, FILE_MODE)
    except PermissionError:
        # Владелец может исправить права даже у файла без бита чтения.
        st = os.lstat(path)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            raise OSError(f"ожидался обычный файл: {path}") from None
        os.chmod(path, FILE_MODE)
        fd = os.open(path, flags, FILE_MODE)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(f"ожидался обычный файл: {path}")
        os.fchmod(fd, FILE_MODE)
    finally:
        os.close(fd)


class Store:
    """Одно постоянное соединение; commit только при закрытии интервала."""

    def __init__(self, path: str | Path = DB_FILE):
        self.path = Path(path)
        self._conn: sqlite3.Connection | None = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            if self.path.parent != Path("."):
                _secure_dir(self.path.parent)
            sidecars = [Path(str(self.path) + suffix) for suffix in ("-wal", "-shm")]
            _secure_file(self.path)
            for sidecar in sidecars:
                _secure_file(sidecar)
            conn = sqlite3.connect(str(self.path), timeout=5.0, isolation_level=None)
            try:
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA journal_mode=WAL")
                # SQLite мог пересоздать sidecar-файлы при включении WAL.
                _secure_file(self.path)
                for sidecar in sidecars:
                    _secure_file(sidecar)
                conn.execute("PRAGMA synchronous=NORMAL")
                conn.execute("PRAGMA temp_store=MEMORY")
                conn.execute("PRAGMA cache_size=-4000")       # 4 МиБ
                conn.execute("PRAGMA wal_autocheckpoint=1000")
                conn.executescript(SCHEMA)
                cols = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
                if "domain" not in cols:
                    conn.execute("ALTER TABLE sessions ADD COLUMN domain TEXT NOT NULL DEFAULT ''")
                if "open" not in cols:
                    conn.execute("ALTER TABLE sessions ADD COLUMN open INTEGER NOT NULL DEFAULT 0")
                self._conn = conn
            except Exception:
                conn.close()
                raise
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    @contextmanager
    def _transaction(self):
        conn = self.conn
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

    def insert_interval(self, start: float, end: float, item: Interval) -> int:
        """Записывает интервал, разбивая его по полуночи. Возвращает число строк."""
        pieces = split_by_local_midnight(start, end)
        if not pieces:
            return 0
        sql = """
            INSERT INTO sessions
                (started_at, ended_at, duration, app_id, app_name,
                 window_title, category, state, activity, desktop, domain)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        rows = [
            (a, b, b - a, item.app_id, item.app_name, item.window_title,
             item.category, item.state, item.activity, item.desktop, item.domain)
            for a, b in pieces
        ]
        with self._transaction() as conn:
            conn.executemany(sql, rows)
        return len(rows)

    def insert_row(self, start: float, end: float, item: Interval, is_open: bool = True) -> int:
        """Вставляет одну строку и возвращает её id (для живого интервала)."""
        with self._transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO sessions
                    (started_at, ended_at, duration, app_id, app_name,
                     window_title, category, state, activity, desktop, domain, open)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (start, end, max(0.0, end - start), item.app_id, item.app_name,
                 item.window_title, item.category, item.state, item.activity,
                 item.desktop, item.domain, 1 if is_open else 0),
            )
            return int(cur.lastrowid)

    def update_row(self, row_id: int, start: float, end: float, item: Interval, is_open: bool = True) -> None:
        """Обновляет открытый интервал на месте — без новых INSERT-ов."""
        with self._transaction() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET started_at=?, ended_at=?, duration=?, app_name=?, window_title=?,
                    category=?, state=?, activity=?, desktop=?, domain=?, open=?
                WHERE id=?
                """,
                (start, end, max(0.0, end - start), item.app_name, item.window_title,
                 item.category, item.state, item.activity, item.desktop, item.domain,
                 1 if is_open else 0, row_id),
            )

    def delete_row(self, row_id: int) -> None:
        with self._transaction() as conn:
            conn.execute("DELETE FROM sessions WHERE id = ?", (row_id,))

    def close_stale_open(self) -> None:
        """Вызывается демоном на старте: закрывает строки, оставшиеся после сбоя."""
        with self._transaction() as conn:
            conn.execute("UPDATE sessions SET open = 0, duration = MAX(0, ended_at - started_at) WHERE open = 1")

    def get_kv(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_kv(self, key: str, value: str) -> None:
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO kv (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def paused(self) -> bool:
        return self.get_kv("paused", "0") == "1"

    def set_paused(self, value: bool) -> None:
        self.set_kv("paused", "1" if value else "0")

    def fetch_rows(self, start: float, end: float, limit: int | None = None, desc: bool = False):
        direction = "DESC" if desc else "ASC"
        sql = f"SELECT * FROM sessions WHERE started_at >= ? AND started_at < ? ORDER BY started_at {direction}"
        params: list = [start, end]
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        rows = self.conn.execute(sql, params).fetchall()
        ignored = [str(x).lower() for x in (load_config().get("ignored_apps") or []) if x]
        if not ignored:
            return list(rows)
        result = []
        for r in rows:
            haystack = (r["app_id"] + " " + r["app_name"]).lower()
            if not any(token in haystack for token in ignored):
                result.append(r)
        return result

    def last_rows(self, limit: int = 120):
        return self.conn.execute(
            "SELECT * FROM sessions ORDER BY started_at DESC LIMIT ?", (limit,)
        ).fetchall()

    def prune(self, keep_days: int = 180) -> int:
        cutoff = (datetime.now() - timedelta(days=keep_days)).timestamp()
        with self._transaction() as conn:
            cur = conn.execute("DELETE FROM sessions WHERE started_at < ?", (cutoff,))
            return cur.rowcount


def iter_hour_slices(start: float, end: float):
    """Разбивает [start, end] по границам локального часа: (dt_начала_часа, секунды)."""
    cur = start
    while cur < end - 1e-6:
        dt = datetime.fromtimestamp(cur)
        next_hour = (
            datetime(dt.year, dt.month, dt.day, dt.hour) + timedelta(hours=1)
        ).timestamp()
        stop = min(end, next_hour)
        yield dt, stop - cur
        cur = stop


def summarize(rows) -> Summary:
    """Один проход по интервалам диапазона; живые строки считаются до текущей секунды.

    Длинные интервалы (в т.ч. живой UPDATE) корректно раскладываются по часам и дням,
    а не относятся целиком к часу начала.
    """
    s = Summary()
    apps: dict[str, list] = {}
    prev_app: str | None = None
    now = time.time()
    for r in rows:
        is_open = bool(r["open"]) if "open" in r.keys() else False
        start_ts = float(r["started_at"])
        end_ts = now if is_open else min(float(r["ended_at"]), now)
        dur = max(0.0, end_ts - start_ts)
        if dur <= 0:
            continue
        state = r["state"]
        if state == "locked":
            s.locked += dur
            s.sessions += 1
            prev_app = None
            continue
        s.screen += dur
        s.sessions += 1
        if state == "idle":
            # Простой входит во время разблокированного экрана, но не приписывается
            # приложениям, категориям и сайтам — иначе ушедший от ПК пользователь
            # «накручивал» бы час на YouTube или в IDE.
            s.idle += dur
        else:
            s.active += dur
            app_id = canonical_app_id(r["app_id"])
            if prev_app is not None and app_id != prev_app and app_id != "__desktop__":
                s.switches += 1
            prev_app = app_id

            name = display_app_name(r["app_id"], r["app_name"])
            entry = apps.get(app_id)
            if entry is None:
                apps[app_id] = [name, r["category"], dur]
            else:
                entry[2] += dur
                # Предпочитаем красивое имя из .desktop низкорегистровому идентификатору.
                if entry[0].islower() and not name.islower():
                    entry[0] = name

            cat = r["category"] if r["category"] in CATEGORIES else "Прочее"
            s.by_category[cat] = s.by_category.get(cat, 0.0) + dur

            domain = r["domain"] if "domain" in r.keys() else ""
            if domain:
                s.by_domain[domain] = s.by_domain.get(domain, 0.0) + dur

        for slice_dt, slice_dur in iter_hour_slices(start_ts, end_ts):
            s.by_hour[slice_dt.hour] += slice_dur
            day = slice_dt.date().isoformat()
            s.by_day[day] = s.by_day.get(day, 0.0) + slice_dur

    s.by_app = sorted(
        ((app_id, data[0], data[1], data[2]) for app_id, data in apps.items()),
        key=lambda item: item[3],
        reverse=True,
    )
    return s


def day_bounds(day: datetime | None = None) -> tuple[float, float]:
    d = day or datetime.now()
    start = datetime(d.year, d.month, d.day).timestamp()
    return (start, start + 86400)


def week_bounds(day: datetime | None = None) -> tuple[float, float]:
    d = day or datetime.now()
    monday = datetime(d.year, d.month, d.day) - timedelta(days=d.weekday())
    return (monday.timestamp(), (monday + timedelta(days=7)).timestamp())
