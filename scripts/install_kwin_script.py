#!/usr/bin/env python3
"""Устанавливает и включает KWin-скрипт ScreenHelper (без перезапуска KWin)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "kwin-script"
TARGET = Path.home() / ".local/share/kwin/scripts/screenhelper"


def main() -> int:
    if not SOURCE.is_dir():
        print(f"не найден каталог скрипта: {SOURCE}", file=sys.stderr)
        return 1
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SOURCE, TARGET, dirs_exist_ok=True)
    print(f"скрипт установлен: {TARGET}")

    kwriteconfig = shutil.which("kwriteconfig6")
    if kwriteconfig:
        subprocess.run(
            [kwriteconfig, "--file", "kwinrc", "--group", "Plugins",
             "--key", "screenhelperEnabled", "true"],
            check=True,
        )
        print("включён в ~/.config/kwinrc (подхватится и после перезапуска KWin)")

    try:
        import dbus
        from dbus.mainloop.glib import DBusGMainLoop
        DBusGMainLoop(set_as_default=True)
        bus = dbus.SessionBus()
        if not bus.name_has_owner("org.kde.KWin"):
            print("KWin сейчас не запущен — скрипт подхватится при входе в KDE Plasma")
            print("(вне KDE будет использоваться резервный режим сбора)")
            return 0
        scripting = dbus.Interface(
            bus.get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting"
        )
        if scripting.isScriptLoaded("screenhelper"):
            scripting.unloadScript("screenhelper")
        main_js = str(TARGET / "contents/code/main.js")
        script_id = int(scripting.loadScript(main_js))
        print(f"loadScript -> id={script_id}")
        if script_id >= 0:
            scripting.start()
            print("скрипт запущен в текущем сеансе KWin")
            return 0
        print("KWin вернул ошибку при loadScript — скрипт активируется при следующем входе в сеанс", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"не удалось загрузить в запущенный KWin: {exc}", file=sys.stderr)
        print("скрипт активируется при следующем входе в сеанс KDE Plasma", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
