"""Компоненты рецептуры с расчётными параметрами.

Единицы, как в базе реактивов:
  * solids, pigment_fraction, film_fraction — массовые доли (0..1);
  * плотности — г/см³; маслоёмкость (oil_absorption) — г масла / 100 г; укрывистость (hiding) — г/м²;
  * price — руб/кг (уже пересчитанная из валюты); mass — г.

Компонент знает только свои параметры. Загрузкой из базы занимается component_loader.
"""
from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal(0)
ONE = Decimal(1)


@dataclass
class Component:
    name: str
    mass: Decimal = ZERO
    price: Decimal = ZERO

    title = "Компонент"

    # Массовая доля нелетучих веществ в компоненте
    @property
    def solids(self) -> Decimal:
        return ZERO

    @property
    def dry_mass(self) -> Decimal:
        return self.mass * self.solids

    @property
    def volatile_mass(self) -> Decimal:
        return self.mass * (ONE - self.solids)

    # Плотность летучей части (0 — не указана)
    @property
    def volatile_density(self) -> Decimal:
        return ZERO

    def describe(self) -> str:
        lines = [f"{self.title}:", f"Цена: {self.price}"]
        lines += [f"{label}: {value}" for label, value in self._describe_params()]
        return "\n        ".join(lines)

    def _describe_params(self):
        return []


@dataclass
class Solvent(Component):
    density: Decimal = ZERO

    title = "Растворитель"

    @property
    def volatile_density(self):
        return self.density

    def _describe_params(self):
        return [("Плотность", self.density)]


@dataclass
class Pigment(Component):
    density: Decimal = ZERO
    oil_absorption: Decimal = ZERO
    hiding: Decimal = ZERO

    title = "Пигмент"

    @property
    def solids(self):
        return ONE

    def _describe_params(self):
        return [("Плотность", self.density), ("Маслоемкость", self.oil_absorption), ("Укрывистость", self.hiding)]


@dataclass
class Filler(Component):
    density: Decimal = ZERO
    oil_absorption: Decimal = ZERO

    title = "Наполнитель"

    @property
    def solids(self):
        return ONE

    def _describe_params(self):
        return [("Плотность", self.density), ("Маслоемкость", self.oil_absorption)]


@dataclass
class Film(Component):
    """Плёнкообразователь в форме поставки."""
    solids_fraction: Decimal = ZERO
    density: Decimal = ZERO
    density_dry: Decimal = ZERO
    density_solvent: Decimal = ZERO
    equivalent_weight: Decimal = ZERO  # г/экв функциональных групп

    title = "Пленкообразователь"

    @property
    def solids(self):
        return self.solids_fraction

    @property
    def volatile_density(self):
        return self.density_solvent

    def _describe_params(self):
        return [("Плотность", self.density), ("Плотность сухой пленки", self.density_dry),
                ("Плотность растворителя", self.density_solvent),
                ("Массовая доля нелетучих веществ", self.solids_fraction),
                ("Грамм/эквивалент функциональных групп", self.equivalent_weight)]


PLASTICIZER = "пластификатор"
SICCATIVE = "сиккатив"


@dataclass
class Additive(Component):
    kind: str = ""  # тип из базы: «Сиккатив», «Пластификатор», ...
    solids_fraction: Decimal = ZERO
    density: Decimal = ZERO
    density_solvent: Decimal = ZERO
    dosage: str = ""  # справочный текст из базы

    title = "Функциональная добавка"

    @property
    def solids(self):
        return self.solids_fraction

    @property
    def volatile_density(self):
        return self.density_solvent

    @property
    def is_plasticizer(self) -> bool:
        return self.kind.strip().lower() == PLASTICIZER

    @property
    def is_siccative(self) -> bool:
        return self.kind.strip().lower() == SICCATIVE

    def _describe_params(self):
        return [("Плотность", self.density), ("Тип", self.kind),
                ("Плотность растворителя", self.density_solvent),
                ("Массовая доля нелетучих веществ", self.solids_fraction)]


@dataclass
class PigmentPaste(Component):
    solids_fraction: Decimal = ZERO
    pigment_fraction: Decimal = ZERO  # массовая доля пигментов и наполнителей в пасте
    film_fraction: Decimal = ZERO     # массовая доля плёнкообразователя в пасте
    oil_absorption: Decimal = ZERO    # средняя маслоёмкость пигментной части
    density: Decimal = ZERO
    density_dry: Decimal = ZERO       # плотность сухого плёнкообразователя пасты
    density_pigment: Decimal = ZERO   # средняя плотность пигментной части
    hiding: Decimal = ZERO
    density_solvent: Decimal = ZERO

    title = "Пигментная паста"

    @property
    def solids(self):
        return self.solids_fraction

    @property
    def volatile_density(self):
        return self.density_solvent

    @property
    def pigment_mass(self) -> Decimal:
        return self.mass * self.pigment_fraction

    @property
    def film_mass(self) -> Decimal:
        return self.mass * self.film_fraction

    def _describe_params(self):
        return [("Массовая доля нелетучих веществ", self.solids_fraction),
                ("Массовая доля наполнения", self.pigment_fraction),
                ("Массовая доля пленкообразователя", self.film_fraction),
                ("Плотность пасты", self.density), ("Плотность растворителя", self.density_solvent),
                ("Плотность сухой пленки", self.density_dry),
                ("Средняя плотность наполнения", self.density_pigment),
                ("Средняя маслоемкость наполнения", self.oil_absorption),
                ("Укрывистость пигментов", self.hiding)]


@dataclass
class Hardener(Component):
    solids_fraction: Decimal = ZERO
    density: Decimal = ZERO
    density_dry: Decimal = ZERO
    density_solvent: Decimal = ZERO
    equivalent_weights: str = ""   # справочный текст: г/экв для разных условий отверждения
    in_film_params: bool = True    # «Учитывать в расчёте ОКП/КОКП/СП»

    title = "Отвердитель"

    @property
    def solids(self):
        return self.solids_fraction

    @property
    def volatile_density(self):
        return self.density_solvent

    @property
    def film_dry_mass(self) -> Decimal:
        """Сухая масса, входящая в плёнку для СП/ОКП (0, если отвердитель не учитывается)."""
        return self.dry_mass if self.in_film_params else ZERO

    def _describe_params(self):
        return [("Плотность", self.density), ("Плотность сухого компонента", self.density_dry),
                ("Плотность растворителя", self.density_solvent),
                ("Массовая доля нелетучих веществ", self.solids_fraction)]
