# Архитектура
- KWin-скрипт (kwin-script/) -> D-Bus PushEvent -> демон (daemon.py, collector.py) -> SQLite (db.py).
- Firefox (firefox-extension/) -> scripts/native_host.py -> D-Bus PushBrowserEvent.
- Простой: idle.py; источники окон: sources.py; интерфейс: ui/; консоль: cli.py.
- Стек: Python 3.10+, PySide6, KDE Plasma 6.
