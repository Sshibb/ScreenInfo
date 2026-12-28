"""Главное окно и трей ScreenHelper (PySide6).

Оформление автоматически подстраивается под светлую/тёмную тему Plasma
(BreezeLight / BreezeDark и т.п.). Графики не используют анимации, окно
обновляется раз в 30 с только когда видимо (плюс мгновенно при показе из трея).
"""

from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from .. import autostart as _autostart
from ..config import (
    CATEGORIES, CONFIG_DIR, desktop_entry_info, display_app_name, load_config, save_config,
)
from ..db import Store, day_bounds, iter_hour_slices, summarize, week_bounds
from ..device import snapshot as device_snapshot
from ..format import fmt_duration
from ..wellbeing import compute as compute_wellbeing
from .charts import (
    CATEGORY_COLORS,
    ChartPalette,
    category_donut,
    hourly_chart,
    top_apps_chart,
    weekly_chart,
)

ROOT_DIR = Path(__file__).resolve().parents[2]
APP_SVG = ROOT_DIR / "assets/screenhelper.svg"

REFRESH_MS = 30_000
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)

TAB_TODAY, TAB_WEEK, TAB_SITES, TAB_HEATMAP, TAB_TIMELINE, TAB_BALANCE, TAB_SETTINGS = range(7)
DATE_TABS = (TAB_TODAY, TAB_WEEK, TAB_SITES, TAB_TIMELINE)
PAGE_TITLES = ("Сегодня", "Неделя", "Сайты", "Хитмап", "Таймлайн", "Баланс и устройство", "Настройки")
NAV_LABELS = (
    ("today", "Сегодня"),
    ("week", "Неделя"),
    ("sites", "Сайты"),
    ("heatmap", "Хитмап"),
    ("timeline", "Таймлайн"),
    ("balance", "Баланс и устройство"),
    ("settings", "Настройки"),
)


# ---------- палитры и форматирование ----------


def build_theme(dark: bool) -> dict:
    if dark:
        return {
            "dark": True,
            "window": "#161A20",
            "surface": "#1F252E",
            "surface_alt": "#1B212A",
            "sidebar": "#1A1F27",
            "sidebar_hover": "#222934",
            "sidebar_selected": "#27364C",
            "accent": "#5A9BF6",
            "accent_soft": "#25374F",
            "accent_hover": "#70AAFA",
            "text": "#EDF2F8",
            "muted": "#93A1B4",
            "border": "#2D3643",
            "grid": "#29313D",
            "track": "#2B3442",
            "input_bg": "#171C23",
            "heat_empty": "#232A35",
            "success": "#35C08A",
        }
    return {
        "dark": False,
        "window": "#F3F5F9",
        "surface": "#FFFFFF",
        "surface_alt": "#F7F9FC",
        "sidebar": "#FFFFFF",
        "sidebar_hover": "#F4F7FB",
        "sidebar_selected": "#EBF2FF",
        "accent": "#2B6CEE",
        "accent_soft": "#EBF2FF",
        "accent_hover": "#1F5AD6",
        "text": "#17212E",
        "muted": "#64748B",
        "border": "#E3E8F0",
        "grid": "#ECF0F6",
        "track": "#E9EEF5",
        "input_bg": "#FFFFFF",
        "heat_empty": "#EBF0F7",
        "success": "#169B6B",
    }


def chart_palette(theme: dict) -> ChartPalette:
    return ChartPalette(
        accent=theme["accent"],
        text=theme["text"],
        muted=theme["muted"],
        grid=theme["grid"],
    )


def apply_app_palette(app: QApplication, theme: dict) -> None:
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(theme["window"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(theme["text"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(theme["surface"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(theme["surface_alt"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(theme["text"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(theme["surface"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(theme["text"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(theme["accent"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme["muted"]))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(theme["surface"]))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(theme["text"]))
    pal.setColor(QPalette.ColorRole.Link, QColor(theme["accent"]))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(theme["muted"]))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(theme["muted"]))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(theme["muted"]))
    app.setPalette(pal)


def fmt_date(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def heat_color(ratio: float, theme: dict) -> str:
    base = QColor(theme["heat_empty"])
    accent = QColor(theme["accent"])
    t = max(0.0, min(1.0, ratio)) ** 0.62
    r = round(base.red() + (accent.red() - base.red()) * t)
    g = round(base.green() + (accent.green() - base.green()) * t)
    b = round(base.blue() + (accent.blue() - base.blue()) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


# ---------- иконки ----------


@lru_cache(maxsize=512)
def app_icon(icon_name: str, app_id: str, app_name: str = "") -> QIcon:
    if app_id == "__desktop__":
        ic = QIcon.fromTheme("user-desktop")
        return ic if not ic.isNull() else QIcon.fromTheme("plasma")
    if app_id == "__locked__":
        ic = QIcon.fromTheme("system-lock-screen")
        return ic if not ic.isNull() else QIcon.fromTheme("preferences-system")
    candidates = [icon_name]
    low = f"{app_id} {app_name}".lower()
    mapping = (
        ("godot", "godot"),
        ("firefox", "firefox"), ("chrome", "google-chrome"), ("chromium", "chromium"),
        ("edge", "microsoft-edge"), ("brave", "brave-browser"),
        ("opencode", "applications-development"), ("code", "code"), ("vscode", "code"),
        ("kate", "kate"), ("konsole", "konsole"), ("terminal", "utilities-terminal"),
        ("alacritty", "utilities-terminal"), ("kitty", "utilities-terminal"),
        ("discord", "discord"), ("telegram", "telegram"), ("thunderbird", "thunderbird"),
        ("steam", "steam"), ("lutris", "lutris"), ("heroic", "heroic"),
        ("dolphin", "system-file-manager"), ("nautilus", "system-file-manager"),
        ("libreoffice", "libreoffice-writer"), ("vlc", "vlc"), ("mpv", "mpv"),
        ("gimp", "gimp"), ("krita", "krita"), ("inkscape", "inkscape"), ("blender", "blender"),
        ("obs", "obs"), ("spotify", "spotify"), ("okular", "okular"), ("evince", "evince"),
        ("plasma", "plasma"), ("settings", "preferences-system"),
        ("kwin", "preferences-system-windows"), ("obsidian", "obsidian"),
        ("notion", "notion"), ("zoom", "zoom"), ("slack", "slack"),
    )
    for key, theme in mapping:
        if key in low and theme not in candidates:
            candidates.append(theme)
    # Пробуем .desktop-файл (например firefox.desktop или org.mozilla.firefox.desktop).
    for fname in (f"{app_id}.desktop", f"org.mozilla.{app_id}.desktop", f"org.kde.{app_id}.desktop"):
        _n, icon, _c = desktop_entry_info(fname)
        if icon and icon not in candidates:
            candidates.append(icon)
            break
    for name in candidates:
        if name:
            icon = QIcon.fromTheme(name)
            if not icon.isNull():
                return icon
    return QIcon.fromTheme("application-x-executable")


def _draw_vector_icon(kind: str, color: str) -> QPixmap:
    size = 40  # рисуем 20x20 при scale=2 для чёткости на HiDPI
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    pix.setDevicePixelRatio(2.0)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "today":
        p.drawEllipse(QPointF(10, 10), 7.2, 7.2)
        p.drawLine(QPointF(10, 6.2), QPointF(10, 10))
        p.drawLine(QPointF(10, 10), QPointF(12.8, 11.6))
    elif kind == "week":
        p.drawLine(QPointF(3.5, 16.5), QPointF(16.5, 16.5))
        p.drawRoundedRect(QRectF(4.5, 10, 3.0, 6), 0.8, 0.8)
        p.drawRoundedRect(QRectF(8.5, 6, 3.0, 10), 0.8, 0.8)
        p.drawRoundedRect(QRectF(12.5, 8, 3.0, 8), 0.8, 0.8)
    elif kind == "sites":
        p.drawEllipse(QPointF(10, 10), 7.2, 7.2)
        p.drawEllipse(QRectF(6.2, 2.8, 7.6, 14.4))
        p.drawLine(QPointF(3, 10), QPointF(17, 10))
    elif kind == "heatmap":
        for row in range(3):
            for col in range(3):
                x, y = 3.6 + col * 4.6, 3.6 + row * 4.6
                p.drawRoundedRect(QRectF(x, y, 3.2, 3.2), 0.7, 0.7)
    elif kind == "timeline":
        for y in (5.0, 10.0, 15.0):
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(4.5, y), 1.2, 1.2)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawLine(QPointF(8, y), QPointF(16.2, y))
    elif kind == "balance":
        path = QPainterPath(QPointF(2.5, 10.5))
        path.lineTo(6.5, 10.5)
        path.lineTo(8.5, 5.5)
        path.lineTo(11.5, 14.5)
        path.lineTo(13.5, 10.5)
        path.lineTo(17.5, 10.5)
        p.drawPath(path)
    else:  # settings — ползунки
        p.drawLine(QPointF(3.5, 6), QPointF(16.5, 6))
        p.drawLine(QPointF(3.5, 10), QPointF(16.5, 10))
        p.drawLine(QPointF(3.5, 14), QPointF(16.5, 14))
        for x, y in ((8, 6), (13, 10), (7, 14)):
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x, y), 1.7, 1.7)
            p.setBrush(Qt.BrushStyle.NoBrush)
    p.end()
    return pix


def nav_icon(kind: str, normal_color: str, selected_color: str) -> QIcon:
    icon = QIcon()
    icon.addPixmap(_draw_vector_icon(kind, normal_color), QIcon.Mode.Normal, QIcon.State.Off)
    icon.addPixmap(_draw_vector_icon(kind, selected_color), QIcon.Mode.Selected, QIcon.State.On)
    return icon


def make_tray_icon(paused: bool = False, dark: bool = False) -> QIcon:
    if not paused and APP_SVG.is_file():
        return QIcon(str(APP_SVG))
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QBrush(QColor("#94A3B8" if paused else "#2B6CEE")))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(4, 4, 56, 56, 15, 15)
    painter.setPen(QPen(QColor("#FFFFFF"), 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(32, 32, 32, 18)
    painter.drawLine(32, 32, 42, 37)
    painter.end()
    return QIcon(pix)


# ---------- базовые карточки ----------


class KpiCard(QFrame):
    def __init__(self, title: str, accent: str = "#2B6CEE", parent=None, compact: bool = False):
        super().__init__(parent)
        self.setObjectName("card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        pad = 12 if compact else 16
        layout.setContentsMargins(pad, 10 if compact else 12, pad, 10 if compact else 12)
        layout.setSpacing(4)

        head = QHBoxLayout()
        head.setSpacing(7)
        dot_box = QVBoxLayout()
        dot_box.setContentsMargins(0, 4, 0, 0)
        self.dot = QFrame()
        self.dot.setFixedSize(8, 8)
        self.dot.setStyleSheet(f"background: {accent}; border-radius: 4px;")
        dot_box.addWidget(self.dot)
        dot_box.addStretch(1)
        head.addLayout(dot_box, 0)
        self.title = QLabel(title)
        self.title.setObjectName("kpiTitle")
        self.title.setWordWrap(True)
        head.addWidget(self.title, 1)
        layout.addLayout(head)

        self.value = QLabel("—")
        self.value.setObjectName("kpiSmallValue" if compact else "kpiValue")
        self.value.setWordWrap(True)
        layout.addWidget(self.value)

    def set_value(self, text: str):
        self.value.setText(text)


class ChartSlot(QFrame):
    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setMinimumHeight(275)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 12)
        layout.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(8)
        head_label = QLabel(title)
        head_label.setObjectName("sectionTitle")
        head.addWidget(head_label)
        head.addStretch(1)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("muted")
            head.addWidget(sub)
        layout.addLayout(head)

        self.placeholder = QLabel("Нет данных за выбранный период")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setObjectName("muted")
        self.placeholder.setMinimumHeight(190)
        layout.addWidget(self.placeholder, 1)
        self._layout = layout
        self._chart_widget: QWidget | None = None

    def set_chart(self, widget: QWidget):
        if self._chart_widget is not None:
            self._layout.removeWidget(self._chart_widget)
            self._chart_widget.deleteLater()
            self._chart_widget = None
        if widget is self.placeholder:
            self.placeholder.show()
            return
        self.placeholder.hide()
        self._layout.addWidget(widget, 1)
        self._chart_widget = widget


class HeatmapWidget(QFrame):
    """Сетка 7 дней × 24 часа: создаётся один раз, дальше только перекрашивается."""

    def __init__(self, theme: dict, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.addStretch(1)

        center = QHBoxLayout()
        center.addStretch(1)
        grid = QGridLayout()
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(4)

        grid.addWidget(QLabel(""), 0, 0)
        for h in range(24):
            grid.setColumnStretch(h + 1, 1)
            lbl = QLabel(f"{h:02d}" if h % 3 == 0 else "")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setObjectName("muted")
            lbl.setMinimumWidth(0)
            lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            grid.addWidget(lbl, 0, h + 1)

        self.cells: list[list[QLabel]] = []
        for d in range(7):
            day_lbl = QLabel(WEEKDAYS[d])
            day_lbl.setObjectName("muted")
            day_lbl.setFixedWidth(34)
            grid.addWidget(day_lbl, d + 1, 0)
            row = []
            for h in range(24):
                cell = QLabel("")
                cell.setMinimumSize(16, 28)
                cell.setMaximumHeight(32)
                cell.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                cell.setToolTip(f"{WEEKDAYS[d]} {h:02d}:00")
                grid.addWidget(cell, d + 1, h + 1)
                row.append(cell)
            self.cells.append(row)
        center.addLayout(grid)
        center.addStretch(1)
        outer.addLayout(center)
        outer.addSpacing(10)

        legend = QHBoxLayout()
        legend.addStretch(1)
        less = QLabel("Меньше")
        less.setObjectName("muted")
        legend.addWidget(less)
        self.legend_boxes: list[QLabel] = []
        for i in range(7):
            box = QLabel("")
            box.setFixedSize(20, 13)
            legend.addWidget(box)
            self.legend_boxes.append(box)
        more = QLabel("Больше")
        more.setObjectName("muted")
        legend.addWidget(more)
        legend.addStretch(1)
        outer.addLayout(legend)
        outer.addStretch(1)
        self._apply_legend()

    def _apply_legend(self):
        for i, box in enumerate(self.legend_boxes):
            box.setStyleSheet(
                f"background: {heat_color(i / 6, self.theme)}; border-radius: 3px;"
            )

    def set_data(self, matrix: list[list[float]]):
        mx = max((max(row) for row in matrix), default=0.0) or 1.0
        for d in range(7):
            for h in range(24):
                sec = matrix[d][h]
                cell = self.cells[d][h]
                cell.setStyleSheet(
                    f"background: {heat_color(sec / mx, self.theme)}; border-radius: 4px;"
                )
                cell.setToolTip(f"{WEEKDAYS[d]} {h:02d}:00–{h:02d}:59\nАктивность: {fmt_duration(sec)}")


def make_apps_tree(headers, stretch_col: int = 0, num_cols=()) -> QTreeWidget:
    tree = QTreeWidget()
    tree.setColumnCount(len(headers))
    tree.setHeaderLabels(headers)
    tree.setRootIsDecorated(False)
    tree.setIndentation(0)
    tree.setAlternatingRowColors(True)
    tree.setUniformRowHeights(True)
    tree.setIconSize(QSize(18, 18))
    tree.setEditTriggers(QTreeWidget.EditTrigger.NoEditTriggers)
    tree.setSelectionBehavior(QTreeWidget.SelectionBehavior.SelectRows)
    tree.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
    tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    tree.setMinimumHeight(220)

    header = tree.header()
    header.setHighlightSections(False)
    header.setStretchLastSection(False)
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
    for col in num_cols:
        header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        tree.headerItem().setTextAlignment(col, Qt.AlignmentFlag.AlignRight)
    return tree


def category_color(category: str, dark: bool) -> QColor:
    c = QColor(CATEGORY_COLORS.get(category, "#64748B"))
    if dark:
        # В тёмной теме делаем текст категории чуть светлее для контраста.
        c = c.lighter(122)
    return c


# ---------- главное окно ----------


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.store = Store()
        self._ipc_server = None
        self.day = datetime.now().date()
        self.week_offset = 0
        self.active_tab = TAB_TODAY
        self.heatmap_days = 7
        pal = QApplication.palette().color(QPalette.ColorRole.Window)
        self.theme = build_theme(pal.lightness() < 128)
        self.cpal = chart_palette(self.theme)

        self.setWindowTitle("ScreenHelper")
        if APP_SVG.is_file():
            self.setWindowIcon(QIcon(str(APP_SVG)))
        self.resize(1180, 780)
        self.setMinimumSize(880, 600)

        self._build_ui()
        self._build_tray()
        self._load_settings_form()
        self.refresh()

        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self._on_timer)
        self.timer.start()

    # ---------- построение интерфейса ----------

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_sidebar())

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self._build_header())

        self.stack = QStackedWidget()
        for page in (
            self._make_today_page(),
            self._make_week_page(),
            self._make_sites_page(),
            self._make_heatmap_page(),
            self._make_timeline_page(),
            self._make_balance_page(),
            self._make_settings_page(),
        ):
            self.stack.addWidget(page)
        right.addWidget(self.stack, 1)
        outer.addLayout(right, 1)
        self.setCentralWidget(root)
        self._apply_style()

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("sidebarBox")
        sidebar.setFixedWidth(222)
        lay = QVBoxLayout(sidebar)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        brand = QFrame()
        brand.setObjectName("brandBox")
        brand.setFixedHeight(76)
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(18, 0, 14, 0)
        bl.setSpacing(11)
        icon_lbl = QLabel()
        icon_lbl.setFixedSize(34, 34)
        icon_lbl.setScaledContents(True)
        if APP_SVG.is_file():
            icon_lbl.setPixmap(QIcon(str(APP_SVG)).pixmap(68, 68))
        bl.addWidget(icon_lbl)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        t1 = QLabel("ScreenHelper")
        t1.setObjectName("brandTitle")
        t2 = QLabel("Экранное время")
        t2.setObjectName("muted")
        titles.addWidget(t1)
        titles.addWidget(t2)
        bl.addLayout(titles, 1)
        lay.addWidget(brand)

        self.nav = QListWidget()
        self.nav.setObjectName("sidebar")
        self.nav.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.nav.setIconSize(QSize(19, 19))
        for kind, label in NAV_LABELS:
            self.nav.addItem(label)
            item = self.nav.item(self.nav.count() - 1)
            item.setIcon(nav_icon(kind, self.theme["muted"], self.theme["accent"]))
        self.nav.setCurrentRow(0)
        self.nav.currentRowChanged.connect(self._on_tab_changed)
        lay.addWidget(self.nav, 1)

        footer = QFrame()
        footer.setObjectName("sideFooter")
        fl = QVBoxLayout(footer)
        fl.setContentsMargins(18, 14, 18, 16)
        fl.setSpacing(4)
        self.side_status = QLabel("● Сбор идёт")
        self.side_status.setObjectName("statusOk")
        self.side_today = QLabel("—")
        self.side_today.setObjectName("sideTodayValue")
        side_caption = QLabel("на экране сегодня")
        side_caption.setObjectName("muted")
        fl.addWidget(self.side_status)
        fl.addWidget(self.side_today)
        fl.addWidget(side_caption)
        lay.addWidget(footer)
        return sidebar

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(74)
        hbox = QHBoxLayout(header)
        hbox.setContentsMargins(26, 10, 24, 10)
        hbox.setSpacing(10)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.page_title = QLabel("Сегодня")
        self.page_title.setObjectName("pageTitle")
        self.date_label = QLabel("")
        self.date_label.setObjectName("muted")
        titles.addWidget(self.page_title)
        titles.addWidget(self.date_label)
        hbox.addLayout(titles)
        hbox.addStretch(1)

        nav_box = QHBoxLayout()
        nav_box.setSpacing(6)
        self.prev_btn = QPushButton("‹")
        self.prev_btn.setFixedSize(34, 34)
        self.prev_btn.setToolTip("Раньше")
        self.today_btn = QPushButton("Сегодня")
        self.today_btn.setFixedHeight(34)
        self.next_btn = QPushButton("›")
        self.next_btn.setFixedSize(34, 34)
        self.next_btn.setToolTip("Позже")
        self.prev_btn.clicked.connect(lambda: self._shift_date(-1))
        self.next_btn.clicked.connect(lambda: self._shift_date(1))
        self.today_btn.clicked.connect(self._reset_date)
        nav_box.addWidget(self.prev_btn)
        nav_box.addWidget(self.today_btn)
        nav_box.addWidget(self.next_btn)
        hbox.addLayout(nav_box)

        spacer = QWidget()
        spacer.setFixedWidth(6)
        hbox.addWidget(spacer)

        self.pause_btn = QPushButton()
        self.pause_btn.setFixedHeight(34)
        self.pause_btn.clicked.connect(self._toggle_pause)
        hbox.addWidget(self.pause_btn)
        self.apply_pause_label()
        return header

    def _make_scroll_page(self):
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        inner.setObjectName("pageInner")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(16)
        scroll.setWidget(inner)
        return scroll, layout

    def _make_today_page(self):
        scroll, layout = self._make_scroll_page()
        kpis = QHBoxLayout()
        kpis.setSpacing(14)
        self.kpi_screen = KpiCard("Экранное время", "#2B6CEE")
        self.kpi_screen.setToolTip("Время с разблокированным экраном (активность + простой без ввода)")
        self.kpi_active = KpiCard("Активное время", "#17A892")
        self.kpi_active.setToolTip("Время с вводом с клавиатуры или мыши — без простоя и блокировки")
        self.kpi_apps = KpiCard("Приложений", "#6D54E8")
        self.kpi_apps.setToolTip("Приложения, которыми пользовались активно (простой не учитывается)")
        self.kpi_switches = KpiCard("Переключений", "#E69725")
        self.kpi_switches.setToolTip("Переходы между разными приложениями при активной работе")
        for card in (self.kpi_screen, self.kpi_active, self.kpi_apps, self.kpi_switches):
            kpis.addWidget(card, 1)
        layout.addLayout(kpis)

        row2 = QHBoxLayout()
        row2.setSpacing(14)
        self.today_apps_slot = ChartSlot("Топ приложений", "минуты")
        self.today_cats_slot = ChartSlot("По категориям", "активное время")
        row2.addWidget(self.today_apps_slot, 3)
        row2.addWidget(self.today_cats_slot, 2)
        layout.addLayout(row2)

        self.today_hours_slot = ChartSlot("Активность по часам дня", "минуты")
        self.today_hours_slot.setMinimumHeight(230)
        layout.addWidget(self.today_hours_slot)

        apps_head = QLabel("Все приложения")
        apps_head.setObjectName("sectionTitle")
        layout.addWidget(apps_head)
        self.today_apps = make_apps_tree(("Приложение", "Категория", "Время", "Доля"), num_cols=(2, 3))
        layout.addWidget(self.today_apps)
        return scroll

    def _make_week_page(self):
        scroll, layout = self._make_scroll_page()
        kpis = QHBoxLayout()
        kpis.setSpacing(14)
        self.week_total = KpiCard("За неделю", "#6D54E8")
        self.week_avg = KpiCard("В среднем в день", "#2B6CEE")
        self.week_best = KpiCard("Самый активный день", "#17A892")
        for card in (self.week_total, self.week_avg, self.week_best):
            kpis.addWidget(card, 1)
        layout.addLayout(kpis)

        charts = QHBoxLayout()
        charts.setSpacing(14)
        self.week_days_slot = ChartSlot("Экранное время по дням", "часы")
        self.week_cats_slot = ChartSlot("Категории", "активное время")
        charts.addWidget(self.week_days_slot, 3)
        charts.addWidget(self.week_cats_slot, 2)
        layout.addLayout(charts)

        apps_head = QLabel("Приложения за неделю")
        apps_head.setObjectName("sectionTitle")
        layout.addWidget(apps_head)
        self.week_apps = make_apps_tree(("Приложение", "Категория", "Время", "Доля"), num_cols=(2, 3))
        self.week_apps.setMinimumHeight(260)
        layout.addWidget(self.week_apps)
        return scroll

    def _make_sites_page(self):
        scroll, layout = self._make_scroll_page()
        self.sites_hint_card = QFrame()
        self.sites_hint_card.setObjectName("infoBanner")
        hl = QHBoxLayout(self.sites_hint_card)
        hl.setContentsMargins(16, 12, 16, 12)
        self.sites_hint = QLabel(
            "Время по сайтам собирает расширение ScreenHelper для Firefox (about:debugging → "
            "«Загрузить временное расширение» → firefox-extension/manifest.json). Приватные окна не учитываются."
        )
        self.sites_hint.setWordWrap(True)
        self.sites_hint.setObjectName("muted")
        hl.addWidget(self.sites_hint)
        layout.addWidget(self.sites_hint_card)

        kpis = QHBoxLayout()
        kpis.setSpacing(14)
        self.sites_total = KpiCard("Время на сайтах", "#17A892")
        self.sites_count = KpiCard("Доменов", "#2B6CEE")
        self.sites_top = KpiCard("Самый частый сайт", "#E69725")
        for card in (self.sites_total, self.sites_count, self.sites_top):
            kpis.addWidget(card, 1)
        layout.addLayout(kpis)

        self.sites_chart_slot = ChartSlot("Топ сайтов", "минуты")
        layout.addWidget(self.sites_chart_slot)

        self.sites_tree = make_apps_tree(("Домен", "Время", "Доля"), num_cols=(1, 2))
        self.sites_tree.setMinimumHeight(260)
        layout.addWidget(self.sites_tree)
        return scroll

    def _make_heatmap_page(self):
        scroll, layout = self._make_scroll_page()
        row = QHBoxLayout()
        lbl = QLabel("Период анализа")
        lbl.setObjectName("muted")
        self.heat_period = QComboBox()
        self.heat_period.setMinimumWidth(140)
        for text, days in (("7 дней", 7), ("14 дней", 14), ("30 дней", 30)):
            self.heat_period.addItem(text, days)
        self.heat_period.currentIndexChanged.connect(self._on_heat_period)
        row.addWidget(lbl)
        row.addWidget(self.heat_period)
        row.addStretch(1)
        layout.addLayout(row)

        self.heatmap = HeatmapWidget(self.theme)
        self.heatmap.setMinimumHeight(340)
        layout.addWidget(self.heatmap)

        note = QLabel(
            "Показано экранное время (без блокировки экрана) по дням недели и часам суток. "
            "Наведите курсор на клетку, чтобы увидеть точную длительность."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        return scroll

    def _make_timeline_page(self):
        scroll, layout = self._make_scroll_page()
        self.timeline_caption = QLabel("")
        self.timeline_caption.setObjectName("muted")
        layout.addWidget(self.timeline_caption)
        self.timeline_tree = make_apps_tree(
            ("Начало", "Длительность", "Приложение", "Категория", "Окно / состояние"),
            stretch_col=4,
            num_cols=(0, 1),
        )
        self.timeline_tree.setMinimumHeight(520)
        layout.addWidget(self.timeline_tree)
        return scroll

    def _make_balance_page(self):
        scroll, layout = self._make_scroll_page()

        top = QHBoxLayout()
        top.setSpacing(14)

        # Цифровой баланс
        balance_box = QFrame()
        balance_box.setObjectName("card")
        bl = QVBoxLayout(balance_box)
        bl.setContentsMargins(20, 18, 20, 18)
        bl.setSpacing(12)

        bl_head = QLabel("Цифровой баланс за 7 дней")
        bl_head.setObjectName("sectionTitle")
        bl.addWidget(bl_head)

        score_row = QHBoxLayout()
        self.score_value = QLabel("—")
        self.score_value.setObjectName("kpiValue")
        score_caption = QLabel("из 100 баллов")
        score_caption.setObjectName("muted")
        score_row.addWidget(self.score_value)
        score_row.addWidget(score_caption)
        score_row.addStretch(1)
        bl.addLayout(score_row)

        self.score_bar = QProgressBar()
        self.score_bar.setRange(0, 100)
        self.score_bar.setTextVisible(False)
        self.score_bar.setFixedHeight(9)
        bl.addWidget(self.score_bar)

        self.balance_notes = QLabel()
        self.balance_notes.setWordWrap(True)
        self.balance_notes.setObjectName("muted")
        bl.addWidget(self.balance_notes)

        metrics = QGridLayout()
        metrics.setHorizontalSpacing(12)
        metrics.setVerticalSpacing(10)
        self.wb_late = KpiCard("Поздний экран (22–06)", "#E05A4F", compact=True)
        self.wb_focus = KpiCard("Макс. фокус-блок", "#6D54E8", compact=True)
        self.wb_breaks = KpiCard("Перерывы ≥ 5 мин", "#17A892", compact=True)
        self.wb_frag = KpiCard("Переключений в час", "#E69725", compact=True)
        metrics.addWidget(self.wb_late, 0, 0)
        metrics.addWidget(self.wb_focus, 0, 1)
        metrics.addWidget(self.wb_breaks, 1, 0)
        metrics.addWidget(self.wb_frag, 1, 1)
        bl.addLayout(metrics)
        top.addWidget(balance_box, 1)

        # Устройство
        device_box = QFrame()
        device_box.setObjectName("card")
        dl = QVBoxLayout(device_box)
        dl.setContentsMargins(20, 18, 20, 18)
        dl.setSpacing(12)
        dev_head = QHBoxLayout()
        dlbl = QLabel("Устройство сейчас")
        dlbl.setObjectName("sectionTitle")
        refresh_dev = QPushButton("Обновить")
        refresh_dev.setObjectName("ghostButton")
        refresh_dev.setFixedHeight(30)
        refresh_dev.clicked.connect(self._refresh_balance)
        dev_head.addWidget(dlbl)
        dev_head.addStretch(1)
        dev_head.addWidget(refresh_dev)
        dl.addLayout(dev_head)

        self.device_info = QLabel("—")
        self.device_info.setWordWrap(True)
        self.device_info.setTextFormat(Qt.TextFormat.PlainText)
        self.device_info.setStyleSheet(f"color: {self.theme['text']}; font-size: 13px;")
        dl.addWidget(self.device_info)

        procs_lbl = QLabel("Топ процессов по памяти")
        procs_lbl.setObjectName("muted")
        dl.addWidget(procs_lbl)

        self.procs_tree = make_apps_tree(("Процесс", "PID", "CPU %", "МиБ"), stretch_col=0, num_cols=(1, 2, 3))
        self.procs_tree.setMinimumHeight(260)
        dl.addWidget(self.procs_tree, 1)
        top.addWidget(device_box, 1)

        layout.addLayout(top)
        layout.addStretch(1)
        return scroll

    def _make_settings_page(self):
        scroll, layout = self._make_scroll_page()
        card = QFrame()
        card.setObjectName("card")
        form = QFormLayout(card)
        form.setContentsMargins(20, 18, 20, 20)
        form.setSpacing(14)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        self.set_interval = QDoubleSpinBox()
        self.set_interval.setRange(0.5, 30.0)
        self.set_interval.setSingleStep(0.5)
        self.set_interval.setDecimals(1)
        self.set_interval.setMinimumWidth(180)
        form.addRow("Интервал резервного опроса, с", self.set_interval)

        self.set_idle = QSpinBox()
        self.set_idle.setRange(10, 3600)
        self.set_idle.setMinimumWidth(180)
        self.set_idle.setToolTip(
            "Секунд без клавиатуры и мыши до статуса «простой». На Wayland работает через "
            "push-события ext_idle_notifier_v1 с учётом ингибиторов (видео, презентации)."
        )
        form.addRow("Порог простоя (без ввода), с", self.set_idle)

        self.set_goal = QDoubleSpinBox()
        self.set_goal.setRange(0.5, 24.0)
        self.set_goal.setSingleStep(0.5)
        self.set_goal.setMinimumWidth(180)
        form.addRow("Дневная цель, ч", self.set_goal)

        self.set_titles = QCheckBox("Сохранять заголовки окон в таймлайне")
        form.addRow(self.set_titles)

        self.set_autostart = QCheckBox("Запускать при входе в систему (в трей)")
        self.set_autostart.setToolTip(
            "Создаёт запись в ~/.config/autostart/screenhelper.desktop: при входе в "
            "систему приложение запустится в трее (без всплывающего окна)."
        )
        form.addRow(self.set_autostart)

        self.set_ignored = QLineEdit()
        self.set_ignored.setPlaceholderText("через запятую, например: keepassxc, 1password")
        form.addRow("Игнорируемые приложения", self.set_ignored)

        self.set_categories = QPlainTextEdit()
        self.set_categories.setFixedHeight(120)
        self.set_categories.setPlaceholderText("app_id=Категория (по одной на строку)")
        form.addRow("Категории вручную", self.set_categories)

        save_row = QHBoxLayout()
        save_btn = QPushButton("Сохранить настройки")
        save_btn.setObjectName("primaryButton")
        save_btn.setFixedHeight(36)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save_settings)
        self.save_hint = QLabel("")
        self.save_hint.setObjectName("statusOk")
        self.save_hint.setWordWrap(True)
        save_row.addWidget(save_btn)
        save_row.addWidget(self.save_hint)
        save_row.addStretch(1)
        form.addRow("", save_row)
        layout.addWidget(card)

        info = QFrame()
        info.setObjectName("card")
        il = QVBoxLayout(info)
        il.setContentsMargins(20, 18, 20, 18)
        il.setSpacing(10)
        il_head = QLabel("Состояние системы сбора")
        il_head.setObjectName("sectionTitle")
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        il.addWidget(il_head)
        il.addWidget(self.status_label)
        cfg_note = QLabel(
            f"Конфигурация: {CONFIG_DIR}\n"
            "Все данные хранятся только локально, без сети и телеметрии."
        )
        cfg_note.setObjectName("muted")
        cfg_note.setWordWrap(True)
        il.addWidget(cfg_note)
        layout.addWidget(info)
        layout.addStretch(1)
        return scroll

    def _build_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = None
            return
        self.tray = QSystemTrayIcon(make_tray_icon(self.store.paused(), self.theme["dark"]), self)
        menu = QMenu()
        show = QAction("Открыть ScreenHelper", self)
        show.triggered.connect(self._show_window)
        self.tray_pause = QAction("Пауза сбора", self)
        self.tray_pause.triggered.connect(self._toggle_pause)
        quit_action = QAction("Выйти из интерфейса", self)
        quit_action.setToolTip("Окно закроется; фоновый сбор через systemd продолжится")
        quit_action.triggered.connect(self._quit_app)
        menu.addAction(show)
        menu.addSeparator()
        menu.addAction(self.tray_pause)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _apply_style(self):
        t = self.theme
        self.setStyleSheet(f"""
            QWidget#root, QWidget#pageInner, QScrollArea#pageScroll {{
                background: {t['window']};
                border: none;
            }}
            QFrame#sidebarBox {{
                background: {t['sidebar']};
                border-right: 1px solid {t['border']};
            }}
            QFrame#brandBox {{
                border-bottom: 1px solid {t['border']};
                background: transparent;
            }}
            #brandTitle {{ font-size: 15px; font-weight: 700; color: {t['text']}; }}
            QListWidget#sidebar {{
                background: {t['sidebar']};
                border: none;
                color: {t['muted']};
                font-size: 13px;
                padding-top: 8px;
                outline: 0;
            }}
            QListWidget#sidebar::item {{
                height: 42px;
                padding-left: 16px;
                margin: 0;
                border-left: 3px solid transparent;
                color: {t['muted']};
            }}
            QListWidget#sidebar::item:hover {{
                background: {t['sidebar_hover']};
                color: {t['text']};
            }}
            QListWidget#sidebar::item:selected {{
                background: {t['sidebar_selected']};
                color: {t['accent']};
                font-weight: 600;
                border-left: 3px solid {t['accent']};
            }}
            QFrame#sideFooter {{
                background: {t['sidebar']};
                border-top: 1px solid {t['border']};
            }}
            #statusOk {{ color: {t['success']}; font-size: 11px; font-weight: 600; }}
            #sideTodayValue {{ font-size: 20px; font-weight: 700; color: {t['text']}; }}

            QFrame#header {{
                background: {t['surface']};
                border-bottom: 1px solid {t['border']};
            }}
            #pageTitle {{ font-size: 20px; font-weight: 700; color: {t['text']}; }}

            QLabel {{ color: {t['text']}; background: transparent; }}
            #muted {{ color: {t['muted']}; font-size: 12px; }}
            #sectionTitle {{ font-size: 14px; font-weight: 600; color: {t['text']}; }}

            QFrame#card {{
                background: {t['surface']};
                border: 1px solid {t['border']};
                border-radius: 12px;
            }}
            #kpiValue {{ font-size: 25px; font-weight: 700; color: {t['text']}; }}
            #kpiSmallValue {{ font-size: 18px; font-weight: 700; color: {t['text']}; }}
            #kpiTitle {{ font-size: 12px; color: {t['muted']}; }}

            QFrame#infoBanner {{
                background: {t['accent_soft']};
                border: 1px solid {t['border']};
                border-radius: 10px;
            }}
            QFrame#infoBanner QLabel {{ color: {t['muted']}; font-size: 12px; }}

            QPushButton {{
                background: {t['surface_alt']};
                color: {t['text']};
                border: 1px solid {t['border']};
                border-radius: 8px;
                padding: 5px 14px;
                font-size: 12px;
            }}
            QPushButton:hover {{ background: {t['accent_soft']}; border-color: {t['accent']}; }}
            QPushButton:pressed {{ background: {t['accent_soft']}; }}
            QPushButton#primaryButton {{
                background: {t['accent']};
                color: #FFFFFF;
                border: 1px solid {t['accent']};
                font-weight: 600;
                padding: 6px 18px;
            }}
            QPushButton#primaryButton:hover {{ background: {t['accent_hover']}; }}
            QPushButton#ghostButton {{
                background: transparent;
                padding: 4px 10px;
            }}

            QTreeWidget {{
                background: {t['surface']};
                alternate-background-color: {t['surface_alt']};
                border: 1px solid {t['border']};
                border-radius: 10px;
                color: {t['text']};
                gridline-color: transparent;
                font-size: 12px;
                outline: 0;
                padding: 2px;
            }}
            QTreeWidget::item {{
                height: 32px;
                border: none;
                padding: 2px 4px;
            }}
            QTreeWidget::item:hover {{
                background: {t['sidebar_hover']};
            }}
            QTreeWidget::item:selected {{
                background: {t['sidebar_selected']};
                color: {t['text']};
            }}
            QHeaderView::section {{
                background: {t['surface']};
                color: {t['muted']};
                border: none;
                border-bottom: 1px solid {t['border']};
                padding: 9px 6px;
                font-weight: 600;
                font-size: 12px;
            }}

            QLineEdit, QPlainTextEdit, QDoubleSpinBox, QSpinBox, QComboBox {{
                background: {t['input_bg']};
                color: {t['text']};
                border: 1px solid {t['border']};
                border-radius: 7px;
                padding: 6px 9px;
                selection-background-color: {t['accent']};
            }}
            QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
                border-color: {t['accent']};
            }}
            QComboBox::drop-down {{ border: none; width: 24px; }}
            QComboBox QAbstractItemView {{
                background: {t['surface']};
                color: {t['text']};
                border: 1px solid {t['border']};
                selection-background-color: {t['accent']};
                selection-color: #FFFFFF;
                outline: 0;
            }}
            QCheckBox {{ color: {t['text']}; spacing: 8px; }}

            QProgressBar {{
                background: {t['track']};
                border: none;
                border-radius: 5px;
            }}
            QProgressBar::chunk {{
                background: {t['accent']};
                border-radius: 5px;
            }}

            QScrollBar:vertical {{
                background: transparent;
                width: 10px;
                margin: 4px 2px 4px 0;
            }}
            QScrollBar::handle:vertical {{
                background: {t['border']};
                min-height: 32px;
                border-radius: 4px;
            }}
            QScrollBar::handle:vertical:hover {{ background: {t['muted']}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar:horizontal {{
                background: transparent;
                height: 10px;
                margin: 0 2px 2px 2px;
            }}
            QScrollBar::handle:horizontal {{
                background: {t['border']};
                min-width: 32px;
                border-radius: 4px;
            }}
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

            QMenu {{
                background: {t['surface']};
                color: {t['text']};
                border: 1px solid {t['border']};
                padding: 5px;
            }}
            QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
            QMenu::item:selected {{ background: {t['sidebar_selected']}; }}
            QMenu::separator {{ height: 1px; background: {t['border']}; margin: 4px 8px; }}

            QToolTip {{
                background-color: {t['surface']};
                color: {t['text']};
                border: 1px solid {t['border']};
                border-radius: 6px;
                padding: 5px 8px;
                font-size: 12px;
            }}
        """)

    def on_palette_changed(self, *_args):
        """Живое переключение оформления при смене светлой/тёмной темы Plasma."""
        if getattr(self, "_theme_guard", False):
            return
        app = QApplication.instance()
        if app is None:
            return
        dark = app.palette().color(QPalette.ColorRole.Window).lightness() < 128
        if dark == self.theme["dark"]:
            return
        self._theme_guard = True
        try:
            self.theme = build_theme(dark)
            self.cpal = chart_palette(self.theme)
            apply_app_palette(app, self.theme)
            self.heatmap.theme = self.theme
            self.heatmap._apply_legend()
            for i, (kind, _label) in enumerate(NAV_LABELS):
                item = self.nav.item(i)
                if item is not None:
                    item.setIcon(nav_icon(kind, self.theme["muted"], self.theme["accent"]))
            self.device_info.setStyleSheet(f"color: {self.theme['text']}; font-size: 13px;")
            self._apply_style()
            if self.tray:
                self.tray.setIcon(make_tray_icon(self.store.paused(), dark))
            self.refresh()
        finally:
            self._theme_guard = False

    # ---------- события и состояние ----------

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, "stack"):
            self.refresh()

    def _quit_app(self):
        if self.tray:
            self.tray.hide()
        self.store.close()
        QApplication.quit()

    def _on_tab_changed(self, index: int):
        if index < 0:
            return
        self.active_tab = index
        self.stack.setCurrentIndex(index)
        nav_visible = index in DATE_TABS
        for widget in (self.prev_btn, self.next_btn, self.today_btn):
            widget.setVisible(nav_visible)
        self.refresh()

    def _on_timer(self):
        if self.isVisible() and self.active_tab != TAB_SETTINGS:
            self.refresh()
        else:
            self._refresh_summary_widgets()

    def _on_heat_period(self):
        self.heatmap_days = int(self.heat_period.currentData())
        self.refresh()

    def _shift_date(self, delta: int):
        if self.active_tab == TAB_WEEK:
            self.week_offset += delta
        else:
            self.day += timedelta(days=delta)
        self.refresh()

    def _reset_date(self):
        self.day = datetime.now().date()
        self.week_offset = 0
        self.refresh()

    def _toggle_pause(self):
        self.store.set_paused(not self.store.paused())
        self.apply_pause_label()
        if self.tray:
            self.tray.setIcon(make_tray_icon(self.store.paused(), self.theme["dark"]))
        self._update_side_status()

    def apply_pause_label(self):
        paused = self.store.paused()
        self.pause_btn.setText("▶  Продолжить сбор" if paused else "⏸  Пауза")
        self.pause_btn.setToolTip("Временно остановить запись статистики" if not paused else "Возобновить запись")
        if hasattr(self, "tray_pause"):
            self.tray_pause.setText("Возобновить сбор" if paused else "Пауза сбора")

    def _load_settings_form(self):
        cfg = load_config()
        self.set_interval.setValue(float(cfg["interval"]))
        self.set_idle.setValue(int(cfg["idle_timeout"]))
        self.set_goal.setValue(float(cfg["daily_goal_hours"]))
        self.set_titles.setChecked(bool(cfg["capture_titles"]))
        self.set_autostart.setChecked(_autostart.is_enabled())
        self.set_ignored.setText(", ".join(cfg.get("ignored_apps") or []))
        self.set_categories.setPlainText(
            "\n".join(f"{k}={v}" for k, v in (cfg.get("category_overrides") or {}).items())
        )
        self.save_hint.setText("")

    def _save_settings(self):
        overrides = {}
        for line in self.set_categories.toPlainText().splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                key, value = key.strip(), value.strip()
                if key and value in CATEGORIES:
                    overrides[key] = value
        ignored = [x.strip() for x in self.set_ignored.text().split(",") if x.strip()]
        save_config({
            "interval": self.set_interval.value(),
            "idle_timeout": self.set_idle.value(),
            "daily_goal_hours": self.set_goal.value(),
            "capture_titles": self.set_titles.isChecked(),
            "ignored_apps": ignored,
            "category_overrides": overrides,
        })
        _autostart.set_enabled(self.set_autostart.isChecked())
        desktop_entry_info.cache_clear()
        app_icon.cache_clear()
        self.save_hint.setText("✓ Сохранено — демон подхватит автоматически")

    def _show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.refresh()

    def _handle_gui_message(self, socket: QLocalSocket):
        """Обрабатывает сообщение от второго экземпляра (симуляция show)."""
        try:
            socket.waitForReadyRead(300)
            data = socket.readAll()
            if data.size() > 0:
                msg = data.data().data().decode()
                if msg == "show":
                    self._show_window()
        finally:
            try:
                socket.disconnectFromServer()
            except Exception:
                pass

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible() and self.isActiveWindow():
                self.hide()
            elif self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self._show_window()

    def closeEvent(self, event):
        if self.tray and self.tray.isVisible():
            self.hide()
            event.ignore()
        else:
            self.store.close()
            event.accept()

    # ---------- обновление данных ----------

    def _refresh_summary_widgets(self):
        s = summarize(self.store.fetch_rows(*day_bounds()))
        paused = self.store.paused()
        if self.tray:
            state = " (пауза)" if paused else ""
            self.tray.setToolTip(
                f"ScreenHelper{state}\nСегодня на экране: {fmt_duration(s.screen)} · активно: {fmt_duration(s.active)}"
            )
        return s, paused

    def _update_side_status(self, paused: bool | None = None):
        if paused is None:
            paused = self.store.paused()
        self.side_status.setText("● Пауза сбора" if paused else "● Сбор активен")
        self.side_status.setStyleSheet(
            f"color: {'#E69725' if paused else self.theme['success']}; font-size: 11px; font-weight: 600;"
        )

    def refresh(self):
        tab = self.active_tab
        self.page_title.setText(PAGE_TITLES[tab])
        s_today, paused = self._refresh_summary_widgets()
        self._update_side_status(paused)
        self.side_today.setText(fmt_duration(s_today.screen, short=True))

        if tab == TAB_TODAY:
            self.date_label.setText(fmt_date(self.day))
            self._refresh_today(s_today if self.day == datetime.now().date() else None)
        elif tab == TAB_WEEK:
            self._refresh_week()
        elif tab == TAB_SITES:
            self.date_label.setText(fmt_date(self.day))
            self._refresh_sites()
        elif tab == TAB_HEATMAP:
            self.date_label.setText(f"последние {self.heatmap_days} дней")
            self._refresh_heatmap()
        elif tab == TAB_TIMELINE:
            self.date_label.setText(fmt_date(self.day))
            self._refresh_timeline()
        elif tab == TAB_BALANCE:
            self.date_label.setText("метрики и питание")
            self._refresh_balance()
        else:
            self.date_label.setText("параметры сбора и приватности")
            self._load_settings_form_if_clean()
            self._refresh_status()

    def _load_settings_form_if_clean(self):
        # Не затираем текст, который пользователь уже редактирует.
        if not self.set_ignored.hasFocus() and not self.set_categories.hasFocus():
            self._load_settings_form()

    def _fill_apps_tree(self, tree: QTreeWidget, apps, total: float):
        tree.setUpdatesEnabled(False)
        tree.clear()
        for app_id, name, category, sec in apps[:30]:
            if sec <= 0.5:
                continue
            item = QTreeWidgetItem([
                name, category, fmt_duration(sec),
                f"{sec / total * 100:.1f}%" if total else "0%",
            ])
            item.setIcon(0, app_icon("", app_id, name))
            item.setForeground(1, category_color(category, self.theme["dark"]))
            for col in (2, 3):
                item.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            tree.addTopLevelItem(item)
        tree.setUpdatesEnabled(True)

    def _refresh_today(self, precomputed=None):
        s = precomputed
        if s is None:
            start, end = day_bounds(datetime.combine(self.day, datetime.min.time()))
            s = summarize(self.store.fetch_rows(start, end))
        self.kpi_screen.set_value(fmt_duration(s.screen))
        self.kpi_active.set_value(fmt_duration(s.active))
        self.kpi_apps.set_value(str(len([a for a in s.by_app if a[3] > 0.5])))
        self.kpi_switches.set_value(str(s.switches))

        self.today_apps_slot.set_chart(top_apps_chart(s.by_app, self.today_apps_slot.placeholder, self.cpal))
        self.today_hours_slot.set_chart(hourly_chart(s.by_hour, self.today_hours_slot.placeholder, self.cpal))
        self.today_cats_slot.set_chart(category_donut(s.by_category, self.today_cats_slot.placeholder, self.cpal))
        self._fill_apps_tree(self.today_apps, s.by_app, s.screen)

    def _refresh_week(self):
        today = datetime.now().date()
        monday = today - timedelta(days=today.weekday()) + timedelta(days=self.week_offset * 7)
        sunday = monday + timedelta(days=6)
        start, end = week_bounds(datetime.combine(monday, datetime.min.time()))
        self.date_label.setText(f"{monday.day} {MONTHS[monday.month - 1]} — {sunday.day} {MONTHS[sunday.month - 1]} {sunday.year}")
        s = summarize(self.store.fetch_rows(start, end))
        self.week_total.set_value(fmt_duration(s.screen))
        self.week_avg.set_value(fmt_duration(s.screen / 7))
        best_day, best_sec = max(s.by_day.items(), key=lambda kv: kv[1]) if s.by_day else (None, 0.0)
        if best_day and best_sec > 0:
            d_obj = date.fromisoformat(best_day)
            self.week_best.set_value(f"{fmt_duration(best_sec, True)} · {WEEKDAYS[d_obj.weekday()]} {d_obj.day}")
        else:
            self.week_best.set_value("—")

        days = [(monday + timedelta(days=i)).isoformat() for i in range(7)]
        labels = [
            f"{WEEKDAYS[d.weekday()]} {d.day}"
            for d in (monday + timedelta(days=i) for i in range(7))
        ]
        self.week_days_slot.set_chart(
            weekly_chart(s.by_day, days, labels, self.week_days_slot.placeholder, self.cpal)
        )
        self.week_cats_slot.set_chart(
            category_donut(s.by_category, self.week_cats_slot.placeholder, self.cpal)
        )
        self._fill_apps_tree(self.week_apps, s.by_app, s.screen)

    def _refresh_sites(self):
        start, end = day_bounds(datetime.combine(self.day, datetime.min.time()))
        s = summarize(self.store.fetch_rows(start, end))
        domains = sorted(s.by_domain.items(), key=lambda kv: kv[1], reverse=True)
        total = sum(sec for _, sec in domains)
        self.sites_total.set_value(fmt_duration(total))
        self.sites_count.set_value(str(len(domains)))
        self.sites_top.set_value(domains[0][0] if domains else "—")
        items = [(d, d, "", sec) for d, sec in domains]
        self.sites_chart_slot.set_chart(
            top_apps_chart(items, self.sites_chart_slot.placeholder, self.cpal)
        )
        self.sites_hint_card.setVisible(len(domains) == 0)
        self.sites_tree.setUpdatesEnabled(False)
        self.sites_tree.clear()
        for domain, sec in domains[:60]:
            item = QTreeWidgetItem([
                domain, fmt_duration(sec), f"{sec / total * 100:.1f}%" if total else "0%"
            ])
            for col in (1, 2):
                item.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.sites_tree.addTopLevelItem(item)
        self.sites_tree.setUpdatesEnabled(True)

    def _refresh_heatmap(self):
        end = datetime.now().date() + timedelta(days=1)
        start = end - timedelta(days=self.heatmap_days)
        rows = self.store.fetch_rows(
            datetime.combine(start, datetime.min.time()).timestamp(),
            datetime.combine(end, datetime.min.time()).timestamp(),
        )
        matrix = [[0.0] * 24 for _ in range(7)]
        now_ts = datetime.now().timestamp()
        for r in rows:
            if r["state"] == "locked":
                continue
            start_ts = float(r["started_at"])
            end_ts = now_ts if r["open"] else min(float(r["ended_at"]), now_ts)
            for slice_dt, slice_dur in iter_hour_slices(start_ts, end_ts):
                matrix[slice_dt.weekday()][slice_dt.hour] += slice_dur
        self.heatmap.set_data(matrix)

    def _refresh_timeline(self):
        start, end = day_bounds(datetime.combine(self.day, datetime.min.time()))
        rows = self.store.fetch_rows(start, end, limit=500, desc=True)
        self.timeline_caption.setText(
            f"Последние интервалы за день (максимум 500, сверху — свежие) · записей: {len(rows)}"
        )
        now = datetime.now().timestamp()
        self.timeline_tree.setUpdatesEnabled(False)
        self.timeline_tree.clear()
        for r in rows:
            dur = max(0.0, now - r["started_at"]) if r["open"] else float(r["duration"])
            if dur < 0.5 and r["app_id"] != "__locked__":
                continue
            dt = datetime.fromtimestamp(r["started_at"]).strftime("%H:%M:%S")
            state = {"active": "", "idle": " · простой", "locked": " · экран заблокирован"}.get(r["state"], "")
            name = display_app_name(r["app_id"], r["app_name"])
            app_col = name + state
            title = r["window_title"] or ("Экран заблокирован" if r["state"] == "locked" else name)
            if r["domain"]:
                title = f"[{r['domain']}]  {title}"
            item = QTreeWidgetItem([
                dt, fmt_duration(dur, True), app_col, r["category"], title,
            ])
            item.setIcon(2, app_icon("", r["app_id"], r["app_name"]))
            item.setForeground(3, category_color(r["category"], self.theme["dark"]))
            for col in (0, 1):
                item.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.timeline_tree.addTopLevelItem(item)
        self.timeline_tree.setUpdatesEnabled(True)

    def _refresh_balance(self):
        end = datetime.now().date() + timedelta(days=1)
        start = end - timedelta(days=7)
        rows = self.store.fetch_rows(
            datetime.combine(start, datetime.min.time()).timestamp(),
            datetime.combine(end, datetime.min.time()).timestamp(),
        )
        w = compute_wellbeing(rows)
        self.score_value.setText(f"{w.score}")
        self.score_bar.setValue(w.score)
        chunk_color = self.theme["success"] if w.score >= 75 else ("#E69725" if w.score >= 50 else "#E05A4F")
        self.score_bar.setStyleSheet(
            f"QProgressBar {{ background: {self.theme['track']}; border: none; border-radius: 5px; }}"
            f"QProgressBar::chunk {{ background: {chunk_color}; border-radius: 5px; }}"
        )
        self.balance_notes.setText("\n".join("• " + note for note in w.notes))
        self.wb_late.set_value(fmt_duration(w.late_night))
        self.wb_focus.set_value(fmt_duration(w.longest_focus))
        self.wb_breaks.set_value(str(w.breaks))
        self.wb_frag.set_value(f"{w.switches_per_hour:.0f}")

        dev = device_snapshot()
        batt = f"{dev.battery_percent}% ({dev.battery_state})" if dev.battery_percent is not None else dev.battery_state
        profile_names = {"AC": "От сети", "BAT": "От батареи"}
        profile = profile_names.get(dev.power_profile, dev.power_profile or "—")
        self.device_info.setText(
            f"Процессор: {dev.cpu_percent:.1f} %    ОЗУ: {dev.ram_used_gb:.1f} из {dev.ram_total_gb:.1f} ГБ ({dev.ram_percent:.0f}%)\n"
            f"Средняя нагрузка (1/5/15 мин): {', '.join(f'{x:.2f}' for x in dev.load_avg)}\n"
            f"Питание: {batt}   Профиль: {profile}\n"
            f"Активный монитор: {dev.output_name or '—'}"
        )
        self.procs_tree.setUpdatesEnabled(False)
        self.procs_tree.clear()
        for name, pid, cpu, rss in dev.top_processes:
            item = QTreeWidgetItem([name[:34], str(pid), f"{cpu:.1f}", f"{rss:.0f}"])
            for col in (1, 2, 3):
                item.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.procs_tree.addTopLevelItem(item)
        self.procs_tree.setUpdatesEnabled(True)

    def _refresh_status(self):
        try:
            import dbus
            bus = dbus.SessionBus()
            daemon = bus.name_has_owner("org.screenhelper.Daemon")
            scripting = dbus.Interface(
                bus.get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting"
            )
            kwin_script = bool(scripting.isScriptLoaded("screenhelper"))
        except Exception:
            daemon, kwin_script = False, False
        nm_host = (Path.home() / ".mozilla/native-messaging-hosts/screenhelper.json").is_file()
        d_mark = "✓" if daemon else "✗"
        k_mark = "✓" if kwin_script else "—"
        f_mark = "✓" if nm_host else "—"
        self.status_label.setText(
            f"{d_mark} Фоновый демон: {'работает' if daemon else 'не запущен (systemctl --user start screenhelper-daemon)'}\n"
            f"{k_mark} KWin-скрипт: {'включён (push-режим, без опросов)' if kwin_script else 'не включён (резервный опрос)'}\n"
            f"{f_mark} Firefox Native Messaging: {'установлен' if nm_host else 'не установлен (нужен для вкладки «Сайты»)'}\n"
            f"Версия интерфейса: {__version__}"
        )


def main(argv=None) -> int:
    args = list(sys.argv if argv is None else argv)
    start_in_tray = "--tray" in args
    args = [a for a in args if a != "--tray"]
    app = QApplication(args)
    app.setApplicationName("ScreenHelper")
    app.setDesktopFileName("screenhelper")
    app.setOrganizationName("ScreenHelper")
    is_dark = app.palette().color(QPalette.ColorRole.Window).lightness() < 128
    apply_app_palette(app, build_theme(is_dark))
    if APP_SVG.is_file():
        app.setWindowIcon(QIcon(str(APP_SVG)))
    window = MainWindow()
    app.setQuitOnLastWindowClosed(window.tray is None)
    app.paletteChanged.connect(window.on_palette_changed)
    app.aboutToQuit.connect(window.store.close)
    if not (start_in_tray and window.tray is not None):
        window.show()

    # Защита от дублей через локальный IPC-сокет (один экземпляр GUI).
    server_name = f"screenhelper-gui-{os.getuid()}"
    socket = QLocalSocket()
    socket.connectToServer(server_name)
    if socket.waitForConnected(200):
        # Другой экземпляр уже работает: сообщаем ему, если нужен показ окна.
        if not start_in_tray:
            try:
                socket.write(b"show")
                socket.waitForBytesWritten(300)
            except Exception:
                pass
        socket.waitForDisconnected(300)
        return 0
    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    if server.listen(server_name):
        window._ipc_server = server

        def _on_first(s=None):
            if s is not None and isinstance(s, QLocalSocket):
                window._handle_gui_message(s)

        server.newConnection.connect(_on_first)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
