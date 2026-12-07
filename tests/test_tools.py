"""Расчёты вспомогательных окон: calc.tools."""
from decimal import Decimal as D

import pytest

from calc import tools
from calc.recipe import calculate
from tests.fakes import CATALOG, make, recipe


# (9) Отвердитель: m_отв = k·ЭМО·m_смолы / (ЭМС·w_отв)
def test_hardener_amount():
    amount, failed = tools.hardener_amount([make("Эпоксид", 40)], D(100), D(1), D("0.8"))
    # 1·100·30/500 = 6 г чистого отвердителя → 6/0.8 = 7.5 г в форме поставки
    assert float(amount) == pytest.approx(7.5)
    assert failed == []


def test_hardener_amount_reports_resins_without_equivalent_weight():
    amount, failed = tools.hardener_amount([make("Эпоксид", 40), make("Алкид", 10)], D(100), D(1), D("0.8"))
    assert float(amount) == pytest.approx(7.5)
    assert failed == ["Алкид"]


# (12) Функциональные добавки: m = D·Σ m_i·w_i
def test_additive_on_dry_mass():
    assert float(tools.additive_amount(recipe(("Алкид", 40), ("TiO2", 20)), D(1))) == pytest.approx(0.44)


def test_additive_on_total_mass():
    assert float(tools.additive_amount([make("Алкид", 40)], D(2), on_dry_mass=False)) == pytest.approx(0.8)


# (10.1) Сиккатив: m_сик = R·m_лака·w_лака / w_металла
def test_siccative_on_dry_alkyd():
    assert float(tools.siccative_amount([make("Алкид", 100)], D("0.05"), D(6))) == pytest.approx(0.5)


def test_siccative_without_metal_content():
    with pytest.raises(ValueError):
        tools.siccative_amount([make("Алкид", 100)], D("0.05"), D(0))


# (14) Замена по маслоёмкости
def test_replacement_by_oil_absorption():
    amount = tools.replacement_by_oil_absorption(recipe(("Мел", 20), ("Барит", 10)), D(45))
    assert float(amount) == pytest.approx((20 * 25 + 10 * 10) / 45)


# (15) Тарировочная кривая
def _by_name(result):
    return {line.name: float(line.mass) for line in result.lines}


def _curve(rows, degree, curve_oil):
    components = recipe(*rows)
    p = calculate(components).properties
    return tools.curve_recipe(components, p.solids, p.oil, D(str(degree)), D(str(curve_oil)))


def _dry_degree(result):
    pigments = sum(line.mass for line in result.lines if line.component.solids == 1)
    binder = sum(line.mass * line.component.solids for line in result.lines if line.component.solids != 1)
    return float(pigments / binder)


def test_curve_recipe_single_binder():
    result = _curve([("TiO2", 20), ("Мел", 20), ("Алкид", 40), ("Ксилол", 20)], 1.5, 20)
    new_degree = 1.5 * 20 / 22.5                      # Кн = 30, М_см = 22,5
    m = _by_name(result)
    assert float(result.degree_pigm) == pytest.approx(new_degree)
    assert m["TiO2"] + m["Мел"] == pytest.approx(new_degree * 64 / (1 + new_degree))  # W = 64 %
    assert m["TiO2"] == pytest.approx(m["Мел"])       # пропорция сохраняется
    assert _dry_degree(result) == pytest.approx(new_degree)


def test_curve_recipe_keeps_dry_binder_ratio():
    result = _curve([("TiO2", 20), ("Алкид", 30), ("Акрил", 30), ("Ксилол", 20)], 1.0, 20)
    m = _by_name(result)
    assert (m["Алкид"] * 0.6) / (m["Акрил"] * 0.5) == pytest.approx((30 * 0.6) / (30 * 0.5))


def test_curve_recipe_with_paste_uses_new_paste_mass():
    """Плёнкообразователь пасты вычитается из новой массы пасты, а не из исходной."""
    result = _curve([("Паста синяя", 20), ("Мел", 20), ("Алкид", 40), ("Ксилол", 20)], 1.5, 30)
    assert _dry_degree_with_paste(result) == pytest.approx(float(result.degree_pigm))


def _dry_degree_with_paste(result):
    pigments = binder = 0
    for line in result.lines:
        c, m = line.component, float(line.mass)
        if c.name == "Паста синяя":
            pigments += m * 0.4
            binder += m * 0.3
        elif c.solids == 1:
            pigments += m
        else:
            binder += m * float(c.solids)
    return pigments / binder


def test_curve_recipe_additions_to_existing_batch():
    result = _curve([("TiO2", 20), ("Алкид", 40), ("Ксилол", 40)], 0.5, 20)
    assert result.binder_additions, "при снижении СП можно доливать плёнкообразователь"
    m = _by_name(result)
    expected = 20 * m["Алкид"] / m["TiO2"] - 40
    assert float(result.binder_additions[0].mass) == pytest.approx(expected)


def test_curve_recipe_zero_oil_absorption():
    with pytest.raises(ValueError):
        tools.curve_recipe(recipe(("Алкид", 60)), D(60), D(0), D(1), D(20))


# (16) Комбинированный расчёт
def _combo(rows):
    components = recipe(*rows)
    p = calculate(components).properties
    return tools.combined_recipe(components, p.hiding_pigm, D(60), D(200), D("1.5"), D(20))


def test_combo_without_fillers():
    result = _combo([("TiO2", 20), ("Алкид", 50), ("Ксилол", 30)])
    # (11.1)+(11.2): m_пиг = 100·Y_пиг / Y_лкм = 100·40/200 = 20 г
    assert _by_name(result)["TiO2"] == pytest.approx(20)
    assert "Наполнители" in _by_name(result)


def test_combo_with_fillers_gives_pigment_for_hiding():
    result = _combo([("TiO2", 20), ("Мел", 20), ("Алкид", 40), ("Ксилол", 20)])
    assert _by_name(result)["TiO2"] == pytest.approx(20)


def test_combo_two_fillers_match_pigment_oil_absorption():
    result = _combo([("TiO2", 20), ("Мел", 10), ("Тальк", 10), ("Алкид", 40), ("Ксилол", 20)])
    m = _by_name(result)
    fillers_oil = (m["Мел"] * 25 + m["Тальк"] * 45) / (m["Мел"] + m["Тальк"])
    assert fillers_oil == pytest.approx(20)  # = М_пиг диоксида титана


def test_combo_keeps_dry_binder_ratio():
    result = _combo([("TiO2", 20), ("Алкид", 30), ("Акрил", 30), ("Ксилол", 20)])
    m = _by_name(result)
    assert (m["Алкид"] * 0.6) / (m["Акрил"] * 0.5) == pytest.approx((30 * 0.6) / (30 * 0.5))


def test_combo_total_solids_matches_target():
    result = _combo([("TiO2", 20), ("Мел", 20), ("Алкид", 40), ("Ксилол", 20)])
    solids = sum(float(line.mass) * (float(line.component.solids) if line.component else 1)
                 for line in result.lines)
    assert solids == pytest.approx(60)
