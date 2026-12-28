"""Метрики цифрового баланса, вычисляемые из уже собранных интервалов."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import time

from .config import canonical_app_id
from .db import iter_hour_slices
from .format import fmt_duration

BREAK_SECONDS = 300        # пауза от 5 минут считается перерывом
SHORT_GAP_SECONDS = 60     # пауза меньше минуты не разрывает фокус-блок
LATE_START_HOUR = 22
LATE_END_HOUR = 6


@dataclass
class Wellbeing:
    screen: float = 0.0
    active: float = 0.0
    late_night: float = 0.0
    longest_focus: float = 0.0
    focus_blocks: int = 0       # блоков ≥ 25 мин
    breaks: int = 0
    switches: int = 0
    switches_per_hour: float = 0.0
    active_ratio: float = 0.0
    score: int = 100
    notes: list[str] = field(default_factory=list)


def compute(rows) -> Wellbeing:
    w = Wellbeing()
    active_spans: list[tuple[float, float]] = []
    prev_app: str | None = None
    now = time.time()
    for r in rows:
        is_open = bool(r["open"]) if "open" in r.keys() else False
        start = float(r["started_at"])
        end = now if is_open else min(float(r["ended_at"]), now)
        dur = max(0.0, end - start)
        if dur <= 0:
            continue
        state = r["state"]
        if state == "locked":
            prev_app = None
            continue
        w.screen += dur
        if state == "active":
            w.active += dur
            if active_spans and start - active_spans[-1][1] < SHORT_GAP_SECONDS:
                active_spans[-1] = (active_spans[-1][0], max(active_spans[-1][1], end))
            else:
                active_spans.append((start, end))
            app_id = canonical_app_id(r["app_id"])
            if prev_app is not None and app_id != prev_app and app_id != "__desktop__":
                w.switches += 1
            prev_app = app_id

            for slice_dt, slice_dur in iter_hour_slices(start, end):
                if slice_dt.hour >= LATE_START_HOUR or slice_dt.hour < LATE_END_HOUR:
                    w.late_night += slice_dur

    # Объединяем блоки, разделённые короткими паузами (<5 мин), и считаем настоящие перерывы.
    merged: list[tuple[float, float]] = []
    for start, end in active_spans:
        if merged and start - merged[-1][1] < BREAK_SECONDS:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    for i in range(1, len(merged)):
        if merged[i][0] - merged[i - 1][1] >= BREAK_SECONDS:
            w.breaks += 1

    lengths = [end - start for start, end in merged]
    w.longest_focus = max(lengths, default=0.0)
    w.focus_blocks = sum(1 for length in lengths if length >= 1500)
    w.active_ratio = w.active / w.screen if w.screen else 0.0
    w.switches_per_hour = w.switches / (w.active / 3600.0) if w.active >= 600 else 0.0

    score = 100
    if w.late_night >= 7200:
        score -= 25
        w.notes.append(f"Поздний экран: {fmt_duration(w.late_night)} после 22:00")
    elif w.late_night >= 1800:
        score -= 10
        w.notes.append(f"Небольшой поздний экран: {fmt_duration(w.late_night)}")
    if w.switches_per_hour >= 120:
        score -= 20
        w.notes.append(f"Высокая фрагментация: {w.switches_per_hour:.0f} переключений/ч")
    elif w.switches_per_hour >= 60:
        score -= 8
    if w.longest_focus >= 10800:
        score -= 15
        w.notes.append(f"Очень длинный блок без перерыва: {fmt_duration(w.longest_focus)}")
    if w.screen >= 10800 and w.breaks == 0:
        score -= 15
        w.notes.append("За весь период не было перерыва от 5 минут")
    if w.screen >= 3600 and w.active_ratio < 0.35:
        score -= 10
        w.notes.append("Большая часть времени — простой без ввода")
    if not w.notes:
        w.notes.append("Баланс в норме: перегрузок не видно")
    w.score = max(0, min(100, score))
    return w
