#!/usr/bin/env bash
# Установка на Fedora (KDE Plasma): KWin-скрипт, systemd --user демон,
# пункт в меню приложений, иконка и Native Messaging host для Firefox.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LINK="$HOME/.local/share/screenhelper-app"
UNIT="$HOME/.config/systemd/user/screenhelper-daemon.service"
DESKTOP="$HOME/.local/share/applications/screenhelper.desktop"
ICON="$HOME/.local/share/icons/hicolor/scalable/apps/screenhelper.svg"

python3 "$ROOT/scripts/install_kwin_script.py" || \
    echo "Предупреждение: KWin-скрипт не активирован сейчас (продолжаем установку в резервном режиме)."
python3 "$ROOT/scripts/install_firefox_extension.py"

# Ссылка без пробелов: systemd корректно делает chdir даже если проект в «Рабочий стол».
mkdir -p "$HOME/.local/share" "$HOME/.config/systemd/user" "$HOME/.local/share/applications"
ln -sfn "$ROOT" "$LINK"
cp "$ROOT/screenhelper-daemon.service" "$UNIT"

chmod +x "$ROOT/scripts/launch.sh" "$ROOT/scripts/native_host.py"
sed "s|__LINK__|$LINK|g" "$ROOT/screenhelper.desktop" > "$DESKTOP"
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
fi
mkdir -p "$(dirname "$ICON")"
cp "$ROOT/assets/screenhelper.svg" "$ICON"

# XDG Autostart: при входе в систему GUI запустится в трее (без всплывающего окна)
python3 "$ROOT/scripts/install_autostart.py"

systemctl --user daemon-reload
systemctl --user enable screenhelper-daemon.service
systemctl --user restart screenhelper-daemon.service
echo
echo "Готово: демон активен, приложение есть в меню KDE («ScreenHelper»)."
echo "Для сайтов в Firefox: about:debugging#/runtime/this-firefox → Загрузить временное расширение"
echo "→ $ROOT/firefox-extension/manifest.json"
