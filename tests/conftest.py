import pytest

from calc.components import Additive, Film, Filler, Hardener, Pigment, PigmentPaste, Solvent
from recipe_model import ReceptureDataModel
from tests import fakes

# Класс компонента → категория так, как её пишет UI (ComponentRow.assign_category)
CATEGORY = {
    Solvent: "Solvents", Pigment: "Pigments", Filler: "Fillers", Film: "Films",
    Additive: "Additives", PigmentPaste: "PigmPast", Hardener: "Hardener",
}


def to_float(value) -> float:
    return float(str(value).replace(",", "."))


@pytest.fixture
def make_model():
    """ReceptureDataModel из строк (название, масса) тестового склада tests.fakes.

    `rows_2` — компонент Б для 2К-рецептур. Компоненты берутся из fakes вместо базы реактивов.
    """

    def _make(rows, rows_2=(), count=True):
        model = ReceptureDataModel("Примеры", "Итерация", "Рецептура")
        model.load_component = lambda category, name, mass: fakes.make(name, mass)
        model.on_calc_error = lambda text: pytest.fail(text)
        model.component_list = [(name, str(mass)) for name, mass in rows]
        model.category_list = [CATEGORY[fakes.CATALOG[name][0]] for name, _ in rows]
        model.component_list_2 = [(name, str(mass)) for name, mass in rows_2]
        model.category_list_2 = [CATEGORY[fakes.CATALOG[name][0]] for name, _ in rows_2]
        model.flag_2k = bool(rows_2)
        if count:
            model.all_count()
        return model

    return _make
