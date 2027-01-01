import csv

import pytest

from screenhelper import cli
from screenhelper.db import Interval


def export_rows(store, tmp_path, monkeypatch, intervals):
    for interval in intervals:
        store.insert_interval(1000, 1060, interval)
    monkeypatch.setattr(cli, "Store", lambda: store)
    out = tmp_path / "out.csv"
    cli.main(["--csv", str(out)])
    with out.open(newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


@pytest.mark.parametrize(
    "payload",
    [
        "=1+1", "+SUM(A1)", "-1+1", "@SUM(A1)", "\t=1+1", "\r=1+1", "\n=1+1",
        "  =1+1", "\x0b=1+1", "\x0c=1+1", "\u00a0=1+1", "\ufeff=1+1",
        " \ufeff=1+1", " \ufeff =1+1", "\u00a0\ufeff\u00a0=1+1",
    ],
)
def test_csv_formula_prefixes_are_escaped(store, tmp_path, monkeypatch, payload):
    rows = export_rows(
        store, tmp_path, monkeypatch,
        [Interval("kate", "Kate", window_title=payload)],
    )
    assert rows[1][7] == "'" + payload


def test_all_text_columns_are_escaped(store, tmp_path, monkeypatch):
    interval = Interval(
        app_id="=app",
        app_name="+name",
        window_title="@title",
        category="-cat",
        state="=state",
        activity="\tact",
        desktop="\rdesk",
        domain="\ndomain",
    )
    rows = export_rows(store, tmp_path, monkeypatch, [interval])
    row = rows[1]
    assert row[3:] == [
        "'=app", "'+name", "'-cat", "'=state", "'@title",
        "'\tact", "'\rdesk", "'\ndomain",
    ]


def test_normal_csv_values_unchanged(store, tmp_path, monkeypatch):
    rows = export_rows(
        store, tmp_path, monkeypatch,
        [Interval("kate", "Kate", window_title="a=b", activity="  plain")],
    )
    row = rows[1]
    assert row[3:11] == ["kate", "Kate", "Прочее", "active", "a=b", "  plain", "", ""]
    assert float(row[2]) == 60.0
