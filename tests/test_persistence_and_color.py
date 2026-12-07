"""Сохранение/загрузка расчётных характеристик и цветовое отличие ΔE."""
from unittest.mock import patch

import pytest

from tests.conftest import to_float
from tests.test_recepture_formulas import ENAMEL


class FakeSqliteDict(dict):
    """SqliteDict в памяти: один «файл» на путь."""
    storage = {}

    def __new__(cls, path):
        return cls.storage.setdefault(path, dict.__new__(cls))

    def __init__(self, path):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def commit(self):
        pass


@pytest.fixture
def sqlite():
    FakeSqliteDict.storage = {}
    FakeSqliteDict("saves/Примеры/params").update(params=[], params_value=[])
    return FakeSqliteDict


PROPS = ["price", "suhoi", "degree_pigm", "okp", "oil", "const_pigm", "hiding_pigm",
         "hiding_wet", "philum", "kokp", "hiding_dry", "density"]


def test_saved_properties_round_trip(make_model, sqlite):
    saved = make_model(ENAMEL)
    assert saved.hiding_dry != saved.hiding_wet
    loaded = make_model([], count=False)
    with patch.dict(type(saved).save.__globals__, SqliteDict=sqlite), \
            patch.dict(type(loaded).load_data.__globals__, SqliteDict=sqlite):
        saved.save()
        loaded.load_data()
    for prop in PROPS:
        assert to_float(getattr(loaded, prop)) == pytest.approx(to_float(getattr(saved, prop))), prop


class RecordingColorKit:
    calls = []

    @classmethod
    def rgb2lab(cls, rgb):
        cls.calls.append(list(rgb))
        return [0.0, 0.0, 0.0]


def test_delta_e_passes_rgb_in_order(make_model):
    model = make_model([], count=False)
    model.project_color = "#ff102030"
    model.recepture_color = "#ff405060"
    RecordingColorKit.calls = []
    with patch.dict(type(model).count_delta_e_color.__globals__, color_kit=RecordingColorKit):
        model.count_delta_e_color()
    assert RecordingColorKit.calls[0] == pytest.approx([0x10 / 255, 0x20 / 255, 0x30 / 255])
