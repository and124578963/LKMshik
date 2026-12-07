"""Расчёт функциональных добавок и сиккативов (формулы 10, 10.1)."""
from decimal import Decimal
from typing import Optional

from PySide6 import QtWidgets

from calc import tools
from common import theme
from component_loader import load_component
from windows.recipe.components import SearchCombobox
from windows.recipe.tools.base import ComponentToolWindow, number_edit, required_number


class CountAdditiveWindow(ComponentToolWindow):
    def __init__(self, recipe_window, components=None):
        if components is None:
            components = recipe_window.recepture_data.get_components_obj()
        self.additive_obj = None
        self.list_all_names = recipe_window.catalog.by_category.get("Additives", [])
        super().__init__(recipe_window, "Расчёт функциональных добавок", components)
        self.fit_to_screen(820, 460)

    def build_form(self):
        self.component_e = SearchCombobox(self, self.list_all_names)
        self.component_e.setPlaceholderText("Название добавки из «Моей лаборатории»")
        self.component_e.textChanged.connect(self.name_changed)
        self.form.addRow("Функциональная добавка:", self.component_e)

        self.info = QtWidgets.QLabel("Выберите добавку — здесь появится рекомендуемая дозировка из базы.", self)
        self.info.setWordWrap(True)
        theme.set_role(self.info, "caption")
        self.form.addRow("Дозировка по базе:", self.info)

        self.dry_rb = QtWidgets.QRadioButton("от массы нелетучих веществ", self)
        self.dry_rb.setChecked(True)
        self.all_mass_rb = QtWidgets.QRadioButton("от всей массы", self)
        box = QtWidgets.QVBoxLayout()
        box.addWidget(self.dry_rb)
        box.addWidget(self.all_mass_rb)
        self.base_label = QtWidgets.QLabel("Считать:", self)
        self.form.addRow(self.base_label, box)

        self.metal_e = number_edit(self, "напр. 12")
        self.metal_l = QtWidgets.QLabel("Содержание металла в сиккативе, %:", self)
        self.form.addRow(self.metal_l, self.metal_e)
        self.metal_l.hide()
        self.metal_e.hide()

        self.dosage_e = number_edit(self, "напр. 0,5")
        self.dosage_l = QtWidgets.QLabel("Дозировка, %:", self)
        self.form.addRow(self.dosage_l, self.dosage_e)

    def insert_name(self) -> str:
        return self.additive_obj.name if self.additive_obj is not None else ""

    def name_changed(self, text):
        found = self.recipe_window.catalog.lookup(text)
        self.additive_obj = load_component("Additives", found[1]) if found and found[0] == "Additives" else None
        if self.additive_obj is None:
            self.info.setText("Выберите добавку — здесь появится рекомендуемая дозировка из базы.")
            self._set_siccative(False)
            return
        info = self.additive_obj.dosage or "не указана"
        is_siccative = self.additive_obj.is_siccative
        self._set_siccative(is_siccative)
        if is_siccative:
            table = "\n".join(f"{metal} — {dosage} %" for metal, dosage in tools.SICCATIVE_METAL_DOSAGE.items())
            info += ("\n\nСправочная дозировка металла на сухой алкид:\n" + table +
                     "\nДля смесевых сиккативов расчёт ведётся по основному металлу."
                     "\nАнтиплёнка, например МЕКО, — 10 % от массы сиккатива.")
        self.info.setText(info)

    def _set_siccative(self, on: bool):
        for w in (self.dry_rb, self.all_mass_rb, self.base_label):
            w.setVisible(not on)
        self.metal_l.setVisible(on)
        self.metal_e.setVisible(on)
        self.dosage_l.setText("Дозировка металла, % на сухой алкид:" if on else "Дозировка, %:")

    def count(self):
        if self.additive_obj is None:
            self.errors.clear()
            self.errors.add(self.component_e, "Выберите добавку из «Моей лаборатории»")
            return
        super().count()

    def compute(self) -> Optional[Decimal]:
        dosage = required_number(self.dosage_e, self.errors, "Укажите дозировку")
        if self.additive_obj.is_siccative:
            metal = required_number(self.metal_e, self.errors, "Укажите содержание металла")
            if dosage is None or metal is None:
                return None
            return tools.siccative_amount(self.selected_components(), dosage, metal)
        if dosage is None:
            return None
        return tools.additive_amount(self.selected_components(), dosage, on_dry_mass=self.dry_rb.isChecked())
