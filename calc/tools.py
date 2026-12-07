"""Расчёты во вспомогательных окнах: (9) отвердитель, (10) сиккатив, (12) добавки,
(14) замена по маслоёмкости, (15) тарировочная кривая, (16) комбинированный расчёт."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable, List, Optional, Sequence, Tuple

from calc.components import ZERO, Additive, Component, Film, Filler, Pigment, PigmentPaste
from calc.recipe import binder_parts, pigment_parts


def additive_amount(components: Iterable[Component], dosage_percent: Decimal, on_dry_mass: bool = True) -> Decimal:
    """(12) Функциональная добавка: m = D·Σ m_i·w_i (или D·Σ m_i), D в %."""
    base = sum((c.dry_mass if on_dry_mass else c.mass for c in components), ZERO)
    return base * dosage_percent / 100


def siccative_amount(components: Iterable[Component], metal_dosage_percent: Decimal,
                     metal_content_percent: Decimal) -> Decimal:
    """(10.1) Сиккатив: m = Σ R·m_лак·w_лак / w_металла (R и w_металла в %)."""
    if metal_content_percent <= 0:
        raise ValueError("Не указана массовая доля металла в сиккативе")
    dry = sum((c.dry_mass for c in components), ZERO)
    return dry * metal_dosage_percent / metal_content_percent


def hardener_amount(resins: Iterable[Film], hardener_equivalent_weight: Decimal, k: Decimal,
                    hardener_solids: Decimal) -> Tuple[Decimal, List[str]]:
    """(9) Отвердитель в форме поставки: m = k·ЭМО·m_смолы(сух) / (ЭМС·w_отв).

    Возвращает (масса, названия смол, для которых расчёт невозможен — нет ЭМС или w_отв = 0).
    """
    total, failed = ZERO, []
    for resin in resins:
        if resin.equivalent_weight <= 0 or hardener_solids <= 0:
            failed.append(resin.name)
            continue
        total += k * resin.dry_mass * hardener_equivalent_weight / (resin.equivalent_weight * hardener_solids)
    return total, failed


def replacement_by_oil_absorption(old: Iterable[Component], new_oil_absorption: Decimal) -> Decimal:
    """(14) Масса нового пигмента/наполнителя с той же маслоёмкостью: Σ m·М_стар / М_нов."""
    if new_oil_absorption <= 0:
        raise ValueError("Маслоёмкость нового компонента не указана")
    return sum((c.mass * c.oil_absorption for c in old), ZERO) / new_oil_absorption


# --- Расчёт рецептуры по тарировочной кривой ------------------------------------------------------

@dataclass
class RecipeLine:
    name: str
    mass: Decimal
    component: Optional[Component] = None   # None — «Наполнители» без конкретного компонента


@dataclass
class CurveRecipe:
    degree_pigm: Decimal                    # новая степень пигментирования
    lines: List[RecipeLine]
    # Сколько плёнкообразователя добавить к готовому образцу исходной рецептуры (пусто, если нельзя)
    binder_additions: List[RecipeLine]


def _scale_binders(components: Sequence[Component], binder_dry_mass: Decimal) -> List[RecipeLine]:
    """Распределить сухую массу плёнкообразователей пропорционально исходным сухим массам
    и пересчитать на форму поставки (плёнкообразователи и пластификаторы)."""
    binders = [c for c in components if isinstance(c, Film) or (isinstance(c, Additive) and c.is_plasticizer)]
    old_dry = sum((c.dry_mass for c in binders), ZERO)
    if old_dry == 0:
        raise ValueError("В рецептуре нет плёнкообразователей с указанной м.д.н.в. — "
                         "не на что пересчитать связующее")
    return [RecipeLine(c.name, c.mass * binder_dry_mass / old_dry, c) for c in binders]


def _paste_film_mass(lines: Iterable[RecipeLine]) -> Decimal:
    return sum((line.mass * line.component.film_fraction
                for line in lines if isinstance(line.component, PigmentPaste)), ZERO)


def curve_recipe(components: Sequence[Component], solids_percent: Decimal, oil_absorption: Decimal,
                 curve_degree_pigm: Decimal, curve_oil_absorption: Decimal) -> CurveRecipe:
    """(15) Рецептура на 100 г по точке тарировочной кривой.

    К_н = П_тар·М_тар; П_нов = К_н / М_см; пигменты и наполнители — П_нов·W/(1+П_нов),
    в пропорциях исходной рецептуры; плёнкообразователи — по сухой массе.
    """
    if oil_absorption <= 0:
        raise ValueError("Текущая маслоемкость рецептуры равна 0")
    degree = curve_degree_pigm * curve_oil_absorption / oil_absorption
    pigments_mass = degree * solids_percent / (1 + degree)

    parts = pigment_parts(components)
    old_pigments_mass = sum((p.mass for p in parts), ZERO)
    if old_pigments_mass == 0:
        raise ValueError("В рецептуре нет пигментов и наполнителей")
    pigment_lines = [RecipeLine(p.component.name, p.component.mass * pigments_mass / old_pigments_mass, p.component)
                     for p in parts]

    binder_dry = solids_percent - pigments_mass - _paste_film_mass(pigment_lines)
    binder_lines = _scale_binders(components, binder_dry)

    additions = [RecipeLine(line.name, old_pigments_mass * line.mass / pigments_mass - line.component.mass,
                            line.component) for line in binder_lines]
    if not all(a.mass > 0 for a in additions):
        additions = []
    return CurveRecipe(degree, pigment_lines + binder_lines, additions)


def combined_recipe(components: Sequence[Component], pigment_hiding: Decimal, solids_percent: Decimal,
                    wet_hiding: Decimal, curve_degree_pigm: Decimal, curve_oil_absorption: Decimal) -> CurveRecipe:
    """(16) Комбинированный расчёт: пигменты — по укрывистости, наполнители — по тарировочной кривой.

    m_пиг = 100·Y_пиг / Y_лкм; П_нов = П_тар·М_тар / М_пиг; m_нап = П_нов·W/(1+П_нов) − m_пиг.
    Два наполнителя смешиваются так, чтобы их маслоёмкость была равна М_пиг.
    """
    if wet_hiding <= 0:
        raise ValueError("Не указана требуемая укрывистость")
    pigments_mass = pigment_hiding * 100 / wet_hiding

    parts = pigment_parts(components, fillers=False)
    old_pigments_mass = sum((p.mass for p in parts), ZERO)
    if old_pigments_mass == 0:
        raise ValueError("В рецептуре нет пигментов")
    lines = [RecipeLine(p.component.name, p.component.mass * pigments_mass / old_pigments_mass, p.component)
             for p in parts]
    pigments_oil = sum((p.mass * p.oil_absorption for p in parts), ZERO) / old_pigments_mass
    if pigments_oil <= 0:
        raise ValueError("У пигментов рецептуры не указана маслоёмкость")

    degree = curve_degree_pigm * curve_oil_absorption / pigments_oil
    fillers_mass = degree * solids_percent / (1 + degree) - pigments_mass
    fillers = [c for c in components if isinstance(c, Filler)]
    if len(fillers) == 2:
        first, second = fillers
        if first.oil_absorption == second.oil_absorption:
            raise ValueError(f"У наполнителей «{first.name}» и «{second.name}» одинаковая маслоёмкость — "
                             "их соотношение не определить; оставьте один наполнитель")
        first_mass = fillers_mass * (pigments_oil - second.oil_absorption) / (
                first.oil_absorption - second.oil_absorption)
        lines += [RecipeLine(first.name, first_mass, first), RecipeLine(second.name, fillers_mass - first_mass, second)]
    elif len(fillers) == 1:
        lines.append(RecipeLine(fillers[0].name, fillers_mass, fillers[0]))
    else:
        lines.append(RecipeLine("Наполнители", fillers_mass))

    binder_dry = solids_percent - pigments_mass - fillers_mass - _paste_film_mass(lines)
    lines += _scale_binders(components, binder_dry)
    return CurveRecipe(degree, lines, [])


# Рекомендуемая дозировка металла, % на сухой остаток алкида (таблица к формуле 10.1)
SICCATIVE_METAL_DOSAGE = {
    "Кобальт": "0,03–0,05", "Марганец": "0,02–0,04", "Свинец": "0,06–0,08", "Ванадий": "0,02–0,07",
    "Цирконий": "0,08–0,15", "Железо": "0,02–0,05", "Церий": "0,10–0,20", "Кальций": "0,05–2,00",
    "Алюминий": "0,20–1,00", "Редкоземельные (La, Nd, Ce)": "0,10–0,30", "Висмут": "0,02–0,10",
    "Стронций": "0,10–0,50", "Барий": "0,10–0,25", "Литий": "0,01–0,02", "Цинк": "0,05–0,25",
}
ANTISKIN_FRACTION = Decimal("0.1")  # (10.2) антиплёнка — 10 % от массы сиккатива
