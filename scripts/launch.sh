#!/usr/bin/env bash
# Запуск GUI из любого каталога (в том числе из меню приложений KDE).
# Если PySide6 установлен в виртуальное окружение ~/.local/share/screenhelper-venv
# (или путь к python задан в SCREENHELPER_PYTHON) — используем его.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PY="$HOME/.local/share/screenhelper-venv/bin/python3"
PY="${SCREENHELPER_PYTHON:-python3}"
if [[ -z "${SCREENHELPER_PYTHON:-}" && -x "$VENV_PY" ]]; then
    PY="$VENV_PY"
fi
cd "$ROOT" && exec "$PY" -m screenhelper "$@"
