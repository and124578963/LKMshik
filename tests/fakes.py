"""Тестовый «склад» реактивов: компоненты calc.components с известными параметрами.

Единицы как в базе: доли — 0..1, плотности — г/см³, маслоёмкость — г/100 г, укрывистость — г/м²,
цена — руб/кг.
"""
from decimal import Decimal as D

from calc.components import Additive, Film, Filler, Hardener, Pigment, PigmentPaste, Solvent

CATALOG = {
    # Pigments
    "TiO2": (Pigment, dict(price=300, density=4.0, oil_absorption=20, hiding=40)),
    "Сажа": (Pigment, dict(price=900, density=1.8, oil_absorption=100, hiding=5)),
    "Пигмент без данных": (Pigment, dict(price=0, density=0, oil_absorption=0, hiding=0)),
    # Fillers
    "Мел": (Filler, dict(price=20, density=2.7, oil_absorption=25)),
    "Тальк": (Filler, dict(price=40, density=2.8, oil_absorption=45)),
    "Барит": (Filler, dict(price=30, density=4.4, oil_absorption=10)),
    # Films
    "Алкид": (Film, dict(price=200, solids_fraction=0.6, density=0.95, density_dry=1.1, density_solvent=0.8)),
    "Акрил": (Film, dict(price=250, solids_fraction=0.5, density=1.0, density_dry=1.2, density_solvent=0.87)),
    "Эпоксид": (Film, dict(price=400, solids_fraction=0.75, density=1.1, density_dry=1.2, density_solvent=0.87,
                           equivalent_weight=500)),
    # Solvents
    "Ксилол": (Solvent, dict(price=100, density=0.87)),
    "Уайт-спирит": (Solvent, dict(price=80, density=0.78)),
    # Additives
    "Сиккатив Co": (Additive, dict(price=1000, kind="Сиккатив", solids_fraction=0.5, density=0.9,
                                   density_solvent=0.8, dosage="0,05% Co")),
    "ДОФ": (Additive, dict(price=400, kind="Пластификатор", solids_fraction=1.0, density=1.05,
                           density_solvent=0, dosage="5-10%")),
    "Диспергатор": (Additive, dict(price=1500, kind="Диспергатор", solids_fraction=0.4, density=1.0,
                                   density_solvent=0.87, dosage="1-3%")),
    # Pigment pastes
    "Паста синяя": (PigmentPaste, dict(price=1200, solids_fraction=0.7, pigment_fraction=0.4, film_fraction=0.3,
                                       oil_absorption=50, density=1.3, density_dry=1.1, density_pigment=1.6,
                                       hiding=10, density_solvent=0.87)),
    # Hardeners
    "Аминный": (Hardener, dict(price=600, solids_fraction=0.8, density=1.0, density_dry=1.1, density_solvent=0.87,
                               equivalent_weights="100")),
    "Аминный-не-учит": (Hardener, dict(price=600, solids_fraction=0.8, density=1.0, density_dry=1.1,
                                       density_solvent=0.87, equivalent_weights="100", in_film_params=False)),
}


def make(name: str, mass=0):
    cls, params = CATALOG[name]
    params = {k: D(str(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
              for k, v in params.items()}
    return cls(name=name, mass=D(str(mass).replace(",", ".")), **params)


def recipe(*rows):
    """recipe(("TiO2", 20), ("Алкид", 40), ...) → список компонентов."""
    return [make(name, mass) for name, mass in rows]
