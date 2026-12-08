"""Расчёт отвердителя по эквивалентным массам (формула 9)."""
from decimal import Decimal
from typing import Optional

from PySide6 import QtWidgets

from calc import tools
from calc.components import Film
from common import dialogs, theme
from component_loader import load_component
from windows.recipe.components import SearchCombobox
from windows.recipe.tools.base import ComponentToolWindow, number_edit, required_number

K_TOOLTIP = ("Поправочный коэффициент k:\n"
             "1–1,4 — полиамины\n0,8–0,9 — ароматические изоцианаты\n"
             "1,05–1,15 — алифатические изоцианаты\n1 — смесевые изоцианаты")


class CountHardenerWindow(ComponentToolWindow):
    list_title = "Плёнкообразователи рецептуры"

    def __init__(self, recipe_window, components=None):
        if components is None:
            components = recipe_window.recepture_data.get_components_obj()
        self.hardener_obj = None
        self.list_all_names = recipe_window.catalog.by_category.get("Hardener", [])
        super().__init__(recipe_window, "Расчёт отвердителя", [c for c in components if isinstance(c, Film)])
        self.fit_to_screen(860, 440)

    def empty_text(self) -> str:
        return "В рецептуре нет плёнкообразователей из «Моей лаборатории»."

    def build_form(self):
        self.component_e = SearchCombobox(self, self.list_all_names)
        self.component_e.setPlaceholderText("Название отвердителя из «Моей лаборатории»")
        self.component_e.textChanged.connect(self.name_changed)
        self.form.addRow("Отвердитель:", self.component_e)
        self.info = QtWidgets.QLabel("Выберите отвердитель — здесь появятся эквивалентные массы из базы.", self)
        self.info.setWordWrap(True)
        theme.set_role(self.info, "caption")
        self.form.addRow("Эквивалентные массы по базе:", self.info)
        self.const_e = number_edit(self, "напр. 1")
        self.const_e.setText("1")
        self.const_e.setToolTip(K_TOOLTIP)
        k_label = QtWidgets.QLabel("Поправочный коэффициент k:", self)
        k_label.setToolTip(K_TOOLTIP)
        self.form.addRow(k_label, self.const_e)
        self.equivalent_e = number_edit(self, "г/экв")
        self.form.addRow("Эквивалентная масса отвердителя, г/экв:", self.equivalent_e)

    def insert_name(self) -> str:
        return self.hardener_obj.name if self.hardener_obj is not None else ""

    def name_changed(self, text):
        found = self.recipe_window.catalog.lookup(text)
        self.hardener_obj = load_component("Hardener", found[1]) if found and found[0] == "Hardener" else None
        if self.hardener_obj is None:
            self.info.setText("Выберите отвердитель — здесь появятся эквивалентные массы из базы.")
        else:
            self.info.setText(self.hardener_obj.equivalent_weights or "не указаны")

    def count(self):
        if self.hardener_obj is None:
            self.errors.clear()
            self.errors.add(self.component_e, "Выберите отвердитель из «Моей лаборатории»")
            return
        super().count()

    def compute(self) -> Optional[Decimal]:
        k = required_number(self.const_e, self.errors, "Укажите коэффициент k")
        equivalent = required_number(self.equivalent_e, self.errors, "Укажите эквивалентную массу")
        if k is None or equivalent is None:
            return None
        resins = self.selected_components()
        if not resins:
            dialogs.warning(self, "Отметьте хотя бы один плёнкообразователь.")
            return None
        amount, failed = tools.hardener_amount(resins, equivalent, k, self.hardener_obj.solids)
        if failed:
            missing = []
            if self.hardener_obj.solids <= 0:
                missing.append(f"«{self.hardener_obj.name}» — м.д.н.в.")
            missing += [f"«{name}» — эквивалентная масса (г/экв функциональных групп)"
                        for name in failed if self.hardener_obj.solids > 0]
            dialogs.warning(self, "Часть плёнкообразователей не учтена в расчёте.",
                            informative="Не указано в «Моей лаборатории»:\n" + "\n".join(missing))
        return amount
