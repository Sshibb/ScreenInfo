import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from screenhelper import config, db  # noqa: E402


@pytest.fixture
def store(tmp_path, monkeypatch):
    """Временная база и настройки: настоящие данные пользователя не трогаются."""
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config" / "config.json")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "_CONFIG_CACHE_KEY", None)
    monkeypatch.setattr(config, "_CONFIG_CACHE_VALUE", {})
    s = db.Store(tmp_path / "data" / "stats.db")
    yield s
    s.close()
