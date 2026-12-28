#!/usr/bin/env python3
"""Устанавливает или снимает XDG Autostart entry для ScreenHelper.

Запускает scripts/install_autostart.py: без аргументов включает
запись автозапуска (~/.config/autostart/screenhelper.desktop),
с --disable — снимает её.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from screenhelper.autostart import AUTOSTART_FILE, set_enabled


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Управление XDG Autostart для ScreenHelper")
    parser.add_argument("--disable", action="store_true", help="снять запись автозапуска")
    args = parser.parse_args()

    if args.disable:
        set_enabled(False)
        print("автозапуск отключён")
    else:
        set_enabled(True)
        print(f"автозапуск включён: {AUTOSTART_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
