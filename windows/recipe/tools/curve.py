"""Расчёт рецептуры по тарировочной кривой (формула 15): блеск ↔ степень пигментирования.

Точки кривой читаются через :class:`recipe_model.ReceptureDataModel`, поэтому файл кривой может
быть и открытым, и зашифрованным (C-22). Ошибки — понятным текстом (C-13): нет кривой, мало точек,
нечисловой блеск у конкретных рецептур, деление на 0 в расчёте.
"""
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from typing import List, Optional, Tuple

import numpy as np
from matplotlib.ticker import FuncFormatter
from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt
from sqlitedict import SqliteDict

from calc import tools
from calc.numbers import to_decimal
from common import dialogs, paths, theme
from common.ui_elements import CustomListItem, MplCanvas
from recipe_model import ReceptureDataModel
from windows.recipe.ops import fmt, parse_number
from windows.recipe.tools.base import ToolDialog

MIN_POINTS = 5   # полином 4-й степени


def clear_layout(layout: QtWidgets.QLayout) -> None:
    """Удалить всё из layout, включая вложенные layout'ы."""
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())
            item.layout().deleteLater()


@dataclass
class CurveData:
    name: str
    points: List[Tuple[float, float]] = field(default_factory=list)   # (степень пигментирования, блеск)
    oil: Decimal = Decimal(0)            # маслоёмкость пигментной части кривой (самая частая)
    hiding_pigm: Decimal = Decimal(0)
    bad: List[str] = field(default_factory=list)   # рецептуры без числового блеска

    def check(self) -> None:
        """:raises ValueError: с объяснением, почему по кривой нельзя считать."""
        if len(self.points) < MIN_POINTS:
            text = (f"В кривой «{self.name}» {len(self.points)} точек с блеском, нужно не меньше {MIN_POINTS}.")
            if self.bad:
                text += "\nНет числового значения блеска у рецептур: " + ", ".join(f"«{n}»" for n in self.bad)
            raise ValueError(text)
        if self.oil <= 0:
            raise ValueError(f"У рецептур кривой «{self.name}» не рассчитана маслоёмкость — "
                             "откройте их и пересохраните.")


def load_curve(name: str) -> CurveData:
    """Точки тарировочной кривой из saves/Тарировочные_кривые/<name>."""
    data = CurveData(name)
    with SqliteDict(paths.curve_path(name)) as mydict:
        recipes = list(mydict.keys())
    oils, hidings = [], []
    for recipe in recipes:
        model = ReceptureDataModel(paths.CURVES_PROJECT, name, recipe)
        model.load_data()
        gloss_text = model.experiment_list[0][2] if model.experiment_list else ""
        try:
            gloss = parse_number(gloss_text)
        except ValueError:
            gloss = None
        if gloss is None:
            data.bad.append(recipe)
            continue
        data.points.append((float(to_decimal(model.degree_pigm)), float(gloss)))
        oils.append(to_decimal(model.oil))
        hidings.append(to_decimal(model.hiding_pigm))
    data.points.sort()
    if oils:
        data.oil = Counter(oils).most_common(1)[0][0]
        data.hiding_pigm = Counter(hidings).most_common(1)[0][0]
    return data


class CountReceptureConstant(ToolDialog):
    title = "Расчёт рецептуры по константе наполнения"

    def __init__(self, recipe_window):
        super().__init__(recipe_window, self.title)
        self.recepture = recipe_window
        self.curve: Optional[CurveData] = None
        self.tarir_maslo: Optional[Decimal] = None
        self.errors = dialogs.FieldErrors()

        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(16)

        left = QtWidgets.QVBoxLayout()
        label = QtWidgets.QLabel("Тарировочные кривые", self)
        theme.set_role(label, "heading")
        left.addWidget(label)
        self.list_curve = paths.list_curves()
        self.list_curve_ui = CustomListItem(self)
        self.list_curve_ui.set_list_elements(self.list_curve)
        self.list_curve_ui.clicked.connect(lambda index: self.select_curve(self.list_curve[index.row()]))
        self.list_curve_ui.setMinimumWidth(180)
        self.list_curve_ui.setWordWrap(True)
        self.list_curve_ui.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left.addWidget(self.list_curve_ui, 1)
        if not self.list_curve:
            empty = QtWidgets.QLabel("Кривых нет. Создайте их в проекте «Тарировочные кривые»: "
                                     "по рецептуре на точку, блеск — первый экспериментальный параметр.", self)
            empty.setWordWrap(True)
            theme.set_role(empty, "caption")
            left.addWidget(empty)
        root.addLayout(left, 2)

        self.center = QtWidgets.QVBoxLayout()
        self.inputs = QtWidgets.QFormLayout()
        self.center.addLayout(self.inputs)
        self.hint = QtWidgets.QLabel("Выберите кривую слева, затем щёлкните по графику в нужной "
                                     "степени пигментирования.", self)
        self.hint.setWordWrap(True)
        theme.set_role(self.hint, "caption")
        self.center.addWidget(self.hint)
        self.plot = MplCanvas(self)
        self.plot.setMinimumSize(320, 260)
        self.plot.mpl_connect('button_press_event', self.onclick)
        self.plot.axes.set(xlabel='Степень пигментирования', ylabel='Блеск, у.е.')
        self.center.addWidget(self.plot, 1)
        root.addLayout(self.center, 5)

        right = QtWidgets.QVBoxLayout()
        label = QtWidgets.QLabel("Результат", self)
        theme.set_role(label, "heading")
        right.addWidget(label)
        self.result_area = QtWidgets.QScrollArea(self)
        self.result_area.setWidgetResizable(True)
        self.result_area.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.result_w = QtWidgets.QWidget()
        theme.set_role(self.result_w, "page")
        self.verticalLayout_3 = QtWidgets.QVBoxLayout(self.result_w)
        self.result_empty = QtWidgets.QLabel("Здесь появится рецептура на 100 г.", self.result_w)
        self.result_empty.setWordWrap(True)
        theme.set_role(self.result_empty, "caption")
        self.verticalLayout_3.addWidget(self.result_empty)
        self.verticalLayout_3.addStretch(1)
        self.result_area.setWidget(self.result_w)
        self.result_area.setMinimumWidth(260)
        right.addWidget(self.result_area, 1)
        root.addLayout(right, 3)
        self.fit_to_screen(1180, 600)

    # Совместимость
    def drow_graf(self, name_curve):
        self.select_curve(name_curve)

    def select_curve(self, name: str):
        try:
            curve = load_curve(name)
            curve.check()
        except Exception as e:   # noqa: BLE001 — показать пользователю любую причину
            self.curve = None
            self.tarir_maslo = None
            self.plot.axes.clear()
            self.plot.draw()
            dialogs.warning(self, "По этой кривой нельзя считать.", informative=str(e))
            return
        self.curve = curve
        self.tarir_maslo = curve.oil
        self.tarir_hiding_pigm = curve.hiding_pigm
        degrees, gloss = zip(*curve.points)
        ax = self.plot.axes
        ax.clear()
        ax.plot(degrees, gloss, 'o', label=name)
        try:
            popt = self.plot.curve_fit(self.plot.exponenta, degrees, gloss)
            xs = np.linspace(min(degrees), max(degrees), 100)
            ax.plot(xs, self.plot.exponenta(xs, *popt), '-', label="аппроксимация")
        except Exception:   # noqa: BLE001 — без аппроксимации график всё равно полезен
            pass
        ax.set(xlabel='Степень пигментирования', ylabel='Блеск, у.е.')
        comma = FuncFormatter(lambda x, _pos: f"{x:g}".replace(".", ","))
        ax.xaxis.set_major_formatter(comma)
        ax.yaxis.set_major_formatter(comma)
        ax.legend(loc='best', frameon=False, fontsize="small")
        ax.grid(linestyle='--')
        self.plot.draw()
        self.hint.setText(f"Кривая «{name}»: {len(curve.points)} точек, маслоёмкость "
                          f"{fmt(curve.oil)} г/100 г. Щёлкните по графику, чтобы выбрать степень пигментирования.")

    @staticmethod
    def selected_degree(event) -> Decimal:
        """Степень пигментирования в точке клика на тарировочной кривой."""
        return Decimal(float(event.xdata)).quantize(Decimal("1.00"), "ROUND_HALF_EVEN")

    def compute(self, degree: Decimal) -> Optional[tools.CurveRecipe]:
        data = self.recepture.recepture_data
        return tools.curve_recipe(data.components, data.suhoi, data.oil, degree, self.tarir_maslo)

    def onclick(self, event):
        if self.curve is None:
            dialogs.info(self, "Сначала выберите тарировочную кривую в списке слева.")
            return
        if event.xdata is None:
            return
        self.recepture.recalculate(quiet=True)
        degree = self.selected_degree(event)
        self.errors.clear()
        try:
            result = self.compute(degree)
        except (ValueError, ArithmeticError) as e:
            text = str(e) if isinstance(e, ValueError) else "Деление на ноль: проверьте данные компонентов."
            dialogs.warning(self, "Рецептуру по кривой не рассчитать.", informative=text)
            return
        if result is None:
            return
        self.show_result(degree, result)

    def show_result(self, degree, result: tools.CurveRecipe):
        clear_layout(self.verticalLayout_3)
        title = QtWidgets.QLabel(f"Степень пигментирования: {fmt(degree)}", self.result_w)
        theme.set_role(title, "label")
        self.verticalLayout_3.addWidget(title)
        self.add_result_lines(result.lines)
        negative = [line.name for line in result.lines if line.mass < 0]
        if negative:
            warn = QtWidgets.QLabel("Отрицательная масса у: " + ", ".join(f"«{n}»" for n in negative)
                                    + ". При этих требованиях и выбранной точке кривой рецептура невозможна — "
                                      "выберите другую точку или измените требования.", self.result_w)
            warn.setWordWrap(True)
            theme.set_props(warn, role="banner", tone="danger")
            self.verticalLayout_3.addWidget(warn)
        if result.binder_additions:
            label = QtWidgets.QLabel("К готовому образцу исходной рецептуры можно добавить:", self.result_w)
            label.setWordWrap(True)
            theme.set_role(label, "label")
            self.verticalLayout_3.addWidget(label)
            self.add_result_lines(result.binder_additions)
        self.verticalLayout_3.addStretch(1)

    def add_result_lines(self, lines):
        grid = QtWidgets.QFormLayout()
        for line in lines:
            value = QtWidgets.QLineEdit(fmt(line.mass), self.result_w)
            value.setReadOnly(True)
            value.setFixedWidth(90)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            name = QtWidgets.QLabel(line.name, self.result_w)
            name.setWordWrap(True)
            grid.addRow(name, value)
        self.verticalLayout_3.addLayout(grid)
