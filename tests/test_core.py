import stat
from datetime import datetime

import pytest

from screenhelper import cli, config
from screenhelper.db import Interval, split_by_local_midnight, summarize


def test_midnight_split():
    start = datetime(2026, 3, 10, 23, 59).timestamp()
    assert [b - a for a, b in split_by_local_midnight(start, start + 120)] == [60, 60]


def test_idle_not_counted_for_apps(store):
    store.insert_interval(1000, 1060, Interval("kate", "Kate"))
    store.insert_interval(1060, 1120, Interval("kate", "Kate", state="idle"))
    s = summarize(store.fetch_rows(0, 2000))
    assert (s.screen, s.active, s.idle) == (120, 60, 60)


# Известные проблемы. strict=True: после исправления метку xfail нужно убрать.
@pytest.mark.xfail(strict=True, reason="задача 002: права на базу")
def test_db_is_private(store):
    store.insert_interval(1000, 1060, Interval("kate", "Kate"))
    assert stat.S_IMODE(store.path.stat().st_mode) & 0o077 == 0


@pytest.mark.xfail(strict=True, reason="задача 003: формулы в CSV")
def test_csv_has_no_formulas(store, tmp_path, monkeypatch):
    store.insert_interval(1000, 1060, Interval("a", "a", window_title="=1+1"))
    monkeypatch.setattr(cli, "Store", lambda: store)
    out = tmp_path / "o.csv"
    cli.main(["--csv", str(out)])
    assert ",=1+1," not in out.read_text(encoding="utf-8")


def test_ignore_list_hides_rows(store):
    config.save_config({"ignored_apps": ["secret"]})
    store.insert_interval(1000, 1060, Interval("secret", "Secret"))
    assert store.fetch_rows(0, 2000) == []
