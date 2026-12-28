"""Автозапуск GUI в трее через запись XDG Autostart.

При включении записи `~/.config/autostart/screenhelper.desktop`
запускается `scripts/launch.sh --tray`, то есть GUI стартует без
показа окна: иконка появляется в системном трее, окно открывается
при клике. Порог простоя и сбор данных управляются отдельным
демоном (systemd user service), так что автозапуск только для GUI.
"""

from __future__ import annotations

import re
from pathlib import Path

AUTOSTART_DIR = Path.home() / ".config" / "autostart"
AUTOSTART_FILE = AUTOSTART_DIR / "screenhelper.desktop"


def launch_script() -> Path:
    """Путь к scripts/launch.sh: через симлинк или относительно репозитория."""
    link = Path.home() / ".local" / "share" / "screenhelper-app" / "scripts" / "launch.sh"
    if link.is_file():
        return link
    return Path(__file__).resolve().parents[1] / "scripts" / "launch.sh"


def _quote_arg(arg: str) -> str:
    """Форматирует один аргумент Exec по спецификации freedesktop Desktop Entry."""
    if re.search(r'[\s"\\]', arg):
        escaped = arg.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return arg


def is_enabled() -> bool:
    try:
        return AUTOSTART_FILE.is_file()
    except OSError:
        return False


def set_enabled(enabled: bool) -> None:
    AUTOSTART_DIR.mkdir(parents=True, exist_ok=True)
    if not enabled:
        try:
            AUTOSTART_FILE.unlink()
        except FileNotFoundError:
            pass
        return
    launch = launch_script()
    exec_line = " ".join([_quote_arg(str(launch)), "--tray"])
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=ScreenHelper\n"
        "GenericName=Экранное время\n"
        "Comment=Запускает ScreenHelper в трее при входе в систему\n"
        f"Exec={exec_line}\n"
        "Icon=screenhelper\n"
        "Terminal=false\n"
        "StartupNotify=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )
    tmp = AUTOSTART_FILE.with_name(AUTOSTART_FILE.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(AUTOSTART_FILE)
