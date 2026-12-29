#!/usr/bin/env python3
"""Регистрирует Native Messaging host для расширения Firefox."""

from __future__ import annotations

import json
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK = Path.home() / ".local/share/screenhelper-app"
MANIFEST_DIR = Path.home() / ".mozilla/native-messaging-hosts"
MANIFEST = MANIFEST_DIR / "screenhelper.json"


def main() -> int:
    # Путь через симлинк без пробелов и кириллицы — надёжнее для запуска из Firefox.
    LINK.parent.mkdir(parents=True, exist_ok=True)
    if LINK.is_symlink() and LINK.resolve() != ROOT.resolve():
        LINK.unlink()
    if not LINK.exists():
        LINK.symlink_to(ROOT)

    host = LINK / "scripts/native_host.py"
    real_host = ROOT / "scripts/native_host.py"
    real_host.chmod(real_host.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps({
        "name": "screenhelper",
        "description": "ScreenHelper — локальный учёт времени по сайтам",
        "path": str(host),
        "type": "stdio",
        "allowed_extensions": ["screenhelper@local"],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"host зарегистрирован: {MANIFEST}")
    print()
    print("Теперь в Firefox открой about:debugging#/runtime/this-firefox")
    print("→ «Загрузить временное расширение»")
    print(f"→ выбери {ROOT / 'firefox-extension/manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
