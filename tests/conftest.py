from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from tests import fakes
from tests.legacy import base_namespace, load_class, load_method

# Ключи категорий так, как их пишет UI (ComponentRow.assign_category)
CATEGORY = {
    "Solvents": "Solvents",
    "Pigments": "Pigments",
    "Fillers": "Fillers",
    "Films": "Films",
    "Additives": "Additives",
    "Pigmpasts": "PigmPast",
    "Hardeners": "Hardener",
}


class InfoWindowStub:
    """Вместо модального окна — копим сообщения, чтобы тест мог их проверить."""
    messages = []

    def __init__(self, text, *args, **kwargs):
        InfoWindowStub.messages.append(text)

    def exec(self):
        return True


class Entry:
    """Заглушка CustomEntry/QLineEdit: text()/setText()."""

    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text

    def setText(self, text):
        self._text = text


class CheckBox:
    def __init__(self, comp, checked=True):
        self.user_data = comp
        self._checked = checked

    def isChecked(self):
        return self._checked


class RadioButton(MagicMock):
    pass


def to_float(value) -> float:
    return float(str(value).replace(",", "."))


@pytest.fixture(autouse=True)
def _reset_info_window():
    InfoWindowStub.messages = []
    yield


@pytest.fixture
def info_messages():
    return InfoWindowStub.messages


def namespace(**overrides):
    ns = base_namespace(InfoWindow=InfoWindowStub, **fakes.COMPONENT_CLASSES)
    ns.update(overrides)
    return ns


@pytest.fixture
def make_model():
    """Собрать ReceptureDataModel из строк (класс_компонента, название, масса).

    `rows_2` — компонент Б для 2К-рецептур. `suhoi_type` — режим расчёта м.д.н.в. (1/2/3).
    Возвращает модель, на которой уже выполнен all_count().
    """

    def _make(rows, rows_2=(), suhoi_type=1, price_K=1.0, accurate_density=0.0, count=True):
        ns = namespace(get_suhoi_type=lambda: str(suhoi_type))
        Model = load_class("ReceptureDataModel", ns)
        model = Model("Примеры", "Итерация", "Рецептура")
        model.component_list = [(name, str(mass)) for _, name, mass in rows]
        model.category_list = [CATEGORY[cls] for cls, _, _ in rows]
        model.component_list_2 = [(name, str(mass)) for _, name, mass in rows_2]
        model.category_list_2 = [CATEGORY[cls] for cls, _, _ in rows_2]
        model.flag_2k = bool(rows_2)
        model.price_K = price_K
        model.accurate_density = accurate_density
        if count:
            model.all_count()
        return model

    return _make


def comp(cls_name, name, mass):
    return fakes.COMPONENT_CLASSES[cls_name](name, str(mass))


def method(class_name, method_name, **ns_overrides):
    return load_method(class_name, method_name, namespace(**ns_overrides))


D = Decimal
