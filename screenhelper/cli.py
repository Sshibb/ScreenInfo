"""Консольный отчёт: python3 -m screenhelper.cli [--days 7] [--csv файл]."""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime, timedelta

from .db import Store, summarize
from .format import csv_safe_text, fmt_duration


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Отчёт ScreenHelper")
    parser.add_argument("--days", type=int, default=1, help="период в днях (по умолчанию 1)")
    parser.add_argument("--sites", action="store_true", help="показать время по доменам сайтов")
    parser.add_argument("--csv", type=str, default=None, help="выгрузить интервалы в CSV")
    parser.add_argument("--prune", action="store_true", help="удалить записи старше 180 дней")
    args = parser.parse_args(argv)

    store = Store()
    if args.prune:
        print(f"удалено старых записей: {store.prune()}")
    if args.csv:
        rows = store.fetch_rows(0, datetime.now().timestamp() + 86400)
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["начало", "конец", "секунд", "app_id", "приложение",
                             "категория", "состояние", "окно", "активность", "стол", "домен"])
            for r in rows:
                writer.writerow([
                    datetime.fromtimestamp(r["started_at"]).isoformat(timespec="seconds"),
                    datetime.fromtimestamp(r["ended_at"]).isoformat(timespec="seconds"),
                    round(r["duration"], 2), csv_safe_text(r["app_id"]),
                    csv_safe_text(r["app_name"]), csv_safe_text(r["category"]),
                    csv_safe_text(r["state"]), csv_safe_text(r["window_title"]),
                    csv_safe_text(r["activity"]), csv_safe_text(r["desktop"]),
                    csv_safe_text(r["domain"]),
                ])
        print(f"выгружено {len(rows)} интервалов в {args.csv}")
        return 0

    end = datetime.now().date() + timedelta(days=1)
    start = end - timedelta(days=max(1, args.days))
    to_ts = lambda d: datetime.combine(d, datetime.min.time()).timestamp()
    rows = store.fetch_rows(to_ts(start), to_ts(end))
    s = summarize(rows)
    print(f"Период: {start} — {end - timedelta(days=1)}")
    print(f"Экранное время: {fmt_duration(s.screen)} | активное: {fmt_duration(s.active)} "
          f"| простой: {fmt_duration(s.idle)} | переключений: {s.switches}")
    print()
    print(f"{'Приложение':<32} {'Категория':<14} {'Время':>14} {'Доля':>7}")
    print("-" * 70)
    for app_id, name, category, sec in s.by_app[:20]:
        pct = sec / s.screen * 100 if s.screen else 0
        print(f"{name[:31]:<32} {category[:13]:<14} {fmt_duration(sec):>14} {pct:>6.1f}%")
    if args.sites:
        domains = sorted(s.by_domain.items(), key=lambda kv: kv[1], reverse=True)
        print()
        print(f"{'Домен':<40} {'Время':>14} {'Доля':>7}")
        print("-" * 64)
        for domain, sec in domains[:30]:
            pct = sec / s.screen * 100 if s.screen else 0
            print(f"{domain[:39]:<40} {fmt_duration(sec):>14} {pct:>6.1f}%")
        if not domains:
            print("Нет данных: установи расширение Firefox (см. README)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
