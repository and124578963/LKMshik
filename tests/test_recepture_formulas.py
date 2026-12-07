"""Расчётные характеристики рецептуры (ReceptureDataModel.all_count).

Ожидаемые значения посчитаны вручную по документу
«Формулы, применяемые в ЛКМщик от 01.06.2025». Номера формул в тестах — как в документе.
"""
import pytest

from tests.conftest import to_float

# Эталонная однокомпонентная алкидная эмаль, 100 г
ENAMEL = [
    ("Pigments", "TiO2", 20),        # ρ 4.0, М 20, Y 40, 300 руб
    ("Fillers", "Мел", 20),          # ρ 2.7, М 25, 20 руб
    ("Films", "Алкид", 40),          # w 0.6, ρ 0.95, ρсух 1.1, ρраст 0.8, 200 руб
    ("Solvents", "Ксилол", 18),      # ρ 0.87, 100 руб
    ("Additives", "Сиккатив Co", 1), # w 0.5, ρ 0.9, ρраст 0.8, 1000 руб
    ("Additives", "ДОФ", 1),         # пластификатор, w 1.0, ρ 1.05, 400 руб
]

# Двухкомпонентная эпоксидная эмаль: А + Б = 100 г
EPOXY_A = [
    ("Films", "Эпоксид", 50),        # w 0.75, ρ 1.1, ρсух 1.2, ρраст 0.87
    ("Pigments", "TiO2", 20),
    ("Solvents", "Ксилол", 19),
    ("Additives", "Диспергатор", 1), # w 0.4
]
EPOXY_B = [
    ("Hardeners", "Аминный", 10),    # w 0.8, ρ 1.0, ρсух 1.1, учитывается в СП/ОКП
]


def approx(value, rel=1e-9):
    return pytest.approx(value, rel=rel)


@pytest.fixture
def enamel(make_model, info_messages):
    model = make_model(ENAMEL)
    assert info_messages == [], "all_count не должен сообщать об ошибках расчёта"
    return model


def test_mass_is_sum_of_components(enamel):
    assert to_float(enamel.mass) == approx(100)


# (1) Себестоимость P = k·Σ x_i·p_i
def test_price(enamel):
    expected = (20 * 300 + 20 * 20 + 40 * 200 + 18 * 100 + 1 * 1000 + 1 * 400) / 100
    assert to_float(enamel.price) == approx(expected)


def test_price_with_coefficient(make_model):
    model = make_model(ENAMEL, price_K=1.1)
    assert to_float(model.price) == approx(176 * 1.1)


# (2) Массовая доля нелетучих Wm = 100·Σ x_i·w_i, три режима учёта добавок и отвердителей
def test_suhoi_mode_1_all_components(enamel):
    nonvolatile = 20 + 20 + 40 * 0.6 + 0 + 1 * 0.5 + 1 * 1.0
    assert to_float(enamel.suhoi) == approx(nonvolatile)


def test_suhoi_mode_2_only_plasticizers_from_additives(make_model):
    model = make_model(ENAMEL, suhoi_type=2)
    mass = 100 - 1  # сиккатив не учитывается ни в массе, ни в нелетучих
    nonvolatile = 20 + 20 + 24 + 1.0
    assert to_float(model.suhoi) == approx(100 * nonvolatile / mass)


@pytest.mark.parametrize("mode, mass, nonvolatile", [
    (1, 100, 37.5 + 20 + 0.4 + 8),  # всё
    (2, 99, 37.5 + 20 + 8),          # без диспергатора
    (3, 89, 37.5 + 20),              # без диспергатора и отвердителя
])
def test_suhoi_modes_2k(make_model, mode, mass, nonvolatile):
    model = make_model(EPOXY_A, EPOXY_B, suhoi_type=mode)
    assert to_float(model.suhoi) == approx(100 * nonvolatile / mass)


# (3) Плотность ρ = m_all / Σ m_i/ρ_i
def test_density(enamel):
    volume = 20 / 4.0 + 20 / 2.7 + 40 / 0.95 + 18 / 0.87 + 1 / 0.9 + 1 / 1.05
    assert to_float(enamel.density) == approx(100 / volume)


def test_accurate_density_overrides_calculated(make_model):
    model = make_model(ENAMEL, accurate_density=1.5)
    assert to_float(model.get_density()) == approx(1.5)


# (4.1–4.4) Объёмная доля нелетучих, ГОСТ Р 50535 метод Б
def _volume_suhoi(density, suhoi_percent):
    # летучие: ксилол 18 г (0.87), растворитель алкида 16 г (0.8), растворитель сиккатива 0.5 г (0.8)
    volatile = {0.87: 18, 0.8: 40 * 0.4 + 1 * 0.5}
    rho_volatile = sum(volatile.values()) / sum(m / rho for rho, m in volatile.items())  # (4.3)
    v_material = 100 / density                                                          # (4.4)
    v_volatile = (100 - suhoi_percent) / rho_volatile                                   # (4.2)
    return (v_material - v_volatile) / v_material * 100                                 # (4.1)


def test_volume_suhoi(enamel):
    expected = _volume_suhoi(to_float(enamel.density), 65.5)
    assert to_float(enamel.volume_suhoi) == approx(expected)


def test_volume_suhoi_uses_accurate_density(make_model):
    model = make_model(ENAMEL, accurate_density=1.3)
    assert to_float(model.volume_suhoi) == approx(_volume_suhoi(1.3, 65.5))


# (5) Степень пигментирования П = Σm_пиг / Σ m_по·x_по
def test_degree_pigm(enamel):
    film = 40 * 0.6 + 1 * 1.0  # алкид + пластификатор; сиккатив не входит
    assert to_float(enamel.degree_pigm) == approx((20 + 20) / film)


def test_degree_pigm_2k_counts_hardener(make_model):
    model = make_model(EPOXY_A, EPOXY_B)
    assert to_float(model.degree_pigm) == approx(round(20 / (37.5 + 8), 2))


def test_degree_pigm_ignores_not_countable_hardener(make_model):
    model = make_model(EPOXY_A, [("Hardeners", "Аминный-не-учит", 10)])
    assert to_float(model.degree_pigm) == approx(round(20 / 37.5, 2))


def test_degree_pigm_with_pigment_paste(make_model):
    rows = [("Pigmpasts", "Паста синяя", 10), ("Films", "Акрил", 50), ("Solvents", "Ксилол", 40)]
    model = make_model(rows)
    # паста: 40 % пигмента, 30 % плёнкообразователя
    assert to_float(model.degree_pigm) == approx(round(10 * 0.4 / (50 * 0.5 + 10 * 0.3), 2))


# (6) ОКП = ΣV_пиг / (ΣV_пиг + ΣV_по) · 100
def test_okp(enamel):
    v_pigm = 20 / 4.0 + 20 / 2.7
    v_film = 40 * 0.6 / 1.1 + 1 * 1.0 / 1.05  # у пластификатора нет ρ сух., берётся ρ
    assert to_float(enamel.okp) == approx(100 * v_pigm / (v_pigm + v_film))


# (7) Суммарная маслоёмкость М_см = Σ M_i·x_i
def test_oil(enamel):
    assert to_float(enamel.oil) == approx((20 * 20 + 20 * 25) / 40)


# (8) КОКП = 100 / (1 + М_см·ρ_пиг / 93,5): 93,5 = 100 × плотность льняного масла,
# т.к. маслоёмкость измеряется льняным маслом; ρ_пиг усреднена через объёмы. Q = ОКП/КОКП
def test_kokp(enamel):
    rho_pigm = 40 / (20 / 4.0 + 20 / 2.7)
    expected = 100 / (1 + 22.5 * rho_pigm / 93.5)
    assert to_float(enamel.kokp) == approx(expected)


def test_kokp_equals_pigment_share_with_absorbed_oil(enamel):
    """КОКП — объёмная доля пигментов в смеси «пигменты + поглощённое льняное масло»."""
    v_pigm = 20 / 4.0 + 20 / 2.7
    v_oil = 40 * 22.5 / 100 / 0.935  # М_см г масла на 100 г пигментов
    assert to_float(enamel.kokp) == approx(100 * v_pigm / (v_pigm + v_oil))


def test_kokp_does_not_depend_on_binder(make_model):
    alkyd = make_model([("Pigments", "TiO2", 20), ("Films", "Алкид", 50), ("Solvents", "Ксилол", 30)])
    epoxy = make_model([("Pigments", "TiO2", 20), ("Films", "Эпоксид", 50), ("Solvents", "Ксилол", 30)])
    assert to_float(alkyd.kokp) == approx(to_float(epoxy.kokp))


def test_okp_kokp_ratio(enamel):
    assert to_float(enamel.okp_kokp) == approx(100 * to_float(enamel.okp) / to_float(enamel.kokp))


# Константа наполнения Кн = П·М
def test_const_pigm(enamel):
    assert to_float(enamel.const_pigm) == approx(round(40 / 25, 2) * 22.5)


# (11.1, 11.2) Укрывистость
def test_hiding_pigm_only_pigments_not_fillers(enamel):
    assert to_float(enamel.hiding_pigm) == approx(40)


def test_hiding_dry_and_wet(enamel):
    w = 65.5        # м.д.н.в., %
    m_pigm = 20     # % пигмента в материале (наполнитель не считается)
    y_dry = 40 * w / m_pigm      # из (11.1): Y_лкп = Y_пиг·w / m_пиг
    y_wet = 100 * y_dry / w      # (11.2)
    assert to_float(enamel.hiding_dry) == approx(y_dry)
    assert to_float(enamel.hiding_wet) == approx(y_wet)


def test_hiding_pigm_mixture_is_mass_weighted(make_model):
    rows = [("Pigments", "TiO2", 15), ("Pigments", "Сажа", 5), ("Films", "Алкид", 50), ("Solvents", "Ксилол", 30)]
    model = make_model(rows)
    assert to_float(model.hiding_pigm) == approx((15 * 40 + 5 * 5) / 20)


# Филум Ф = Y_п·М (М в г/г)
def test_philum(enamel):
    assert to_float(enamel.philum) == approx(40 * 20 / 100)


def test_philum_mixture(make_model):
    rows = [("Pigments", "TiO2", 15), ("Pigments", "Сажа", 5), ("Films", "Алкид", 50), ("Solvents", "Ксилол", 30)]
    model = make_model(rows)
    assert to_float(model.philum) == approx((15 * 40 * 20 + 5 * 5 * 100) / 20 / 100)


# Пустая рецептура / рецептура без пигментов не должна приводить к ошибкам
def test_clear_lacquer_has_zero_pigment_params(make_model, info_messages):
    model = make_model([("Films", "Алкид", 60), ("Solvents", "Ксилол", 40)])
    assert info_messages == []
    for attr in ("degree_pigm", "okp", "oil", "hiding_pigm", "hiding_dry", "hiding_wet", "philum", "kokp", "okp_kokp"):
        assert to_float(getattr(model, attr)) == 0, attr


# Усреднение плотностей через объёмы: ρ = Σm / Σ(m/ρ)
def test_volume_averaged_density():
    from decimal import Decimal as D
    from tests.legacy import load_function
    avg = load_function("volume_averaged_density")
    assert float(avg([(D(20), D(4)), (D(20), D("2.7"))])) == approx(40 / (20 / 4 + 20 / 2.7))
    assert avg([]) == 0
    assert avg([(D(0), D(0)), (D(5), D(2))]) == 2  # компонент с нулевой массой пропускается


def test_component_without_data_reports_error_and_keeps_numbers(make_model, info_messages):
    """Плотность 0 у компонента: сообщение об ошибке, а все характеристики остаются числами
    (раньше после load_data там оставались строки и падал вывод в интерфейс)."""
    from decimal import Decimal as D
    model = make_model(ENAMEL, count=False)
    model.density = "1,23"  # так выглядят значения после load_data
    model.component_list.append(("Пигмент без данных", "5"))
    model.category_list.append("Pigments")
    model.all_count()
    assert info_messages and "плотности" in info_messages[0]
    for attr in ("price", "suhoi", "density", "okp", "kokp", "volume_suhoi", "hiding_wet"):
        assert isinstance(getattr(model, attr), D), attr
