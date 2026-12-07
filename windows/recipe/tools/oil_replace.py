"""Замена пигмента/наполнителя по маслоёмкости (формула 14)."""
from decimal import Decimal
from typing import Optional

from PySide6 import QtWidgets

from calc import tools
from calc.components import Filler, Pigment
from common import theme
from component_loader import load_component
from windows.recipe.components import SearchCombobox
from windows.recipe.tools.base import ComponentToolWindow


class RecountOnMaslo(ComponentToolWindow):
    list_title = "Заменяемые пигменты и наполнители"
    show_dry_mass = False
    accumulate = False

    def __init__(self, recipe_window, components=None):
        if components is None:
            components = recipe_window.recepture_data.get_components_obj()
        self.new_comp_obj = None
        catalog = recipe_window.catalog.by_category
        self.list_all_pigments = catalog.get("Pigments", [])
        self.list_all_fillers = catalog.get("Fillers", [])
        super().__init__(recipe_window, "Замена по маслоёмкости",
                         [c for c in components if isinstance(c, (Pigment, Filler))])
        for box in self.list_checkbox:
            box.setChecked(False)
        self.fit_to_screen(780, 400)

    def empty_text(self) -> str:
        return "В рецептуре нет пигментов и наполнителей из «Моей лаборатории»."

    def build_form(self):
        hint = QtWidgets.QLabel("Отметьте слева, что заменить, и выберите новый пигмент или наполнитель: "
                                "будет рассчитана его масса с той же суммарной маслоёмкостью.", self)
        hint.setWordWrap(True)
        theme.set_role(hint, "caption")
        self.form.addRow(hint)
        self.component_e = SearchCombobox(self, self.list_all_pigments + self.list_all_fillers)
        self.component_e.setPlaceholderText("Пигмент или наполнитель из «Моей лаборатории»")
        self.component_e.textChanged.connect(self.name_changed)
        self.form.addRow("Заменить на:", self.component_e)
        self.oil_l = QtWidgets.QLabel("—", self)
        self.form.addRow("Маслоёмкость, г/100 г:", self.oil_l)

    def insert_name(self) -> str:
        return self.new_comp_obj.name if self.new_comp_obj is not None else ""

    def name_changed(self, text):
        found = self.recipe_window.catalog.lookup(text)
        if found and found[0] in ("Pigments", "Fillers"):
            self.new_comp_obj = load_component(found[0], found[1])
        else:
            self.new_comp_obj = None
        self.oil_l.setText("—" if self.new_comp_obj is None else str(self.new_comp_obj.oil_absorption).replace(".", ","))
        self.clear()

    def count(self):
        if self.new_comp_obj is None:
            self.errors.clear()
            self.errors.add(self.component_e, "Выберите пигмент или наполнитель из «Моей лаборатории»")
            return
        super().count()

    def compute(self) -> Optional[Decimal]:
        old = self.selected_components()
        if not old:
            self.result_note.setText("Отметьте слева компоненты, которые нужно заменить.")
            return None
        try:
            return tools.replacement_by_oil_absorption(old, self.new_comp_obj.oil_absorption)
        except ValueError:
            self.errors.add(self.component_e, f"У «{self.new_comp_obj.name}» не указана маслоёмкость "
                                              "в «Моей лаборатории»")
            return None
