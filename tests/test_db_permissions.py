import os
import stat
from pathlib import Path

import pytest

from screenhelper.db import Interval, Store


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_new_nested_db_directory_is_private(tmp_path):
    db_path = tmp_path / "nested" / "data" / "stats.db"
    store = Store(db_path)
    try:
        store.insert_interval(1000, 1060, Interval("kate", "Kate"))
        assert mode(db_path.parent) == 0o700
        assert mode(db_path) == 0o600
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(db_path) + suffix)
            assert sidecar.exists()
            assert mode(sidecar) == 0o600
    finally:
        store.close()


def test_existing_permissive_db_and_sidecars_are_fixed(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_path = data_dir / "stats.db"
    first = Store(db_path)
    try:
        first.insert_interval(1000, 1060, Interval("kate", "Kate"))
        sidecars = [Path(str(db_path) + suffix) for suffix in ("-wal", "-shm")]
        os.chmod(data_dir, 0o755)
        os.chmod(db_path, 0o644)
        for sidecar in sidecars:
            assert sidecar.exists()
            os.chmod(sidecar, 0o644)

        second = Store(db_path)
        try:
            rows = second.fetch_rows(0, 2000)
            assert [row["app_id"] for row in rows] == ["kate"]
            assert mode(data_dir) == 0o700
            assert mode(db_path) == 0o600
            for sidecar in sidecars:
                assert mode(sidecar) == 0o600
        finally:
            second.close()
    finally:
        first.close()


def test_existing_closed_db_is_fixed(tmp_path):
    data_dir = tmp_path / "data"
    db_path = data_dir / "stats.db"
    first = Store(db_path)
    first.insert_interval(1000, 1060, Interval("kate", "Kate"))
    first.close()
    os.chmod(data_dir, 0o755)
    os.chmod(db_path, 0o644)

    second = Store(db_path)
    try:
        assert [row["app_id"] for row in second.fetch_rows(0, 2000)] == ["kate"]
        assert mode(data_dir) == 0o700
        assert mode(db_path) == 0o600
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(db_path) + suffix)
            assert mode(sidecar) == 0o600
    finally:
        second.close()


def test_existing_readonly_db_is_fixed(tmp_path):
    db_path = tmp_path / "data" / "stats.db"
    first = Store(db_path)
    first.insert_interval(1000, 1060, Interval("kate", "Kate"))
    first.close()

    for permissive in (0o400, 0o000):
        os.chmod(db_path, permissive)
        store = Store(db_path)
        try:
            assert [row["app_id"] for row in store.fetch_rows(0, 2000)] == ["kate"]
            assert mode(db_path) == 0o600
        finally:
            store.close()


def test_symlink_db_is_rejected(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    target = tmp_path / "target.db"
    target.write_bytes(b"")
    os.chmod(target, 0o644)
    link = data_dir / "stats.db"
    link.symlink_to(target)

    store = Store(link)
    with pytest.raises(OSError):
        _ = store.conn
    assert target.read_bytes() == b""
    assert mode(target) == 0o644


def test_symlink_data_dir_is_rejected(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    os.chmod(target, 0o755)
    link = tmp_path / "data"
    link.symlink_to(target)

    store = Store(link / "stats.db")
    with pytest.raises(OSError):
        _ = store.conn
    assert mode(target) == 0o755


def test_symlink_sidecar_is_rejected(tmp_path):
    data_dir = tmp_path / "data"
    db_path = data_dir / "stats.db"
    first = Store(db_path)
    first.insert_interval(1000, 1060, Interval("kate", "Kate"))
    first.close()

    target = tmp_path / "target"
    target.write_bytes(b"")
    os.chmod(target, 0o644)
    sidecar = Path(str(db_path) + "-wal")
    sidecar.symlink_to(target)

    store = Store(db_path)
    with pytest.raises(OSError):
        _ = store.conn
    assert target.read_bytes() == b""
    assert mode(target) == 0o644
