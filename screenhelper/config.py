"""Пути, настройки и разрешение метаданных приложений (.desktop)."""

from __future__ import annotations

import configparser
import json
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

APP_NAME = "screenhelper"
XDG_CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
CONFIG_DIR = XDG_CONFIG_HOME / APP_NAME
DATA_DIR = XDG_DATA_HOME / APP_NAME
CONFIG_FILE = CONFIG_DIR / "config.json"
DB_FILE = DATA_DIR / "stats.db"

CATEGORIES = (
    "Работа",
    "Разработка",
    "Браузер",
    "Общение",
    "Медиа",
    "Игры",
    "Система",
    "Прочее",
)

DEFAULT_CONFIG: dict = {
    "interval": 2.0,           # сек между опросами активного окна
    "idle_timeout": 120,       # сек без ввода для простоя (Wayland ext_idle_notifier_v1 и X11)
    "capture_titles": True,    # сохранять заголовки окон в таймлайн
    "ignored_apps": [],        # подстроки app_id, которые не учитываются
    "category_overrides": {},  # app_id (или подстрока) -> категория
    "daily_goal_hours": 8.0,
}

# Первое совпадение побеждает; сопоставляется с app_id, именем и WM_CLASS в нижнем регистре.
CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Разработка", (
        "opencode", "code", "jetbrains", "pycharm", "goland", "clion", "rustrover",
        "kdevelop", "kate", "nvim", "neovim", "vim", "terminal", "konsole",
        "alacritty", "kitty", "wezterm", "docker", "git", "zed", "sublime",
        "eclipse", "androidstudio", "cursor", "gdb", "krusader", "godot",
    )),
    ("Браузер", (
        "firefox", "chrome", "chromium", "brave", "vivaldi", "edge",
        "epiphany", "falkon", "qutebrowser", "konqueror", "ungoogled",
    )),
    ("Общение", (
        "telegram", "discord", "signal", "element", "whatsapp", "slack",
        "teams", "zoom", "jitsi", "skype", "kmail", "thunderbird", "geary",
        "matrix", "tox", "ferdi",
    )),
    ("Медиа", (
        "mpv", "vlc", "spotify", "youtube", "audacious", "rhythmbox",
        "gimp", "krita", "inkscape", "blender", "kdenlive", "obs",
        "shotcut", "gwenview", "eog", "spectacle", "phonon",
    )),
    ("Игры", (
        "steam", "lutris", "heroic", "minecraft", "cs2", "dota",
        "wine", "proton", "retroarch", "itch", "game",
    )),
    ("Система", (
        "plasmashell", "kwin", "systemsettings", "dolphin", "nautilus",
        "plasma", "settings", "filemanager", "policykit", "authentication",
        "discover", "gnome-control-center", "xfce4", "ksmserver", "krunner",
        "windscribe", "xwaylandvideobridge",
    )),
    ("Работа", (
        "libreoffice", "onlyoffice", "wps", "kcalc", "evince", "okular",
        "joplin", "obsidian", "notion", "todoist", "calendar", "korganizer",
        "nextcloud", "owncloud", "pdf", "zotero",
    )),
)


@dataclass(frozen=True)
class AppInfo:
    app_id: str
    name: str
    icon_name: str = ""
    category: str = "Прочее"


_CONFIG_CACHE_KEY: tuple | None = None
_CONFIG_CACHE_VALUE: dict = {}


def load_config() -> dict:
    """Читает настройки с диска только если файл изменился (кэш по mtime/size)."""
    global _CONFIG_CACHE_KEY, _CONFIG_CACHE_VALUE
    try:
        st = CONFIG_FILE.stat()
        stamp: tuple | None = (st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = None
    if stamp == _CONFIG_CACHE_KEY and _CONFIG_CACHE_VALUE:
        return dict(_CONFIG_CACHE_VALUE)

    cfg = dict(DEFAULT_CONFIG)
    if stamp is not None:
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for key in DEFAULT_CONFIG:
                    if key in data:
                        cfg[key] = data[key]
        except (OSError, ValueError):
            pass
    try:
        cfg["interval"] = max(0.5, min(30.0, float(cfg.get("interval", 2.0))))
    except (TypeError, ValueError):
        cfg["interval"] = 2.0
    _CONFIG_CACHE_KEY = stamp
    _CONFIG_CACHE_VALUE = cfg
    return dict(cfg)


def save_config(patch: dict) -> dict:
    global _CONFIG_CACHE_KEY, _CONFIG_CACHE_VALUE
    _CONFIG_CACHE_KEY = None  # сброс кэша перед сохранением
    cfg = load_config()
    cfg.update(patch)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, CONFIG_FILE)  # атомарная запись — демон никогда не увидит полфайла
    _CONFIG_CACHE_KEY = None
    _CONFIG_CACHE_VALUE = {}
    desktop_entry_info.cache_clear()
    return cfg


def categorize(app_id: str, name: str = "", extra: str = "") -> str:
    overrides = load_config().get("category_overrides") or {}
    haystack = " ".join((app_id, name, extra)).lower()
    for key, category in overrides.items():
        if key and key.lower() in haystack and category in CATEGORIES:
            return category
    for category, keywords in CATEGORY_RULES:
        if any(word in haystack for word in keywords):
            return category
    return "Прочее"


def is_ignored(app_id: str, name: str = "", ignored: list | tuple | None = None) -> bool:
    if ignored is None:
        ignored = load_config().get("ignored_apps") or []
    haystack = (app_id + " " + name).lower()
    return any(item and str(item).lower() in haystack for item in ignored)


def _application_dirs() -> list[Path]:
    dirs: list[Path] = [XDG_DATA_HOME / "applications"]
    for raw in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":"):
        if raw:
            dirs.append(Path(raw) / "applications")
    dirs.extend((
        Path("/var/lib/snapd/desktop/applications"),
        Path.home() / ".local/share/flatpak/exports/share/applications",
        Path("/var/lib/flatpak/exports/share/applications"),
        Path.home() / ".config",  # пользовательские .desktop в ~/.config
    ))
    return dirs


@lru_cache(maxsize=512)
def desktop_entry_info(desktop_file: str) -> tuple[str, str, str]:
    """Ищет .desktop и возвращает (name, icon_name, comment)."""
    if not desktop_file or not desktop_file.endswith(".desktop"):
        return ("", "", "")
    filename = Path(desktop_file).name
    for directory in _application_dirs():
        path = directory / filename
        if not path.is_file():
            continue
        parser = configparser.RawConfigParser(interpolation=None, strict=False)
        try:
            parser.read(path, encoding="utf-8")
            if not parser.has_section("Desktop Entry"):
                continue
            entry = parser["Desktop Entry"]
            name = (
                entry.get("Name[ru_RU]")
                or entry.get("Name[ru]")
                or entry.get("Name")
                or ""
            )
            icon = entry.get("Icon", "")
            comment = entry.get("Comment[ru]", "") or entry.get("Comment", "")
            return (name, icon, comment)
        except (OSError, configparser.Error, UnicodeDecodeError):
            continue
    return ("", "", "")


def slugify_app(app_id: str) -> str:
    """Человекочитаемый идентификатор из .desktop / WM_CLASS."""
    if not app_id:
        return "unknown"
    name = Path(app_id).name
    name = re.sub(r"\.desktop$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\.flatpak$", "", name, flags=re.IGNORECASE)
    return name.lower() or "unknown"


def canonical_app_id(app_id: str) -> str:
    """Единый ключ приложения: 'org.mozilla.firefox.desktop' и 'firefox' -> 'firefox'."""
    if not app_id:
        return "unknown"
    stem = re.sub(r"\.(desktop|flatpak)$", "", Path(str(app_id)).name, flags=re.IGNORECASE)
    last = stem.split(".")[-1] or stem
    return last.strip().lower() or "unknown"


DISPLAY_NAMES = {
    "opencode": "OpenCode",
    "code": "VS Code",
    "vscode": "VS Code",
    "kate": "Kate",
    "konsole": "Konsole",
    "plasmashell": "Plasma",
    "dolphin": "Dolphin",
    "kwin": "KWin",
    "firefox": "Firefox",
    "chromium": "Chromium",
    "chrome": "Google Chrome",
    "discord": "Discord",
    "telegram": "Telegram",
    "steam": "Steam",
    "python3": "Python",
    "godot": "Godot Engine",
    "windscribe": "Windscribe",
}


def pretty_name(app_id: str) -> str:
    """Превращает 'ai.opencode.desktop' или 'org.mozilla.firefox' в читаемое имя."""
    base = re.sub(r"\.desktop$", "", Path(str(app_id)).name, flags=re.IGNORECASE)
    last = base.split(".")[-1] or base
    key = last.lower()
    if key in DISPLAY_NAMES:
        return DISPLAY_NAMES[key]
    if any(ch.isupper() for ch in last):
        return last
    return last.replace("_", " ").replace("-", " ").capitalize()


def display_app_name(app_id: str, stored_name: str = "") -> str:
    """Единое отображаемое имя для уже сохранённых в БД строк."""
    stored = (stored_name or "").strip()
    stem = re.sub(r"\.desktop$", "", stored, flags=re.IGNORECASE)
    if not stored or stored.endswith(".desktop"):
        return pretty_name(app_id)
    # 'firefox' при app_id='firefox' -> 'Firefox'; 'org.mozilla.firefox' -> тоже.
    if stem.lower() == canonical_app_id(app_id) or (stored == stored.lower() and "." in stored and " " not in stored):
        return pretty_name(stored)
    return stored


def resolve_app(
    desktop_file: str = "",
    resource_class: str = "",
    resource_name: str = "",
    process_name: str = "",
    fallback_title: str = "",
) -> AppInfo:
    raw_id = (
        desktop_file
        or resource_class
        or resource_name
        or process_name
        or slugify_app(fallback_title)
    )
    app_id = canonical_app_id(raw_id)
    # KWin-скрипт может передать desktopFileName без расширения .desktop
    candidates = []
    for candidate in (desktop_file, resource_class):
        candidate = (candidate or "").strip()
        if candidate:
            candidates.append(candidate if candidate.endswith(".desktop") else candidate + ".desktop")
    dm_name, icon_name = "", ""
    for entry_file in dict.fromkeys(candidates):
        dm_name, icon_name, _ = desktop_entry_info(entry_file)
        if dm_name or icon_name:
            break
    name = (
        dm_name
        or (pretty_name(app_id) if app_id != "unknown" else "")
        or resource_name
        or process_name
        or fallback_title
        or app_id
    )
    category = categorize(app_id, name, f"{resource_class} {resource_name} {process_name} {desktop_file}")
    return AppInfo(app_id=app_id, name=name, icon_name=icon_name, category=category)
