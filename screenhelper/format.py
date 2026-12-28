"""Форматирование длительностей."""

from __future__ import annotations


def fmt_duration(seconds: float, short: bool = False) -> str:
    sec = max(0, int(round(seconds)))
    hours, rem = divmod(sec, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours} ч {minutes:02d} мин" if not short else f"{hours}ч {minutes:02d}м"
    if minutes:
        return f"{minutes} мин" if not short else f"{minutes}м"
    return f"{secs} с" if not short else f"{secs}с"
