"""Расчётные характеристики рецептуры: calc.recipe.calculate.

Ожидаемые значения посчитаны вручную по docs/formulas.md; номера формул — как в документе.
"""
from decimal import Decimal as D

import pytest

from calc.recipe import SolidsMode, calculate, volume_averaged_density
from tests.fakes import recipe

# Эталонная однокомпонентная алкидная эмаль, 100 г
ENAMEL = [
    ("TiO2", 20),         # ρ 4.0, М 20, Y 40, 300 руб
    ("Мел", 20),          # ρ 2.7, М 25, 20 руб
    ("Алкид", 40),        # w 0.6, ρ 0.95, ρсух 1.1, ρраст 0.8, 200 руб
    ("Ксилол", 18),       # ρ 0.87, 100 руб
    ("Сиккатив Co", 1),   # w 0.5, ρ 0.9, ρраст 0.8, 1000 руб
    ("ДОФ", 1),           # пластификатор, w 1.0, ρ 1.05, 400 руб
]

# Двухкомпонентная эпоксидная эмаль: А + Б = 100 г
EPOXY = [
    ("Эпоксид", 50),      # w 0.75, ρ 1.1, ρсух 1.2, ρраст 0.87
    ("TiO2", 20),
    ("Ксилол", 19),
    ("Диспергатор", 1),   # w 0.4
    ("Аминный", 10),      # w 0.8, ρ 1.0, ρсух 1.1, учитывается в СП/ОКП
]


def approx(value, rel=1e-9):
    return pytest.approx(value, rel=rel)


def props(rows, mode=SolidsMode.ALL, **kwargs):
    result = calculate(recipe(*rows), mode, **kwargs)
    assert result.errors == []
    return result.properties


@pytest.fixture
def enamel():
    return props(ENAMEL)


def test_mass_is_sum_of_components(enamel):
    assert float(enamel.mass) == approx(100)


# (1) Себестоимость P = k·Σ x_i·p_i
def test_price(enamel):
    expected = (20 * 300 + 20 * 20 + 40 * 200 + 18 * 100 + 1 * 1000 + 1 * 400) / 100
    assert float(enamel.price) == approx(expected)


def test_price_with_coefficient():
    assert float(props(ENAMEL, price_k=D("1.1")).price) == approx(176 * 1.1)


# (2) Массовая доля нелетучих Wm = 100·Σ x_i·w_i, три режима учёта добавок и отвердителей
def test_solids_mode_all(enamel):
    nonvolatile = 20 + 20 + 40 * 0.6 + 0 + 1 * 0.5 + 1 * 1.0
    assert float(enamel.solids) == approx(nonvolatile)


def test_solids_mode_plasticizers_only_from_additives():
    model = props(ENAMEL, SolidsMode.PLASTICIZERS_AND_HARDENERS)
    mass = 100 - 1  # сиккатив не учитывается ни в массе, ни в нелетучих
    assert float(model.solids) == approx(100 * (20 + 20 + 24 + 1.0) / mass)


@pytest.mark.parametrize("mode, mass, nonvolatile", [
    (SolidsMode.ALL, 100, 37.5 + 20 + 0.4 + 8),                    # всё
    (SolidsMode.PLASTICIZERS_AND_HARDENERS, 99, 37.5 + 20 + 8),    # без диспергатора
    (SolidsMode.PLASTICIZERS_ONLY, 89, 37.5 + 20),                 # без диспергатора и отвердителя
])
def test_solids_modes_2k(mode, mass, nonvolatile):
    assert float(props(EPOXY, mode).solids) == approx(100 * nonvolatile / mass)


# (3) Плотность ρ = m_all / Σ m_i/ρ_i
def test_density(enamel):
    volume = 20 / 4.0 + 20 / 2.7 + 40 / 0.95 + 18 / 0.87 + 1 / 0.9 + 1 / 1.05
    assert float(enamel.density) == approx(100 / volume)


# (4.1–4.4) Объёмная доля нелетучих, ГОСТ Р 50535 метод Б
def _volume_solids(density, solids_percent):
    # летучие: ксилол 18 г (0.87), растворитель алкида 16 г (0.8), растворитель сиккатива 0.5 г (0.8)
    volatile = {0.87: 18, 0.8: 40 * 0.4 + 1 * 0.5}
    rho_volatile = sum(volatile.values()) / sum(m / rho for rho, m in volatile.items())  # (4.3)
    v_material = 100 / density                                                          # (4.4)
    v_volatile = (100 - solids_percent) / rho_volatile                                  # (4.2)
    return (v_material - v_volatile) / v_material * 100                                 # (4.1)


def test_volume_solids(enamel):
    assert float(enamel.volume_solids) == approx(_volume_solids(float(enamel.density), 65.5))


def test_volume_solids_uses_measured_density():
    model = props(ENAMEL, measured_density=D("1.3"))
    assert float(model.volume_solids) == approx(_volume_solids(1.3, 65.5))


def test_volume_solids_ignores_solids_mode():
    """X в (4.2) — полная м.д.н.в., режим учёта добавок на объём материала не влияет."""
    assert props(ENAMEL, SolidsMode.PLASTICIZERS_ONLY).volume_solids == props(ENAMEL).volume_solids


# (5) Степень пигментирования П = Σm_пиг / Σ m_по·x_по
def test_degree_pigm(enamel):
    film = 40 * 0.6 + 1 * 1.0  # алкид + пластификатор; сиккатив не входит
    assert float(enamel.degree_pigm) == approx((20 + 20) / film)


def test_degree_pigm_2k_counts_hardener():
    assert float(props(EPOXY).degree_pigm) == approx(round(20 / (37.5 + 8), 2))


def test_degree_pigm_ignores_not_countable_hardener():
    rows = EPOXY[:-1] + [("Аминный-не-учит", 10)]
    assert float(props(rows).degree_pigm) == approx(round(20 / 37.5, 2))


def test_degree_pigm_with_pigment_paste():
    model = props([("Паста синяя", 10), ("Акрил", 50), ("Ксилол", 40)])
    # паста: 40 % пигмента, 30 % плёнкообразователя
    assert float(model.degree_pigm) == approx(round(10 * 0.4 / (50 * 0.5 + 10 * 0.3), 2))


# (6) ОКП = ΣV_пиг / (ΣV_пиг + ΣV_по) · 100
def test_okp(enamel):
    v_pigm = 20 / 4.0 + 20 / 2.7
    v_film = 40 * 0.6 / 1.1 + 1 * 1.0 / 1.05  # у пластификатора нет ρ сух., берётся ρ
    assert float(enamel.okp) == approx(100 * v_pigm / (v_pigm + v_film))


# (7) Суммарная маслоёмкость М_см = Σ M_i·x_i
def test_oil(enamel):
    assert float(enamel.oil) == approx((20 * 20 + 20 * 25) / 40)


# (8) КОКП = 100 / (1 + М_см·ρ_пиг / 93,5): 93,5 = 100 × плотность льняного масла,
# т.к. маслоёмкость измеряется льняным маслом; ρ_пиг усреднена через объёмы. Q = ОКП/КОКП
def test_kokp(enamel):
    rho_pigm = 40 / (20 / 4.0 + 20 / 2.7)
    assert float(enamel.kokp) == approx(100 / (1 + 22.5 * rho_pigm / 93.5))


def test_kokp_equals_pigment_share_with_absorbed_oil(enamel):
    """КОКП — объёмная доля пигментов в смеси «пигменты + поглощённое льняное масло»."""
    v_pigm = 20 / 4.0 + 20 / 2.7
    v_oil = 40 * 22.5 / 100 / 0.935  # М_см г масла на 100 г пигментов
    assert float(enamel.kokp) == approx(100 * v_pigm / (v_pigm + v_oil))


def test_kokp_does_not_depend_on_binder():
    alkyd = props([("TiO2", 20), ("Алкид", 50), ("Ксилол", 30)])
    epoxy = props([("TiO2", 20), ("Эпоксид", 50), ("Ксилол", 30)])
    assert alkyd.kokp == epoxy.kokp


def test_okp_kokp_ratio(enamel):
    assert float(enamel.okp_kokp) == approx(100 * float(enamel.okp) / float(enamel.kokp))


# Константа наполнения Кн = П·М
def test_const_pigm(enamel):
    assert float(enamel.const_pigm) == approx(round(40 / 25, 2) * 22.5)


# (11.1, 11.2) Укрывистость
def test_hiding_pigm_only_pigments_not_fillers(enamel):
    assert float(enamel.hiding_pigm) == approx(40)


def test_hiding_dry_and_wet(enamel):
    w = 65.5        # м.д.н.в., %
    m_pigm = 20     # % пигмента в материале (наполнитель не считается)
    y_dry = 40 * w / m_pigm      # из (11.1): Y_лкп = Y_пиг·w / m_пиг
    y_wet = 100 * y_dry / w      # (11.2)
    assert float(enamel.hiding_dry) == approx(y_dry)
    assert float(enamel.hiding_wet) == approx(y_wet)


TWO_PIGMENTS = [("TiO2", 15), ("Сажа", 5), ("Алкид", 50), ("Ксилол", 30)]


def test_hiding_pigm_mixture_is_mass_weighted():
    assert float(props(TWO_PIGMENTS).hiding_pigm) == approx((15 * 40 + 5 * 5) / 20)


# Филум Ф = Y_п·М (М в г/г)
def test_philum(enamel):
    assert float(enamel.philum) == approx(40 * 20 / 100)


def test_philum_mixture():
    assert float(props(TWO_PIGMENTS).philum) == approx((15 * 40 * 20 + 5 * 5 * 100) / 20 / 100)


def test_clear_lacquer_has_zero_pigment_params():
    model = props([("Алкид", 60), ("Ксилол", 40)])
    for attr in ("degree_pigm", "okp", "oil", "hiding_pigm", "hiding_dry", "hiding_wet", "philum", "kokp", "okp_kokp"):
        assert getattr(model, attr) == 0, attr


def test_empty_recipe():
    result = calculate([])
    assert result.errors == []
    assert result.properties.mass == 0


def test_component_without_data_reports_error_and_keeps_others():
    """Плотность 0 у компонента: ошибки по плотности, остальные характеристики считаются."""
    result = calculate(recipe(*ENAMEL, ("Пигмент без данных", 5)))
    assert "Ошибка в расчете плотности" in result.errors
    assert result.properties.density == 0
    assert result.properties.price > 0 and result.properties.solids > 0


# Усреднение плотностей через объёмы: ρ = Σm / Σ(m/ρ)
def test_volume_averaged_density():
    assert float(volume_averaged_density([(D(20), D(4)), (D(20), D("2.7"))])) == approx(40 / (20 / 4 + 20 / 2.7))
    assert volume_averaged_density([]) == 0
    assert volume_averaged_density([(D(0), D(0)), (D(5), D(2))]) == 2  # нулевая масса пропускается
