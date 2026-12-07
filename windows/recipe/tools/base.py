"""Общая основа вспомогательных окон рецептуры (U-27, C-19).

* :class:`ToolDialog` — немодальный ``QDialog`` с родителем-окном рецептуры: держится над ним,
  закрывается вместе с ним, удаляется при закрытии.
* :class:`ComponentToolWindow` — «расчёт компонента»: слева компоненты рецептуры с флажками,
  справа форма, внизу «Сумма расчётов» (результаты складываются — это подписано), «Очистить»
  и «Добавить в рецептуру». Обязательные поля проверяются inline (``dialogs.set_field_error``).
"""
from decimal import Decimal
from typing import List, Optional

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from calc.components import Component
from common import dialogs, theme
from common.ui_elements import get_numeric_validator, set_window_icon
from windows.recipe.ops import fmt, fmt_mass, parse_number


class ToolDialog(QtWidgets.QDialog):
    def __init__(self, recipe_window, title: str):
        super().__init__(recipe_window)
        self.recipe_window = recipe_window
        self.setWindowTitle(title)
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        set_window_icon(self)
        theme.set_role(self, "window")

    def fit_to_screen(self, width: int, height: int) -> None:
        """Размер не больше доступной области экрана родителя, по центру родителя (U-01)."""
        screen = (self.parentWidget() or self).screen()
        area = screen.availableGeometry() if screen is not None else QtCore.QRect(0, 0, 1280, 640)
        self.resize(min(width, area.width() - 40), min(height, area.height() - 60))
        parent = self.parentWidget()
        center = parent.frameGeometry().center() if parent is not None else area.center()
        rect = self.frameGeometry()
        rect.moveCenter(center)
        rect.moveLeft(max(area.left(), min(rect.left(), area.right() - rect.width())))
        rect.moveTop(max(area.top(), min(rect.top(), area.bottom() - rect.height())))
        self.move(rect.topLeft())


def number_edit(parent, placeholder: str = "", width: int = 100, minus: bool = False) -> QtWidgets.QLineEdit:
    edit = QtWidgets.QLineEdit(parent)
    edit.setValidator(get_numeric_validator(minus=minus))
    edit.setFixedWidth(width)
    edit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    edit.setPlaceholderText(placeholder)
    return edit


def required_number(edit: QtWidgets.QLineEdit, errors: dialogs.FieldErrors, message: str,
                    positive: bool = True) -> Optional[Decimal]:
    """Число из поля или inline-ошибка (C-19)."""
    try:
        value = parse_number(edit.text())
    except ValueError:
        errors.add(edit, "Введите число")
        return None
    if value is None:
        errors.add(edit, message)
        return None
    if positive and value <= 0:
        errors.add(edit, "Значение должно быть больше 0")
        return None
    return value


class ComponentToolWindow(ToolDialog):
    """База окон «Расчёт функц. добавок», «Расчёт отвердителя», «Замена по маслоёмкости»."""
    list_title = "Компоненты рецептуры"
    show_dry_mass = True
    accumulate = True          # результаты складываются
    can_insert = True          # «Добавить в рецептуру»

    def __init__(self, recipe_window, title: str, components: List[Component]):
        super().__init__(recipe_window, title)
        self.list_components = components
        self.list_checkbox: List[QtWidgets.QCheckBox] = []
        self.result_value: Optional[Decimal] = None
        self.count_runs = 0
        self.errors = dialogs.FieldErrors()

        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(16)

        left = QtWidgets.QVBoxLayout()
        title_l = QtWidgets.QLabel(self.list_title, self)
        theme.set_role(title_l, "heading")
        left.addWidget(title_l)
        hint = QtWidgets.QLabel("Отметьте компоненты, которые учитывать в расчёте", self)
        theme.set_role(hint, "caption")
        hint.setWordWrap(True)
        left.addWidget(hint)
        self.table = QtWidgets.QTableWidget(self)
        columns = ["Компонент", "Масса, г"] + (["м.н.в., г"] if self.show_dry_mass else [])
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        for c in range(1, len(columns)):
            header.setSectionResizeMode(c, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table.setRowCount(len(components))
        for r, comp in enumerate(components):
            box = QtWidgets.QCheckBox(comp.name, self.table)
            box.user_data = comp
            box.setChecked(True)
            self.list_checkbox.append(box)
            self.table.setCellWidget(r, 0, box)
            for c, value in enumerate([comp.mass] + ([comp.dry_mass] if self.show_dry_mass else []), start=1):
                item = QtWidgets.QTableWidgetItem(fmt(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r, c, item)
        self.table.setMinimumWidth(300)
        left.addWidget(self.table, 1)
        if not components:
            empty = QtWidgets.QLabel(self.empty_text(), self)
            empty.setWordWrap(True)
            theme.set_tone(empty, "warning")
            left.addWidget(empty)
        root.addLayout(left, 1)

        right = QtWidgets.QVBoxLayout()
        right.setSpacing(8)
        self.form = QtWidgets.QFormLayout()
        self.form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        right.addLayout(self.form)
        self.build_form()

        buttons = QtWidgets.QHBoxLayout()
        self.count_btn = QtWidgets.QPushButton("Рассчитать", self)
        theme.set_variant(self.count_btn, "primary")
        self.count_btn.setDefault(True)
        self.count_btn.clicked.connect(self.count)
        buttons.addWidget(self.count_btn)
        buttons.addStretch(1)
        right.addLayout(buttons)

        result_box = QtWidgets.QGroupBox("Результат", self)
        rl = QtWidgets.QGridLayout(result_box)
        self.result_caption = QtWidgets.QLabel("Сумма расчётов, г:" if self.accumulate else "Масса, г:", result_box)
        rl.addWidget(self.result_caption, 0, 0)
        self.result_e = QtWidgets.QLineEdit(result_box)
        self.result_e.setReadOnly(True)
        self.result_e.setFixedWidth(110)
        self.result_e.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.result_e.setAccessibleName("Результат расчёта")
        rl.addWidget(self.result_e, 0, 1)
        self.clear_btn = QtWidgets.QPushButton("Очистить", result_box)
        self.clear_btn.clicked.connect(self.clear)
        rl.addWidget(self.clear_btn, 0, 2)
        self.insert_btn = QtWidgets.QPushButton("Добавить в рецептуру", result_box)
        self.insert_btn.setToolTip("Добавить строку с этим компонентом и рассчитанной массой")
        self.insert_btn.clicked.connect(self.insert_into_recipe)
        self.insert_btn.setVisible(self.can_insert)
        self.insert_btn.setEnabled(False)
        rl.addWidget(self.insert_btn, 0, 3)
        self.result_note = QtWidgets.QLabel(result_box)
        self.result_note.setWordWrap(True)
        theme.set_role(self.result_note, "caption")
        rl.addWidget(self.result_note, 1, 0, 1, 4)
        rl.setColumnStretch(4, 1)
        right.addWidget(result_box)
        right.addStretch(1)
        root.addLayout(right, 2)

    # --- для наследников ---

    def build_form(self) -> None:
        raise NotImplementedError

    def compute(self) -> Optional[Decimal]:
        """Посчитать; при ошибках — inline-ошибки в self.errors и None."""
        raise NotImplementedError

    def empty_text(self) -> str:
        return "В рецептуре нет подходящих компонентов из «Моей лаборатории»."

    def insert_name(self) -> str:
        return ""

    # --- общее ---

    def selected_components(self) -> list:
        return [box.user_data for box in self.list_checkbox if box.isChecked()]

    def count(self) -> None:
        self.errors.clear()
        value = self.compute()
        if value is None:
            return
        self.count_runs += 1
        if self.accumulate and self.result_value is not None:
            self.result_value += value
        else:
            self.result_value = value
        self.result_e.setText(fmt(self.result_value))
        if self.accumulate and self.count_runs > 1:
            self.result_note.setText(f"Сложено результатов: {self.count_runs}. Последний: {fmt(value)} г")
        else:
            self.result_note.setText("")
        self.insert_btn.setEnabled(bool(self.insert_name()) and self.result_value > 0)

    def clear(self) -> None:
        self.result_value = None
        self.count_runs = 0
        self.result_e.setText("")
        self.result_note.setText("")
        self.insert_btn.setEnabled(False)

    def insert_into_recipe(self) -> None:
        if self.result_value is None or not self.insert_name():
            return
        self.recipe_window.add_component_row(self.insert_name(), fmt_mass(self.result_value))
        dialogs.toast(self.recipe_window, f"«{self.insert_name()}» добавлен в рецептуру: "
                                          f"{fmt_mass(self.result_value)} г")
