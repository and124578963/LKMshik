"""График по итерации (бывший ``projects.DrawGraf``): X — характеристика или компонент, Y — измерение.

График перестраивается при выборе осей (кнопки «Построить/Очистить» не нужны), цвета — из темы
(``MplCanvas`` вызывает ``theme.apply_matplotlib_style/style_figure``), пустых осей нет: если точек
нет, вместо графика — сообщение, почему (U-24, C-26, C-29).
"""
from __future__ import annotations

import logging
from decimal import Decimal
from typing import List, Optional, Sequence, Tuple

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from calc.numbers import to_decimal
from common import theme
from common.ui_elements import MplCanvas, set_window_icon
from windows.projects import store
from windows.projects.widgets import label

_log = logging.getLogger(__name__)


def _number(value) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    text = str(value).replace(",", ".").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _components(model) -> List[Tuple[str, str]]:
    rows = list(model.component_list) + list(getattr(model, "component_list_2", []) or [])
    return [(str(r[0]).strip(), r[1]) for r in rows if isinstance(r, (list, tuple)) and len(r) >= 2
            and str(r[0]).strip()]


class ChartData:
    """Оси и точки графика без Qt (тестируется отдельно)."""

    def __init__(self, models: Sequence):
        self.models = list(models)
        self.params: List[str] = sorted(self.models[0].get_count_dict().keys()) if self.models else []
        components, experiments = set(), set()
        for model in self.models:
            components.update(name for name, _ in _components(model))
            experiments.update(str(row[0]).strip() for row in model.experiment_list if str(row[0]).strip())
        self.components = sorted(components)
        self.experiments = sorted(experiments)

    @property
    def x_items(self) -> List[str]:
        return self.params + self.components

    def x_value(self, model, axis: str):
        if axis in self.components:
            for name, mass in _components(model):
                if name == axis:
                    return _number(mass)
            return None
        value = model.get_count_dict().get(axis)
        return _number(value)

    @staticmethod
    def y_value(model, axis: str):
        for row in model.experiment_list:
            if str(row[0]).strip() == axis:
                return _number(row[2])
        return None

    def points(self, x_axis: str, y_axis: str) -> List[Tuple[float, float, str]]:
        result = []
        for model in self.models:
            x, y = self.x_value(model, x_axis), self.y_value(model, y_axis)
            if x is not None and y is not None:
                result.append((x, y, model.name))
        result.sort(key=lambda p: p[0])
        return result

    def best_pair(self) -> Tuple[Optional[str], Optional[str]]:
        """Первая пара осей, по которой есть точки хотя бы с двумя разными X (чтобы график не был пустым)."""
        for need_y in (2, 1):
            for y in self.experiments:
                for x in self.components + self.params:
                    points = self.points(x, y)
                    if len({p[0] for p in points}) >= 2 and len({p[1] for p in points}) >= need_y:
                        return x, y
        return (self.x_items[0] if self.x_items else None), (self.experiments[0] if self.experiments else None)


class IterationChart(QtWidgets.QDialog):
    """Немодальное окно графика с родителем (экран проекта)."""

    def __init__(self, models: Sequence, title: str = "", parent=None):
        super().__init__(parent)
        set_window_icon(self)
        self.setWindowTitle(f"График — {title}" if title else "График по итерации")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumSize(480, 400)
        self.resize(680, 540)
        self.data = ChartData(models)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        form = QtWidgets.QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.combo_y = QtWidgets.QComboBox(self)
        self.combo_y.addItems(self.data.experiments)
        self.combo_y.setAccessibleName("Ось Y — измеренная характеристика")
        self.combo_x = QtWidgets.QComboBox(self)
        self.combo_x.addItems(self.data.x_items)
        self.combo_x.setAccessibleName("Ось X — расчётная характеристика или компонент")
        for combo in (self.combo_x, self.combo_y):
            combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(16)
        form.addRow("Ось Y (измерение):", self.combo_y)
        form.addRow("Ось X:", self.combo_x)
        layout.addLayout(form)

        self.stack = QtWidgets.QStackedWidget(self)
        self.canvas = MplCanvas(self.stack)
        self.stack.addWidget(self.canvas)
        self.message = label("", self.stack, role="caption")
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.stack.addWidget(self.message)
        layout.addWidget(self.stack, 1)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close, self)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Close).setText("Закрыть")
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)

        x, y = self.data.best_pair()
        if x:
            self.combo_x.setCurrentText(x)
        if y:
            self.combo_y.setCurrentText(y)
        self.combo_x.currentTextChanged.connect(self.redraw)
        self.combo_y.currentTextChanged.connect(self.redraw)
        theme.manager().changed.connect(self._on_theme)
        self.redraw()

    def _show_message(self, text: str):
        self.message.setText(text)
        self.stack.setCurrentWidget(self.message)

    def _on_theme(self, *_):
        try:
            self.redraw()
        except RuntimeError:  # окно уже удалено
            pass

    def redraw(self):
        if not self.data.models:
            self._show_message("В итерации нет рецептур — строить нечего.")
            return
        if not self.data.experiments:
            self._show_message("В рецептурах итерации нет измеренных характеристик.\n"
                               "Заполните вкладку «Эксперимент» в рецептуре.")
            return
        x_axis, y_axis = self.combo_x.currentText(), self.combo_y.currentText()
        points = self.data.points(x_axis, y_axis)
        if not points:
            self._show_message(f"Нет числовых значений для пары\n«{x_axis}» — «{y_axis}».")
            return
        xs, ys, names = zip(*points)
        axes = self.canvas.axes
        axes.clear()
        theme.apply_matplotlib_style()
        line_color = theme.tokens()["accent"]
        axes.plot(xs, ys, marker="o", color=line_color, linewidth=1.75, markersize=5)
        labels: dict = {}
        for x, y, name in points:  # совпадающие точки — одной подписью
            labels.setdefault((x, y), []).append(name)
        for (x, y), names_at in labels.items():
            axes.annotate(", ".join(names_at), (x, y), textcoords="offset points", xytext=(4, 6), fontsize=8,
                          color=theme.tokens()["text2"])
        axes.set_xlabel(x_axis)
        axes.set_ylabel(y_axis)
        theme.style_figure(self.canvas.fig, axes)
        self.canvas.fig.tight_layout()
        self.canvas.draw_idle()
        self.stack.setCurrentWidget(self.canvas)
        _log.debug("График %s / %s: %d точек", x_axis, y_axis, len(points))

    def closeEvent(self, event):
        try:
            theme.manager().changed.disconnect(self._on_theme)
        except (RuntimeError, TypeError):
            pass
        super().closeEvent(event)


def open_chart(section, parent=None) -> Optional[IterationChart]:
    """Открыть график раздела итерации; при отсутствии рецептур — None (кнопка и так неактивна)."""
    models = section.models()
    chart = IterationChart(models, store.display_name(section.iteration), parent or section.window())
    chart.show()
    return chart
