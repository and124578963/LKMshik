"""Фейковые компоненты рецептуры и тестовый «склад» реактивов.

Повторяют атрибуты классов Solvents/Pigments/... из recepture.py, но берут
параметры из словаря CATALOG вместо SQLite и не ходят в сеть за курсом валют.
Все числа задаются в тех же единицах, что и в базе:
  * suhoi, suhoi_pigm, suhoi_film — доли (0..1);
  * плотности — г/мл; маслоёмкость — г/100 г; укрывистость — г/м²;
  * цена — руб/кг.
"""
from decimal import Decimal as D

CATALOG = {
    # Pigments
    "TiO2": dict(price=300, density=4.0, maslo=20, hiding=40),
    "Сажа": dict(price=900, density=1.8, maslo=100, hiding=5),
    "Пигмент без данных": dict(price=0, density=0, maslo=0, hiding=0),  # не заполнен в «Моя лаборатория»
    # Fillers
    "Мел": dict(price=20, density=2.7, maslo=25),
    "Тальк": dict(price=40, density=2.8, maslo=45),
    "Барит": dict(price=30, density=4.4, maslo=10),
    # Films
    "Алкид": dict(price=200, suhoi=0.6, density=0.95, density_dry=1.1, density_solvent=0.8, func_groups=0),
    "Акрил": dict(price=250, suhoi=0.5, density=1.0, density_dry=1.2, density_solvent=0.87, func_groups=0),
    "Эпоксид": dict(price=400, suhoi=0.75, density=1.1, density_dry=1.2, density_solvent=0.87, func_groups=500),
    # Solvents
    "Ксилол": dict(price=100, density=0.87),
    "Уайт-спирит": dict(price=80, density=0.78),
    # Additives
    "Сиккатив Co": dict(price=1000, type="Сиккатив", suhoi=0.5, density=0.9, density_solvent=0.8, dosage="0,05% Co"),
    "ДОФ": dict(price=400, type="Пластификатор", suhoi=1.0, density=1.05, density_solvent=0, dosage="5-10%"),
    "Диспергатор": dict(price=1500, type="Диспергатор", suhoi=0.4, density=1.0, density_solvent=0.87, dosage="1-3%"),
    # Pigment pastes
    "Паста синяя": dict(price=1200, suhoi=0.7, suhoi_pigm=0.4, suhoi_film=0.3, maslo=50, density=1.3,
                        density_dry=1.1, density_pigm=1.6, hiding=10, density_solvent=0.87),
    # Hardeners
    "Аминный": dict(price=600, suhoi=0.8, density=1.0, density_dry=1.1, density_solvent=0.87,
                    func_groups="100", countable="Да"),
    "Аминный-не-учит": dict(price=600, suhoi=0.8, density=1.0, density_dry=1.1, density_solvent=0.87,
                            func_groups="100", countable="Нет"),
}


def _d(x):
    return D(str(x))


class FakeComponent:
    category = None

    def __init__(self, name, mass):
        params = CATALOG[name]
        self.name = name
        self.mass = D(str(mass).replace(",", "."))
        self.price = _d(params.get("price", 0))
        self.dry_mass = None


class Solvents(FakeComponent):
    def __init__(self, name, mass):
        super().__init__(name, mass)
        p = CATALOG[name]
        self.density = _d(p["density"])
        self.density_solvent = self.density
        self.suhoi = D("0")
        self.dry_mass = D("0")


class Pigments(FakeComponent):
    def __init__(self, name, mass):
        super().__init__(name, mass)
        p = CATALOG[name]
        self.density = _d(p["density"])
        self.maslo = _d(p["maslo"])
        self.hiding = _d(p["hiding"])
        self.suhoi = D("1")
        self.dry_mass = self.mass


class Fillers(FakeComponent):
    def __init__(self, name, mass):
        super().__init__(name, mass)
        p = CATALOG[name]
        self.density = _d(p["density"])
        self.maslo = _d(p["maslo"])
        self.suhoi = D("1")
        self.dry_mass = self.mass


class Films(FakeComponent):
    def __init__(self, name, mass):
        super().__init__(name, mass)
        p = CATALOG[name]
        self.suhoi = _d(p["suhoi"])
        self.density_dry = _d(p["density_dry"])
        self.density = _d(p["density"])
        self.density_solvent = _d(p["density_solvent"])
        self.dry_mass = self.mass * self.suhoi
        self.func_groups = _d(p["func_groups"])


class Additives(FakeComponent):
    def __init__(self, name, mass):
        super().__init__(name, mass)
        p = CATALOG[name]
        self.suhoi = _d(p["suhoi"])
        self.dosage = p["dosage"]
        self.density = _d(p["density"])
        self.type = p["type"]
        self.density_solvent = _d(p["density_solvent"])
        self.dry_mass = self.mass * self.suhoi


class Pigmpasts(FakeComponent):
    def __init__(self, name, mass):
        super().__init__(name, mass)
        p = CATALOG[name]
        for key in ("suhoi", "suhoi_pigm", "suhoi_film", "maslo", "density", "density_dry",
                    "density_pigm", "hiding", "density_solvent"):
            setattr(self, key, _d(p[key]))
        self.dry_mass = self.mass * self.suhoi


class Hardeners(FakeComponent):
    def __init__(self, name, mass):
        super().__init__(name, mass)
        p = CATALOG[name]
        self.suhoi = _d(p["suhoi"])
        self.func_groups = p["func_groups"]
        self.density = _d(p["density"])
        self.density_dry = _d(p["density_dry"])
        self.mass_for_params = self.mass if p["countable"].lower().strip() == "да" else D("0")
        self.density_solvent = _d(p["density_solvent"])
        self.dry_mass = self.mass * self.suhoi


COMPONENT_CLASSES = {
    "Solvents": Solvents,
    "Pigments": Pigments,
    "Fillers": Fillers,
    "Films": Films,
    "Additives": Additives,
    "Pigmpasts": Pigmpasts,
    "Hardeners": Hardeners,
}
