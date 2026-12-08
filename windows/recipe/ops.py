"""Чистые операции над составом рецептуры (без Qt): форматирование чисел, пересчёт масс,
доведение растворителем, безопасное имя файла.

Строки состава здесь — список ``(название, масса-строка, категория)``; ``None`` вместо строки —
комментарий (не участвует).
"""
import os
import re
from decimal import Decimal, InvalidOperation
from typing import List, Optional, Sequence, Tuple

from calc.numbers import normalize_number

Row = Optional[Tuple[str, str, str]]

DASH = "—"


def fmt(value, digits: int = 2) -> str:
    """Единый формат чисел интерфейса (U-13): десятичная запятая, ``digits`` знаков; None → «—»."""
    if value is None:
        return DASH
    try:
        value = Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError):
        return DASH
    if not value.is_finite():
        return DASH
    if digits == 2:
        return normalize_number(value)
    quant = Decimal(1).scaleb(-digits)
    return str(value.quantize(quant, "ROUND_HALF_EVEN")).replace(".", ",")


def fmt_mass(value) -> str:
    """Масса для поля ввода: до 3 знаков, без лишних нулей («19,414», «5», «0,004»)."""
    value = Decimal(str(value)).quantize(Decimal("0.001"), "ROUND_HALF_EVEN")
    if value == 0:
        return "0"
    text = format(value.normalize(), "f")
    return text.replace(".", ",")


def parse_number(text) -> Optional[Decimal]:
    """«1,5» / «1.5» / « 2 » → Decimal; пустое → None; некорректное → ValueError."""
    if isinstance(text, Decimal):
        return text
    text = str(text).replace(",", ".").replace(" ", "").replace(" ", "").strip()
    if text == "":
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"«{text}» — не число") from None
    if not value.is_finite():
        raise ValueError("Не число")
    return value


def _mass(text) -> Optional[Decimal]:
    try:
        return parse_number(text)
    except ValueError:
        return None


def rescale(masses: Sequence, new_total) -> List[Optional[Decimal]]:
    """Пересчитать массы пропорционально на новую сумму (C-09).

    ``masses`` — строки/Decimal; пустые и нечисловые остаются None (строка не меняется).
    :raises ValueError: сумма указанных масс равна 0 или новая масса ≤ 0.
    """
    new_total = Decimal(str(new_total))
    if new_total <= 0:
        raise ValueError("Новая масса должна быть больше 0")
    values = [_mass(m) for m in masses]
    total = sum((v for v in values if v is not None), Decimal(0))
    if total == 0:
        raise ValueError("Сумма масс компонентов равна 0 — пересчитывать нечего")
    return [None if v is None else v * new_total / total for v in values]


def add_solvent(rows: Sequence[Row], goal_mass, solvent_category: str = "Solvents") \
        -> List[Optional[Decimal]]:
    """Довести рецептуру растворителями до массы ``goal_mass`` (C-09).

    Растворители (категория ``solvent_category``) делят недостающую массу пропорционально своим
    массам (если все пустые/нулевые — поровну). Возвращает новые массы для строк-растворителей
    и None для остальных строк.
    :raises ValueError: нет растворителей или масса без растворителей уже больше цели.
    """
    goal_mass = Decimal(str(goal_mass))
    other = Decimal(0)
    solvents = []
    for i, row in enumerate(rows):
        if row is None:
            continue
        _name, mass, category = row
        value = _mass(mass)
        if category == solvent_category:
            solvents.append((i, value or Decimal(0)))
        elif category and value is not None:
            other += value
    if not solvents:
        raise ValueError("В рецептуре нет растворителей (компонентов категории «Растворители»)")
    need = goal_mass - other
    if need < 0:
        raise ValueError(f"Масса компонентов без растворителей ({fmt(other)} г) уже больше {fmt(goal_mass)} г")
    result: List[Optional[Decimal]] = [None] * len(rows)
    current = sum((v for _, v in solvents), Decimal(0))
    for i, value in solvents:
        result[i] = value * need / current if current else need / len(solvents)
    return result


_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def safe_filename(name: str, default: str = "Рецептура") -> str:
    """Имя файла из названия рецептуры (C-08): без разделителей пути и запрещённых в Windows символов."""
    name = _BAD_CHARS.sub("_", str(name)).strip().strip(".").replace(" ", "_")
    name = os.path.basename(name)
    return name or default
