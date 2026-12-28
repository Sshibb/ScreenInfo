#!/usr/bin/env bash
# Запуск GUI из любого каталога (в том числе из меню приложений KDE).
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" && exec python3 -m screenhelper "$@"
