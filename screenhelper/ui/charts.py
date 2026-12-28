"""Построение лёгких графиков QtCharts без анимаций, под светлую и тёмную тему."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCharts import (
    QAbstractBarSeries,
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QChart,
    QChartView,
    QHorizontalBarSeries,
    QLegend,
    QPieSeries,
    QValueAxis,
)
from PySide6.QtCore import QMargins, QPoint, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QLabel, QToolTip

from ..config import CATEGORIES
from ..format import fmt_duration

CATEGORY_COLORS = {
    "Работа": "#2F7DE1",
    "Разработка": "#6D54E8",
    "Браузер": "#E69725",
    "Общение": "#17A892",
    "Медиа": "#D9589E",
    "Игры": "#E05A4F",
    "Система": "#7C8A9E",
    "Прочее": "#64748B",
}


@dataclass(frozen=True)
class ChartPalette:
    accent: str
    text: str
    muted: str
    grid: str


def _view(chart: QChart, placeholder: QLabel) -> QChartView | QLabel:
    if not chart.series():
        return placeholder
    view = QChartView(chart)
    view.setRenderHint(QPainter.RenderHint.Antialiasing)
    view.setFrameShape(QFrame.Shape.NoFrame)
    view.setBackgroundBrush(Qt.BrushStyle.NoBrush)
    view.setStyleSheet("background: transparent; border: none;")
    view.setMinimumHeight(200)
    return view


def _base_chart() -> QChart:
    chart = QChart()
    chart.setAnimationOptions(QChart.AnimationOption.NoAnimation)
    chart.setBackgroundVisible(False)
    chart.setPlotAreaBackgroundVisible(False)
    chart.setMargins(QMargins(6, 4, 10, 4))
    chart.legend().setVisible(False)
    return chart


def _style_value_axis(axis: QValueAxis, pal: ChartPalette, title: str = "", decimals: int = 0) -> None:
    axis.setMin(0)
    axis.setTickCount(5)
    axis.setLabelFormat(f"%.{decimals}f")
    axis.setLabelsColor(QColor(pal.muted))
    axis.setLinePen(QPen(Qt.GlobalColor.transparent))
    axis.setGridLinePen(QPen(QColor(pal.grid), 1))
    axis.setGridLineVisible(True)
    font = QFont()
    font.setPointSize(9)
    axis.setLabelsFont(font)
    if title:
        axis.setTitleText(title)
        axis.setTitleBrush(QColor(pal.muted))
        axis.setTitleFont(font)


def _style_category_axis(axis: QBarCategoryAxis, pal: ChartPalette) -> None:
    axis.setLabelsColor(QColor(pal.text))
    axis.setLinePen(QPen(QColor(pal.grid), 1))
    axis.setGridLineVisible(False)
    font = QFont()
    font.setPointSize(9)
    axis.setLabelsFont(font)


def short_name(name: str, limit: int = 20) -> str:
    return name if len(name) <= limit else name[: limit - 1] + "…"


def top_apps_chart(
    apps: list[tuple[str, str, str, float]],
    placeholder: QLabel,
    pal: ChartPalette,
    limit: int = 8,
) -> QChartView | QLabel:
    items = [(name, sec) for _, name, _, sec in apps[:limit] if sec > 0]
    if not items:
        return placeholder
    chart = _base_chart()
    series = QHorizontalBarSeries()
    series.setBarWidth(0.62)
    barset = QBarSet("Минуты")
    barset.setColor(QColor(pal.accent))
    barset.setBorderColor(Qt.GlobalColor.transparent)
    for _, sec in reversed(items):
        barset.append(round(sec / 60.0, 1))
    series.append(barset)
    chart.addSeries(series)

    axis_y = QBarCategoryAxis()
    axis_y.append([short_name(name) for name, _ in reversed(items)])
    _style_category_axis(axis_y, pal)
    chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(axis_y)

    axis_x = QValueAxis()
    _style_value_axis(axis_x, pal, "мин")
    axis_x.setMax(max(sec for _, sec in items) / 60.0 * 1.12 + 1)
    chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
    series.attachAxis(axis_x)
    return _view(chart, placeholder)


def hourly_chart(
    hours: list[float],
    placeholder: QLabel,
    pal: ChartPalette,
) -> QChartView | QLabel:
    if not any(sec > 0 for sec in hours):
        return placeholder
    chart = _base_chart()
    series = QBarSeries()
    series.setBarWidth(0.62)
    barset = QBarSet("Минуты")
    barset.setColor(QColor(pal.accent))
    barset.setBorderColor(Qt.GlobalColor.transparent)
    for sec in hours:
        barset.append(round(sec / 60.0, 1))
    series.append(barset)
    chart.addSeries(series)

    axis_x = QBarCategoryAxis()
    axis_x.append([f"{h:02d}" if h % 4 == 0 else "" for h in range(24)])
    _style_category_axis(axis_x, pal)
    chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
    series.attachAxis(axis_x)

    axis_y = QValueAxis()
    _style_value_axis(axis_y, pal, "мин")
    chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(axis_y)
    return _view(chart, placeholder)


def category_donut(
    by_category: dict[str, float],
    placeholder: QLabel,
    pal: ChartPalette,
) -> QChartView | QLabel:
    total = sum(by_category.values())
    if total <= 0:
        return placeholder
    chart = _base_chart()
    series = QPieSeries()
    series.setHoleSize(0.52)
    series.setPieSize(0.95)
    for category in CATEGORIES:
        sec = by_category.get(category, 0.0)
        if sec <= 0:
            continue
        pct = sec / total * 100
        sl = series.append(f"{category}   {pct:.0f}%", sec)
        sl.setColor(QColor(CATEGORY_COLORS.get(category, "#64748B")))
        sl.setBorderColor(Qt.GlobalColor.transparent)
        sl.setLabelVisible(False)
        tip = f"{category}: {fmt_duration(sec)} ({pct:.1f}%)"
        sl.hovered.connect(
            lambda state, text=tip: QToolTip.showText(QCursor.pos(), text) if state else QToolTip.hideText()
        )
    chart.addSeries(series)

    legend = chart.legend()
    legend.setVisible(True)
    legend.setAlignment(Qt.AlignmentFlag.AlignRight)
    legend.setLabelColor(QColor(pal.text))
    legend.setBorderColor(Qt.GlobalColor.transparent)
    legend.setMarkerShape(QLegend.MarkerShape.MarkerShapeCircle)
    font = QFont()
    font.setPointSize(9)
    legend.setFont(font)
    return _view(chart, placeholder)


def weekly_chart(
    by_day: dict[str, float],
    days: list[str],
    day_labels: list[str],
    placeholder: QLabel,
    pal: ChartPalette,
) -> QChartView | QLabel:
    values = [by_day.get(d, 0.0) / 3600.0 for d in days]
    if not any(v > 0 for v in values):
        return placeholder
    chart = _base_chart()
    series = QBarSeries()
    series.setBarWidth(0.54)
    barset = QBarSet("Часы")
    barset.setColor(QColor(pal.accent))
    barset.setBorderColor(Qt.GlobalColor.transparent)
    for v in values:
        barset.append(round(v, 2))
    barset.setLabelColor(QColor(pal.text))
    lbl_font = QFont()
    lbl_font.setPointSize(9)
    lbl_font.setWeight(QFont.Weight.DemiBold)
    barset.setLabelFont(lbl_font)
    series.append(barset)
    series.setLabelsVisible(True)
    series.setLabelsFormat("%.1f")
    series.setLabelsPosition(QAbstractBarSeries.LabelsPosition.LabelsOutsideEnd)
    chart.addSeries(series)

    axis_x = QBarCategoryAxis()
    axis_x.append(day_labels)
    _style_category_axis(axis_x, pal)
    chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
    series.attachAxis(axis_x)

    axis_y = QValueAxis()
    _style_value_axis(axis_y, pal, "ч", decimals=0)
    axis_y.setMax(max(values) * 1.22 + 0.5)
    chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(axis_y)
    return _view(chart, placeholder)
