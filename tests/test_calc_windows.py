"""Расчёты во вспомогательных окнах рецептуры: отвердитель, добавки, сиккатив,
замена по маслоёмкости, расчёт по тарировочной кривой и комбинированный расчёт.

Методы окон вызываются на фейковом `self` (см. tests/legacy.py), Qt не нужен.
"""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tests.conftest import CheckBox, Entry, comp, method, to_float


# (9) Отвердитель: m_отв = k·ЭМО·m_смолы / ЭМС
def test_hardener_amount():
    count_hardener = method("CountHardenerWindow", "count_hardener")
    resin = comp("Films", "Эпоксид", 40)          # 30 г сухой смолы, ЭМС 500
    hardener = comp("Hardeners", "Аминный", 0)    # w 0.8
    self = SimpleNamespace(
        collect_film_obj=lambda: [resin],
        equivalent_e=Entry("100"),                # ЭМО
        const_e=Entry("1"),                       # k
        result_e=Entry(""),
        hardener_obj=hardener,
    )
    count_hardener(self)
    # 1·100·30/500 = 6 г чистого отвердителя → 6/0.8 = 7.5 г в форме поставки
    assert to_float(self.result_e.text()) == pytest.approx(7.5)


def test_hardener_amount_accumulates_previous_result():
    count_hardener = method("CountHardenerWindow", "count_hardener")
    self = SimpleNamespace(
        collect_film_obj=lambda: [comp("Films", "Эпоксид", 40)],
        equivalent_e=Entry("100"), const_e=Entry("1"), result_e=Entry("2,5"),
        hardener_obj=comp("Hardeners", "Аминный", 0),
    )
    count_hardener(self)
    assert to_float(self.result_e.text()) == pytest.approx(10)


# Функциональные добавки: m = D·Σ m_i·w_i
def _additive_window(components, dosage, dry=True, type_="Добавка"):
    return SimpleNamespace(
        list_checkbox=[CheckBox(c) for c in components],
        dry_rb=MagicMock(**{"isChecked.return_value": dry}),
        type=type_,
        dosage_e=Entry(dosage),
        metal_e=Entry(""),
        result_e=Entry(""),
    )


def _bind(self, *names):
    for name in names:
        func = method("CountAdditiveWindow", name)
        setattr(self, name, lambda f=func: f(self))
    return self


def test_additive_on_dry_mass():
    self = _bind(_additive_window([comp("Films", "Алкид", 40), comp("Pigments", "TiO2", 20)], "1"), "collect_mass")
    method("CountAdditiveWindow", "count_additive")(self)
    assert to_float(self.result_e.text()) == pytest.approx((24 + 20) * 0.01)


def test_additive_on_total_mass():
    self = _bind(_additive_window([comp("Films", "Алкид", 40)], "2", dry=False), "collect_mass")
    method("CountAdditiveWindow", "count_additive")(self)
    assert to_float(self.result_e.text()) == pytest.approx(0.8)


# (10.1) Сиккатив: m_сик = R·0,01·m_лака·w_лака / w_металла
def _siccative_window(components):
    """Окно в состоянии после выбора сиккатива в поле названия (как делает name_changed)."""
    self = _additive_window(components, dosage="0,05", dry=False, type_=None)
    self.list_all_names = ["Сиккатив Co"]
    for attr in ("all_mass_rb", "metal_w", "info"):
        setattr(self, attr, MagicMock())
    self.dry_rb = MagicMock(**{"isChecked.return_value": False})  # переключатель скрыт для сиккатива
    method("CountAdditiveWindow", "name_changed")(self, "Сиккатив Co")
    return _bind(self, "collect_mass")


def test_siccative_counts_on_dry_alkyd():
    self = _siccative_window([comp("Films", "Алкид", 100)])
    self.metal_e = Entry("6")  # 6 % кобальта в сиккативе
    method("CountAdditiveWindow", "count_sickative")(self)
    # 0,05·0,01·100·60/6 ⇒ 0,5 г  (в % масс.: R·m·w/w_м)
    assert to_float(self.result_e.text()) == pytest.approx(0.05 * 100 * 0.6 / 6)


def test_siccative_without_metal_does_not_crash(info_messages):
    self = _siccative_window([comp("Films", "Алкид", 100)])
    self.metal_e = Entry("")
    method("CountAdditiveWindow", "count_sickative")(self)
    assert info_messages


# Замена сухих компонентов по маслоёмкости: m_нов = Σ m_стар·M_стар / M_нов
def test_recount_on_oil_absorption():
    self = SimpleNamespace(
        collect_comp_obj=lambda: [comp("Fillers", "Мел", 20), comp("Fillers", "Барит", 10)],
        new_comp_obj=comp("Fillers", "Тальк", 0),
        result_e=Entry(""),
    )
    method("RecountOnMaslo", "recount_on_maslo")(self)
    assert to_float(self.result_e.text()) == pytest.approx(round((20 * 25 + 10 * 10) / 45, 2))


# --- Расчёт по тарировочной кривой (формул в документе нет: Кн = П·М, П = m_пиг / m_по) ---

class _Recorder:
    """Подмена QLabel/CustomEntry: пишет все setText в общий журнал."""
    log = []

    def __init__(self, *args, **kwargs):
        pass

    def setText(self, text):
        _Recorder.log.append((type(self).__name__, text))

    def __getattr__(self, item):
        return lambda *a, **k: None


class Label(_Recorder):
    pass


class Field(_Recorder):
    pass


def _run_onclick(class_name, model, xdata, tarir_maslo, **extra):
    _Recorder.log = []
    qt = MagicMock()
    qt.QLabel = Label
    onclick = method(
        class_name, "onclick",
        QtWidgets=qt, QtCore=MagicMock(), CustomEntry=Field,
        delete_chield=lambda *a: None, create_w_lo=lambda *a: (MagicMock(), MagicMock()),
        generate_font=lambda *a, **k: None, get_v_spacer=lambda: None,
    )
    self = SimpleNamespace(
        recepture=SimpleNamespace(recepture_data=model),
        tarir_maslo=Decimal(str(tarir_maslo)), tarir_hiding_pigm=Decimal("40"),
        verticalLayout_3=MagicMock(), result_w=MagicMock(), **extra,
    )
    onclick(self, SimpleNamespace(xdata=xdata))
    # Пары «название → масса» основного результата (до блока «можно добавить»)
    result, last_label = {}, None
    for kind, text in _Recorder.log:
        if kind == "Label":
            if text.startswith("Если есть готовый"):
                break
            last_label = text
        else:
            result.setdefault(last_label, to_float(text))
    return result


def _new_degree_pigm(result, pigments, films):
    """СП новой рецептуры по сухим массам."""
    from tests.fakes import CATALOG
    pigm = sum(result[name] for name in pigments)
    film = sum(result[name] * CATALOG[name]["suhoi"] for name in films)
    return pigm / film


def test_tarir_curve_single_binder(make_model):
    model = make_model([("Pigments", "TiO2", 20), ("Fillers", "Мел", 20), ("Films", "Алкид", 40),
                        ("Solvents", "Ксилол", 20)])
    result = _run_onclick("CountReceptureConstant", model, xdata=1.5, tarir_maslo=20)
    # Кн по кривой = 1,5·20 = 30; новая СП = 30 / М_см(22,5)
    new_degree = 1.5 * 20 / 22.5
    pigm = new_degree * 64 / (1 + new_degree)       # м.д.н.в. исходной рецептуры = 64 %
    assert result["TiO2"] + result["Мел"] == pytest.approx(pigm, abs=0.02)
    assert result["TiO2"] == pytest.approx(result["Мел"], abs=0.01)  # пропорция сохраняется
    assert _new_degree_pigm(result, ["TiO2", "Мел"], ["Алкид"]) == pytest.approx(new_degree, rel=2e-3)


def test_tarir_curve_keeps_dry_binder_ratio(make_model):
    model = make_model([("Pigments", "TiO2", 20), ("Films", "Алкид", 30), ("Films", "Акрил", 30),
                        ("Solvents", "Ксилол", 20)])
    result = _run_onclick("CountReceptureConstant", model, xdata=1.0, tarir_maslo=20)
    old_ratio = (30 * 0.6) / (30 * 0.5)
    new_ratio = (result["Алкид"] * 0.6) / (result["Акрил"] * 0.5)
    assert new_ratio == pytest.approx(old_ratio, rel=1e-2)


def _combo(make_model, rows):
    model = make_model(rows)
    return _run_onclick("CountReceptureCombo", model, xdata=1.5, tarir_maslo=20,
                        goal_suhoi=Entry("60"), goal_hiding=Entry("200"))


def test_combo_without_fillers(make_model):
    result = _combo(make_model, [("Pigments", "TiO2", 20), ("Films", "Алкид", 50), ("Solvents", "Ксилол", 30)])
    # (11.1)+(11.2): m_пиг = 100·Y_пиг / Y_лкм = 100·40/200 = 20 г
    assert result["TiO2"] == pytest.approx(20)


def test_combo_with_fillers_gives_pigment_for_hiding(make_model):
    result = _combo(make_model, [("Pigments", "TiO2", 20), ("Fillers", "Мел", 20), ("Films", "Алкид", 40),
                                 ("Solvents", "Ксилол", 20)])
    assert result["TiO2"] == pytest.approx(20)


def test_combo_keeps_dry_binder_ratio(make_model):
    result = _combo(make_model, [("Pigments", "TiO2", 20), ("Films", "Алкид", 30), ("Films", "Акрил", 30),
                                 ("Solvents", "Ксилол", 20)])
    new_ratio = (result["Алкид"] * 0.6) / (result["Акрил"] * 0.5)
    assert new_ratio == pytest.approx((30 * 0.6) / (30 * 0.5), rel=1e-2)
