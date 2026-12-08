"""Настройки расчёта рецептуры: режим м.д.н.в. (общая настройка), коэффициент стоимости и
экспериментальная плотность (настройки рецептуры).

Пустое поле — значение по умолчанию (k = 1, плотность не задана); нечисловое — inline-ошибка (C-10).
Открытие окна рецептуру не меняет; изменённой она считается, только если сохранены другие значения.
"""
from decimal import Decimal

from PySide6 import QtWidgets

from calc.recipe import SolidsMode
from common import dialogs, theme
from common.settings import get_suhoi_type, update_config_param
from windows.recipe.ops import parse_number
from windows.recipe.tools.base import ToolDialog, number_edit


def _text(value) -> str:
    try:
        value = Decimal(str(value))
    except Exception:   # noqa: BLE001
        return ""
    return format(value.normalize(), "f").replace(".", ",") if value else ""


class ReceptureSettings(ToolDialog):
    def __init__(self, recipe_window):
        super().__init__(recipe_window, "Настройки расчёта")
        self.parent_obj = recipe_window
        data = recipe_window.recepture_data
        self.errors = dialogs.FieldErrors()

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        form = QtWidgets.QFormLayout()
        form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        self.type_dry_mass_count = QtWidgets.QComboBox(self)
        for mode, text in ((SolidsMode.ALL, "Все компоненты"),
                           (SolidsMode.PLASTICIZERS_AND_HARDENERS, "Без добавок (кроме пластификаторов)"),
                           (SolidsMode.PLASTICIZERS_ONLY, "Без добавок и отвердителей (кроме пластификаторов)")):
            self.type_dry_mass_count.addItem(text, int(mode))
        try:
            self.dry_type = int(get_suhoi_type())
        except (TypeError, ValueError):
            self.dry_type = 1
        self.type_dry_mass_count.setCurrentIndex(max(0, self.type_dry_mass_count.findData(self.dry_type)))
        self.type_dry_mass_count.currentIndexChanged.connect(self.show_description)
        form.addRow("Расчёт м.д.н.в.:", self.type_dry_mass_count)
        self.descript_type_l = QtWidgets.QLabel(self)
        self.descript_type_l.setWordWrap(True)
        theme.set_role(self.descript_type_l, "caption")
        form.addRow("", self.descript_type_l)
        note = QtWidgets.QLabel("Общая настройка программы — действует на все рецептуры.", self)
        theme.set_role(note, "caption")
        form.addRow("", note)

        self.price_k_e = number_edit(self, "1")
        self.price_k_e.setText(_text(data.price_K) or "1")
        self.price_k_e.setToolTip("Множитель к себестоимости (наценка, потери). Пусто — 1")
        form.addRow("Коэффициент стоимости:", self.price_k_e)

        self.density_e = number_edit(self, "не задана")
        self.density_e.setText(_text(data.accurate_density))
        self.density_e.setToolTip("Плотность, измеренная экспериментально: используется вместо расчётной. "
                                  "Пусто — не задана")
        form.addRow("Экспериментальная плотность, г/см³:", self.density_e)
        layout.addLayout(form)
        layout.addStretch(1)

        buttons = QtWidgets.QDialogButtonBox(self)
        self.save_btn = buttons.addButton("Сохранить", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        theme.set_variant(self.save_btn, "primary")
        self.save_btn.setDefault(True)
        cancel = buttons.addButton("Отмена", QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        self.save_btn.clicked.connect(self.save)
        cancel.clicked.connect(self.reject)
        layout.addWidget(buttons)
        self.show_description()
        self.fit_to_screen(560, 300)

    def show_description(self, *_):
        mode = SolidsMode(self.type_dry_mass_count.currentData())
        self.descript_type_l.setText(mode.description.replace("\n", " ").replace("  ", " "))

    def _read(self, edit, default, name):
        try:
            value = parse_number(edit.text())
        except ValueError:
            self.errors.add(edit, "Введите число, например 1,2")
            return None
        if value is None:
            return default
        if value < 0:
            self.errors.add(edit, f"{name} не может быть отрицательным")
            return None
        return value

    def save(self):
        self.errors.clear()
        price_k = self._read(self.price_k_e, Decimal(1), "Коэффициент")
        density = self._read(self.density_e, Decimal(0), "Плотность")
        if self.errors:
            return
        data = self.parent_obj.recepture_data
        changed = (Decimal(str(data.price_K)) != price_k or Decimal(str(data.accurate_density)) != density)
        data.price_K = float(price_k)
        data.accurate_density = float(density)
        mode = int(self.type_dry_mass_count.currentData())
        if mode != self.dry_type:
            update_config_param("suhoi_type", str(mode))
        if changed:
            self.parent_obj.mark_modified()
        self.parent_obj.schedule_recalc(immediate=True)
        self.accept()
