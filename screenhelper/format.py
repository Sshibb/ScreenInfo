"""Форматирование длительностей."""

from __future__ import annotations


def csv_safe_text(value: str) -> str:
    """Экранирует текст для CSV, чтобы таблицы не приняли его за формулу."""
    text = "" if value is None else str(value)
    if not text:
        return text
    i = 0
    while i < len(text) and (text[i].isspace() or text[i] == "\ufeff"):
        i += 1
    if text[0] in "=+-@\t\r\n\ufeff" or (i < len(text) and text[i] in "=+-@"):
        return "'" + text
    return text


def fmt_duration(seconds: float, short: bool = False) -> str:
    sec = max(0, int(round(seconds)))
    hours, rem = divmod(sec, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours} ч {minutes:02d} мин" if not short else f"{hours}ч {minutes:02d}м"
    if minutes:
        return f"{minutes} мин" if not short else f"{minutes}м"
    return f"{secs} с" if not short else f"{secs}с"
