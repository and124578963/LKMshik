"""Расчётные характеристики рецептуры: формулы (1)–(8), (11), (13) из docs/formulas.md."""
import logging
from dataclasses import dataclass, field, fields
from decimal import Decimal
from enum import IntEnum
from typing import Callable, Iterable, List, Sequence, Tuple

from calc.components import (ONE, ZERO, Additive, Component, Film, Filler, Hardener, Pigment,
                             PigmentPaste, Solvent)

# Плотность льняного масла ×100: маслоёмкость по ISO 787-5 определяется льняным маслом (0,935 г/см³)
LINSEED_OIL_DENSITY_X100 = Decimal("93.5")


class SolidsMode(IntEnum):
    """Какие добавки и отвердители учитывать в м.д.н.в. (формула 2)."""
    ALL = 1                         # все компоненты
    PLASTICIZERS_AND_HARDENERS = 2  # из добавок — только пластификаторы; отвердители учитываются
    PLASTICIZERS_ONLY = 3           # из добавок — только пластификаторы; отвердители не учитываются

    @property
    def description(self) -> str:
        return {
            SolidsMode.ALL: "При расчете учитываются все категории компонентов",
            SolidsMode.PLASTICIZERS_AND_HARDENERS:
                "При расчете не учитываются функциональные добавки,\nкроме пластификаторов",
            SolidsMode.PLASTICIZERS_ONLY:
                "При расчете не учитываются функциональные добавки \nи отвердители, кроме пластификаторов",
        }[self]


def volume_averaged_density(mass_density_pairs: Iterable[Tuple[Decimal, Decimal]]) -> Decimal:
    """Средняя плотность смеси при аддитивности объёмов: ρ = Σm / Σ(m/ρ).

    Компоненты с нулевой массой пропускаются. Для пустой смеси — 0.
    """
    pairs = [(m, rho) for m, rho in mass_density_pairs if m != 0]
    total_mass = sum((m for m, _ in pairs), ZERO)
    if total_mass == 0:
        return ZERO
    return total_mass / sum((m / rho for m, rho in pairs), ZERO)


def mass_averaged(pairs: Iterable[Tuple[Decimal, Decimal]]) -> Decimal:
    """Средневзвешенное по массе: Σ m·v / Σ m (0 для пустого набора)."""
    pairs = list(pairs)
    total_mass = sum((m for m, _ in pairs), ZERO)
    if total_mass == 0:
        return ZERO
    return sum((m * v for m, v in pairs), ZERO) / total_mass


# --- Части рецептуры -----------------------------------------------------------------------------

@dataclass(frozen=True)
class PigmentPart:
    """Пигментная часть компонента: пигмент, наполнитель или пигменты пасты."""
    component: Component
    mass: Decimal
    density: Decimal
    oil_absorption: Decimal
    hiding: Decimal          # 0 у наполнителей
    is_filler: bool


def pigment_parts(components: Iterable[Component], fillers: bool = True) -> List[PigmentPart]:
    parts = []
    for c in components:
        if isinstance(c, Pigment):
            parts.append(PigmentPart(c, c.mass, c.density, c.oil_absorption, c.hiding, False))
        elif isinstance(c, Filler) and fillers:
            parts.append(PigmentPart(c, c.mass, c.density, c.oil_absorption, ZERO, True))
        elif isinstance(c, PigmentPaste):
            parts.append(PigmentPart(c, c.pigment_mass, c.density_pigment, c.oil_absorption, c.hiding, False))
    return parts


@dataclass(frozen=True)
class BinderPart:
    """Сухая плёнкообразующая часть: плёнкообразователь, отвердитель, пластификатор, ПО пасты."""
    component: Component
    dry_mass: Decimal
    density_dry: Decimal


def binder_parts(components: Iterable[Component]) -> List[BinderPart]:
    parts = []
    for c in components:
        if isinstance(c, Film):
            parts.append(BinderPart(c, c.dry_mass, c.density_dry))
        elif isinstance(c, Hardener):
            parts.append(BinderPart(c, c.film_dry_mass, c.density_dry))
        elif isinstance(c, PigmentPaste):
            parts.append(BinderPart(c, c.film_mass, c.density_dry))
        elif isinstance(c, Additive) and c.is_plasticizer:
            # у пластификатора нет отдельной плотности сухого вещества
            parts.append(BinderPart(c, c.dry_mass, c.density))
    return parts


def counts_in_solids(component: Component, mode: SolidsMode) -> bool:
    """Учитывается ли компонент в м.д.н.в. при данном режиме (формула 2)."""
    if isinstance(component, Additive):
        return mode == SolidsMode.ALL or component.is_plasticizer
    if isinstance(component, Hardener):
        return mode != SolidsMode.PLASTICIZERS_ONLY
    return True


# --- Формулы -------------------------------------------------------------------------------------

def total_mass(components: Sequence[Component]) -> Decimal:
    return sum((c.mass for c in components), ZERO)


def price(components: Sequence[Component], k: Decimal = ONE) -> Decimal:
    """(1) Себестоимость, руб/кг: P = k·Σ x_i·p_i."""
    if not components:
        return ZERO
    return k * sum((c.mass * c.price for c in components), ZERO) / total_mass(components)


def solids_percent(components: Sequence[Component], mode: SolidsMode = SolidsMode.ALL) -> Decimal:
    """(2) Массовая доля нелетучих, %: W = 100·Σ x_i·w_i по учитываемым компонентам."""
    counted = [c for c in components if counts_in_solids(c, mode)]
    if not counted:
        return ZERO
    return 100 * sum((c.dry_mass for c in counted), ZERO) / total_mass(counted)


def density(components: Sequence[Component]) -> Decimal:
    """(3) Плотность ЛКМ, г/см³: ρ = m_all / Σ(m_i/ρ_i)."""
    if not components:
        return ZERO
    return total_mass(components) / sum((c.mass / c.density for c in components), ZERO)


def volume_solids_percent(components: Sequence[Component], material_density: Decimal) -> Decimal:
    """(4.1–4.4) Объёмная доля нелетучих, %, ГОСТ Р 50535 метод Б.

    X — полная м.д.н.в. (все компоненты), ρ_ЛВ — плотность летучих, усреднённая через объёмы.
    """
    volatile_density = volume_averaged_density(
        (c.volatile_mass, c.volatile_density) for c in components if c.volatile_density > 0)
    if material_density == 0 or volatile_density == 0:
        return ZERO
    material_volume = 100 / material_density                                                # (4.4)
    volatile_volume = (100 - solids_percent(components, SolidsMode.ALL)) / volatile_density  # (4.2)
    return (material_volume - volatile_volume) * 100 / material_volume                       # (4.1)


def degree_of_pigmentation(components: Sequence[Component]) -> Decimal:
    """(5) Степень пигментирования П = Σm_пиг / Σm_по·w_по (округление до 0,01)."""
    binder = sum((b.dry_mass for b in binder_parts(components)), ZERO)
    if binder == 0:
        return ZERO
    pigments = sum((p.mass for p in pigment_parts(components)), ZERO)
    return (pigments / binder).quantize(Decimal("1.00"), "ROUND_HALF_EVEN")


def pvc(components: Sequence[Component]) -> Decimal:
    """(6) ОКП, %: объём пигментов и наполнителей / (он же + объём сухой плёнки)."""
    pigment_volume = sum((p.mass / p.density for p in pigment_parts(components)), ZERO)
    binder_volume = sum((b.dry_mass / b.density_dry for b in binder_parts(components) if b.dry_mass), ZERO)
    if pigment_volume + binder_volume == 0:
        return ZERO
    return 100 * pigment_volume / (pigment_volume + binder_volume)


def oil_absorption(components: Sequence[Component]) -> Decimal:
    """(7) Суммарная маслоёмкость пигментов и наполнителей М_см = Σ M_i·x_i, г/100 г."""
    return mass_averaged((p.mass, p.oil_absorption) for p in pigment_parts(components))


def cpvc(components: Sequence[Component]) -> Decimal:
    """(8) КОКП, % = 100 / (1 + М_см·ρ_пиг / 93,5); 0, если нет пигментов и наполнителей."""
    parts = pigment_parts(components)
    pigment_density = volume_averaged_density((p.mass, p.density) for p in parts)
    if pigment_density == 0:
        return ZERO
    return 100 / (1 + oil_absorption(components) * pigment_density / LINSEED_OIL_DENSITY_X100)


def pigment_hiding(components: Sequence[Component]) -> Decimal:
    """Укрывистость смеси пигментов, г/м² — средняя по массе, без наполнителей."""
    return mass_averaged((p.mass, p.hiding) for p in pigment_parts(components, fillers=False))


def film_hiding(components: Sequence[Component], mode: SolidsMode = SolidsMode.ALL) -> Tuple[Decimal, Decimal]:
    """(11.1, 11.2) Укрывистость (сухой плёнки, мокрой плёнки), г/м².

    m_пиг — содержание пигментов в материале, %, относительно той же массы, что и м.д.н.в.
    """
    pigment_mass = sum((p.mass for p in pigment_parts(components, fillers=False)), ZERO)
    solids_mass = total_mass([c for c in components if counts_in_solids(c, mode)])
    if pigment_mass == 0 or solids_mass == 0:
        return ZERO, ZERO
    pigment_percent = pigment_mass * 100 / solids_mass
    hiding = pigment_hiding(components)
    dry = hiding * solids_percent(components, mode) / pigment_percent   # (11.1)
    wet = hiding * 100 / pigment_percent if dry else ZERO              # (11.2)
    return dry, wet


def philum(components: Sequence[Component]) -> Decimal:
    """Филум смеси пигментов Ф = Y·М/100 — средний по массе, без наполнителей."""
    parts = pigment_parts(components, fillers=False)
    return mass_averaged((p.mass, p.hiding * p.oil_absorption) for p in parts) / 100


# --- Сводный расчёт ------------------------------------------------------------------------------

@dataclass
class RecipeProperties:
    mass: Decimal = ZERO
    price: Decimal = ZERO
    solids: Decimal = ZERO            # м.д.н.в., %
    volume_solids: Decimal = ZERO     # об. доля нелетучих, %
    density: Decimal = ZERO           # расчётная плотность, г/см³
    degree_pigm: Decimal = ZERO       # степень пигментирования
    okp: Decimal = ZERO               # ОКП, %
    oil: Decimal = ZERO               # маслоёмкость, г/100 г
    const_pigm: Decimal = ZERO        # константа наполнения
    kokp: Decimal = ZERO              # КОКП, %
    okp_kokp: Decimal = ZERO          # Q = ОКП/КОКП, %
    hiding_pigm: Decimal = ZERO
    hiding_dry: Decimal = ZERO
    hiding_wet: Decimal = ZERO
    philum: Decimal = ZERO


@dataclass
class CalculationResult:
    properties: RecipeProperties
    errors: List[str] = field(default_factory=list)


def calculate(components: Sequence[Component], mode: SolidsMode = SolidsMode.ALL,
              price_k: Decimal = ONE, measured_density: Decimal = ZERO) -> CalculationResult:
    """Все характеристики рецептуры. Ошибка в одной формуле (например, плотность 0 у компонента)
    не мешает остальным: характеристика остаётся 0, а текст ошибки попадает в errors."""
    p = RecipeProperties(mass=total_mass(components))
    errors = []

    def step(error_text: str, func: Callable[[], None]):
        try:
            func()
        except Exception as e:  # ошибка в данных одного компонента не должна ронять весь расчёт
            logging.info(e, exc_info=True)
            errors.append(error_text)

    def set_hiding():
        p.hiding_pigm = pigment_hiding(components)
        p.hiding_dry, p.hiding_wet = film_hiding(components, mode)

    def set_cpvc():
        p.kokp = cpvc(components)
        p.okp_kokp = p.okp / p.kokp * 100 if p.kokp else ZERO

    def set_volume_solids():
        actual_density = measured_density if measured_density > 0 else p.density
        p.volume_solids = volume_solids_percent(components, actual_density)

    step("Ошибка в расчете цены. Переведите валюту в Руб.", lambda: setattr(p, "price", price(components, price_k)))
    step("Ошибка при расчете м.д.н.в.", lambda: setattr(p, "solids", solids_percent(components, mode)))
    step("Ошибка в расчете плотности", lambda: setattr(p, "density", density(components)))
    step("Ошибка в расчете степени пигм.", lambda: setattr(p, "degree_pigm", degree_of_pigmentation(components)))
    step("Ошибка в расчете ОКП", lambda: setattr(p, "okp", pvc(components)))
    step("Ошибка в расчете маслоемкости", lambda: setattr(p, "oil", oil_absorption(components)))
    p.const_pigm = p.oil * p.degree_pigm
    step("Ошибка в расчете укрывистости", set_hiding)
    step("Ошибка в расчете филума", lambda: setattr(p, "philum", philum(components)))
    step("Ошибка в расчете КОКП", set_cpvc)
    step("Ошибка в расчете об. доли нелетучих в-в", set_volume_solids)
    return CalculationResult(p, errors)


PROPERTY_NAMES = [f.name for f in fields(RecipeProperties)]
