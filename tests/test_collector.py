import time

from screenhelper import config
from screenhelper.collector import Collector
from screenhelper.sources import WindowSample


class FakeSource:
    def poll(self):
        return None


class FakePushSource:
    def __init__(self, sample):
        self.sample = sample

    def poll(self):
        return self.sample

    def handle_window_event(self, payload):
        pass


def make_collector(store):
    return Collector(store=store, source=FakeSource(), config=config.load_config())


def rows(store):
    return store.conn.execute(
        "SELECT app_id, started_at, ended_at, open FROM sessions ORDER BY started_at"
    ).fetchall()


def test_ignored_app_is_not_recorded(store):
    config.save_config({"ignored_apps": ["secret"]})
    collector = make_collector(store)
    collector.on_sample(WindowSample("secret", "Secret"), now=1000)
    collector.on_sample(WindowSample("secret", "Secret"), now=1100)
    collector.checkpoint(1200)
    assert rows(store) == []


def test_ignore_matches_id_and_name_case_insensitive(store):
    config.save_config({"ignored_apps": ["SeCrEt"]})
    collector = make_collector(store)
    collector.on_sample(WindowSample("my-secret-app", "Notes"), now=1000)
    collector.on_sample(WindowSample("notes", "My SECRET Notes"), now=1010)
    assert rows(store) == []


def test_switch_through_ignored_app_does_not_bridge_intervals(store):
    config.save_config({"ignored_apps": ["secret"]})
    collector = make_collector(store)
    collector.on_sample(WindowSample("kate", "Kate"), now=1000)
    collector.on_sample(WindowSample("secret", "Secret"), now=1010)
    collector.on_sample(WindowSample("secret", "Secret"), now=1050)
    collector.on_sample(WindowSample("kate", "Kate"), now=1060)
    collector.flush(1070)

    result = [(r["app_id"], r["started_at"], r["ended_at"], r["open"]) for r in rows(store)]
    assert result == [
        ("kate", 1000, 1010, 0),
        ("kate", 1060, 1070, 0),
    ]


def test_reload_config_drops_open_ignored_interval(store):
    config.save_config({"ignored_apps": []})
    collector = make_collector(store)
    collector.on_sample(WindowSample("kate", "Kate"), now=1000)
    collector.checkpoint(1020)
    assert len(rows(store)) == 1

    config.save_config({"ignored_apps": ["kate"]})
    collector.reload_config()
    assert rows(store) == []

    collector.on_sample(WindowSample("kate", "Kate"), now=1030)
    collector.flush(1040)
    assert rows(store) == []


def test_reload_config_keeps_open_nonignored_interval(store):
    config.save_config({"ignored_apps": []})
    collector = make_collector(store)
    collector.on_sample(WindowSample("kate", "Kate"), now=1000)

    config.save_config({"ignored_apps": ["other"]})
    collector.reload_config()
    result = [(r["app_id"], r["open"]) for r in rows(store)]
    assert result == [("kate", 1)]

    collector.flush(1010)
    result = [(r["app_id"], r["started_at"], r["ended_at"], r["open"]) for r in rows(store)]
    assert result == [("kate", 1000, 1010, 0)]


def test_config_change_drops_open_interval_on_next_event(store):
    config.save_config({"ignored_apps": []})
    collector = make_collector(store)
    collector.on_sample(WindowSample("kate", "Kate"), now=1000)

    config.save_config({"ignored_apps": ["kate"]})
    collector.on_sample(WindowSample("dolphin", "Dolphin"), now=1030)
    collector.flush(1040)
    result = [(r["app_id"], r["started_at"], r["ended_at"], r["open"]) for r in rows(store)]
    assert result == [("dolphin", 1030, 1040, 0)]


def test_config_change_drops_open_interval_before_checkpoint(store):
    config.save_config({"ignored_apps": []})
    collector = make_collector(store)
    collector.on_sample(WindowSample("kate", "Kate"), now=1000)

    config.save_config({"ignored_apps": ["kate"]})
    collector.checkpoint(1020)
    assert rows(store) == []


def test_browser_event_does_not_bypass_ignore(store):
    config.save_config({"ignored_apps": []})
    source = FakePushSource(WindowSample("firefox", "Firefox"))
    collector = Collector(store=store, source=source, config=config.load_config())
    collector.on_sample(WindowSample("firefox", "Firefox"), now=time.time())

    config.save_config({"ignored_apps": ["firefox"]})
    collector.on_browser_event('{"domain": "example.com", "focused": true}')
    assert rows(store) == []
