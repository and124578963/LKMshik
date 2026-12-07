"""Общие фейковые данные и упрощённые расчёты для UI-прототипов.

Не импортирует модули приложения: расчётный слой переписывается параллельно.
Формулы упрощены и нужны только для того, чтобы панель свойств «жила».
"""

# name: (категория, цена ₽/кг, плотность г/см³, сухой остаток %, маслоёмкость г/100г, пигмент?)
REAGENTS = {
    "Вода": ("Растворитель", 0.0, 1.00, 0.0, 0.0, False),
    "Акриловая дисперсия Primal AC-261": ("Плёнкообразователь", 310.0, 1.05, 50.0, 0.0, False),
    "Стирол-акриловая дисперсия Acronal 290D": ("Плёнкообразователь", 270.0, 1.04, 50.0, 0.0, False),
    "Диоксид титана R-902+": ("Пигмент", 520.0, 4.00, 100.0, 16.0, True),
    "Мел микронизированный МТД-2": ("Наполнитель", 18.0, 2.70, 100.0, 14.0, True),
    "Тальк Finntalc M15": ("Наполнитель", 95.0, 2.75, 100.0, 38.0, True),
    "Каолин KaMin 70C": ("Наполнитель", 60.0, 2.60, 100.0, 45.0, True),
    "Диспергатор Orotan 731A": ("Добавка", 640.0, 1.10, 25.0, 0.0, False),
    "Пеногаситель Foamaster MO 2185": ("Добавка", 720.0, 0.90, 100.0, 0.0, False),
    "Загуститель Natrosol 250 HBR": ("Добавка", 1150.0, 1.30, 100.0, 0.0, False),
    "Коалесцент Texanol": ("Добавка", 390.0, 0.95, 0.0, 0.0, False),
    "Биоцид Acticide MBS": ("Добавка", 880.0, 1.02, 5.0, 0.0, False),
    "Аммиак 25%": ("Добавка", 45.0, 0.91, 0.0, 0.0, False),
}

CATEGORY_BADGES = {
    "Плёнкообразователь": ("ПО", "#4f7cff"),
    "Пигмент": ("П", "#e0533d"),
    "Наполнитель": ("Н", "#d9a21b"),
    "Растворитель": ("Р", "#2fa39a"),
    "Добавка": ("Д", "#8a63d2"),
}

RECIPE = [
    ("Вода", 180.0),
    ("Диспергатор Orotan 731A", 6.0),
    ("Пеногаситель Foamaster MO 2185", 2.0),
    ("Диоксид титана R-902+", 180.0),
    ("Мел микронизированный МТД-2", 220.0),
    ("Тальк Finntalc M15", 60.0),
    ("Загуститель Natrosol 250 HBR", 3.5),
    ("Акриловая дисперсия Primal AC-261", 320.0),
    ("Коалесцент Texanol", 12.0),
    ("Биоцид Acticide MBS", 1.5),
    ("Аммиак 25%", 1.0),
]

# Экспериментальная кривая вязкость (Па·с) от скорости сдвига (1/с) — для графика с аппроксимацией
SHEAR = [1, 2, 5, 10, 20, 50, 100, 200, 500]
VISCOSITY = [42.0, 27.5, 14.8, 9.1, 5.7, 3.0, 1.95, 1.22, 0.66]


def calc_properties(rows):
    """rows: [(name, amount_g)] -> [(label, value_str, unit)]."""
    mass = vol = price = solids_m = solids_v = pigm_v = pigm_m = oil = 0.0
    for name, amount in rows:
        if name not in REAGENTS or amount <= 0:
            continue
        _, p, rho, solid, oa, is_pigm = REAGENTS[name]
        mass += amount
        vol += amount / rho
        price += amount * p / 1000
        dry = amount * solid / 100
        solids_m += dry
        solids_v += dry / rho
        if is_pigm:
            pigm_v += amount / rho
            pigm_m += amount
            oil += amount * oa / 100
    if mass == 0:
        return []
    density = mass / vol
    pvc = 100 * pigm_v / solids_v if solids_v else 0
    oa_mix = 100 * oil / pigm_m if pigm_m else 0
    rho_pigm = pigm_m / pigm_v if pigm_v else 1
    cpvc = 100 / (1 + oa_mix * rho_pigm / 93.5) if pigm_m else 0
    return [
        ("Стоимость", f"{price / mass * 1000:,.1f}".replace(",", " "), "₽/кг"),
        ("Плотность", f"{density:.3f}", "г/см³"),
        ("Масс. доля н.в.", f"{100 * solids_m / mass:.1f}", "%"),
        ("Объём. доля н.в.", f"{100 * solids_v / vol:.1f}", "%"),
        ("Маслоёмкость пигментов", f"{oa_mix:.1f}", "г/100 г"),
        ("ОКП", f"{pvc:.1f}", "%"),
        ("КОКП", f"{cpvc:.1f}", "%"),
        ("ОКП/КОКП", f"{pvc / cpvc:.2f}" if cpvc else "—", ""),
    ]


def fit_power_law():
    """Аппроксимация η = K·γ^(n-1) методом наименьших квадратов в лог-координатах."""
    import math

    xs = [math.log(x) for x in SHEAR]
    ys = [math.log(y) for y in VISCOSITY]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    a = my - b * mx
    return math.exp(a), b + 1  # K, n
