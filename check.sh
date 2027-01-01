#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
ruff check screenhelper scripts tests
python3 -m compileall -q screenhelper scripts
python3 -m pytest -q
echo "Все проверки пройдены"
