"""Комбинированный расчёт рецептуры (формула 16): пигменты — по укрывистости, наполнители — по кривой."""
from decimal import Decimal
from typing import Optional

from calc import tools
from windows.recipe.tools.base import number_edit, required_number
from windows.recipe.tools.curve import CountReceptureConstant


class CountReceptureCombo(CountReceptureConstant):
    title = "Комбинированный расчёт рецептуры"

    def __init__(self, recipe_window):
        super().__init__(recipe_window)
        self.goal_suhoi = number_edit(self, "напр. 60")
        self.goal_suhoi.setAccessibleName("Массовая доля нелетучих, %")
        self.inputs.addRow("Массовая доля нелетучих, %:", self.goal_suhoi)
        self.goal_hiding = number_edit(self, "напр. 120")
        self.goal_hiding.setAccessibleName("Укрывистость мокрой плёнки, г/м²")
        self.inputs.addRow("Требуемая укрывистость мокрой плёнки, г/м²:", self.goal_hiding)
        self.hint.setText("Укажите требуемые характеристики, выберите кривую слева и щёлкните по графику "
                          "в нужной степени пигментирования.")

    def compute(self, degree: Decimal) -> Optional[tools.CurveRecipe]:
        solids = required_number(self.goal_suhoi, self.errors, "Укажите м.д.н.в.")
        hiding = required_number(self.goal_hiding, self.errors, "Укажите укрывистость")
        if solids is None or hiding is None:
            return None
        if solids > 100:
            self.errors.add(self.goal_suhoi, "Не больше 100 %")
            return None
        data = self.recepture.recepture_data
        return tools.combined_recipe(data.components, data.hiding_pigm, solids, hiding, degree, self.tarir_maslo)
