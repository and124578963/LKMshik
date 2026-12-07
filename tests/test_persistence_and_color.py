"""Сохранение/загрузка расчётных характеристик и цветовое отличие ΔE."""
from unittest.mock import patch

import pytest

from common import paths
from tests.conftest import to_float
from tests.test_recipe import ENAMEL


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
    FakeSqliteDict(paths.project_params_path("Примеры")).update(params=[], params_value=[])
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


@pytest.mark.parametrize("rgb, lab", [
    ((1, 1, 1), (100.0, 0.0, 0.0)),
    ((0, 0, 0), (0.0, 0.0, 0.0)),
    ((1, 0, 0), (53.24, 80.09, 67.20)),   # эталонные значения skimage.color.rgb2lab
    ((0, 0, 1), (32.30, 79.19, -107.86)),
])
def test_rgb2lab(rgb, lab):
    from calc.color import rgb2lab
    assert rgb2lab(rgb) == pytest.approx(lab, abs=0.02)


def test_delta_e_value(make_model):
    from calc import color
    model = make_model([], count=False)
    model.project_color = "#ffff0000"
    model.recepture_color = "#ff0000ff"
    with patch.dict(type(model).count_delta_e_color.__globals__, color_kit=color):
        delta = float(model.count_delta_e_color().replace(",", "."))
    # CIE76 между красным и синим: √((53,24−32,30)² + (80,09−79,19)² + (67,20+107,86)²)
    assert delta == pytest.approx(176.3, abs=0.1)


@pytest.mark.parametrize("rgb", [(1, 1, 1), (0, 0, 0), (1, 0, 0), (0.2, 0.5, 0.8), (0.9, 0.1, 0.6)])
def test_lab2rgb_round_trip(rgb):
    from calc.color import lab2rgb, rgb2lab
    assert lab2rgb(rgb2lab(rgb)) == pytest.approx(rgb, abs=1e-4)


def test_lab2rgb_clips_out_of_gamut():
    from calc.color import lab2rgb
    assert all(0 <= c <= 1 for c in lab2rgb((50, 127, -128)))


def test_model_maps_calc_properties(make_model):
    """Модель кладёт результаты calc в старые атрибуты (suhoi, volume_suhoi, ...)."""
    from tests.test_recipe import EPOXY
    model = make_model(EPOXY[:-1], rows_2=EPOXY[-1:])
    assert to_float(model.suhoi) == pytest.approx(100 * (37.5 + 20 + 0.4 + 8) / 100)
    assert to_float(model.degree_pigm) == pytest.approx(round(20 / (37.5 + 8), 2))
    assert to_float(model.volume_suhoi) > 0


def test_model_reports_calc_errors(make_model):
    messages = []
    model = make_model([("TiO2", 20), ("Пигмент без данных", 5), ("Алкид", 75)], count=False)
    model.on_calc_error = messages.append
    model.all_count()
    assert messages and "плотности" in messages[0]
