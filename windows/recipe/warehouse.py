"""Списание компонентов рецептуры со склада (C-03), без Qt.

Компонент ищется так же, как его распознаёт окно рецептуры: точное название без учёта регистра
(``component_loader.EXACT_NAME``), и списывается **по ID найденной записи** — значит, списывается
ровно то, что прочитано. Все изменения — в одной транзакции: либо списано всё, либо ничего.
Для отмены возвращаются прежние значения остатков (``undo``).
"""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Tuple

from calc.numbers import normalize_number
from database import DB, check_table
from windows.recipe.ops import parse_number


@dataclass
class Change:
    table: str
    row_id: int
    name: str
    old_raw: object          # значение как в базе (для отмены)
    old: Decimal
    new: Decimal


@dataclass
class WriteOffPlan:
    changes: List[Change] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)       # нельзя списать: нет в базе, нечисловой остаток
    shortages: List[str] = field(default_factory=list)    # не хватает на складе

    @property
    def ok(self) -> bool:
        return not self.errors and not self.shortages and bool(self.changes)


def _decode(db: DB, value):
    """Значение из базы как текст (старые версии DB шифровали значения — тогда есть db._decode)."""
    decode = getattr(db, "_decode", None)
    return decode(value) if decode is not None else value


def _encode(db: DB, value):
    encode = getattr(db, "_encode", None)
    return encode(value) if encode is not None else value


def _select(conn, db: DB, table: str, name: str):
    # То же сравнение, что и при распознавании компонента в окне (component_loader.EXACT_NAME)
    cursor = conn.execute(f"SELECT ID, Name, warehouse FROM {table} WHERE LOWER(DECODE(Name)) = LOWER(?)",
                          (name.strip(),))
    return [(row[0], _decode(db, row[1]), row[2]) for row in cursor.fetchall()]


def plan_write_off(lines: Iterable[Tuple[str, str, object]], db: Optional[DB] = None) -> WriteOffPlan:
    """Что изменится на складе. ``lines`` — (категория, название, масса) строк рецептуры."""
    db = db or DB()
    plan = WriteOffPlan()
    found: Dict[Tuple[str, int], Change] = {}
    conn = db._connect()
    try:
        for category, name, mass in lines:
            if not category or not str(name).strip():
                continue
            table = check_table(category)
            try:
                mass = parse_number(mass) or Decimal(0)
            except ValueError:
                plan.errors.append(f"«{name}»: масса «{mass}» — не число")
                continue
            rows = _select(conn, db, table, name)
            if not rows:
                plan.errors.append(f"«{name}» не найден в «Моей лаборатории»")
                continue
            if len(rows) > 1:
                plan.errors.append(f"«{name}»: в базе несколько компонентов с таким названием")
                continue
            row_id, real_name, raw = rows[0]
            key = (table, row_id)
            if key not in found:
                text = _decode(db, raw)
                try:
                    stock = parse_number("" if text is None else text) or Decimal(0)
                except ValueError:
                    plan.errors.append(f"«{real_name}»: остаток «{text}» — не число")
                    continue
                found[key] = Change(table, row_id, real_name, raw, stock, stock)
            found[key].new -= mass
    finally:
        conn.close()
    plan.changes = list(found.values())
    plan.shortages = [f"«{c.name}»: на складе {normalize_number(c.old)} г, нужно {normalize_number(c.old - c.new)} г"
                      for c in plan.changes if c.new < 0]
    return plan


def _write(db: DB, values: List[Tuple[str, int, object]]) -> None:
    conn = db._connect()
    try:
        with conn:   # одна транзакция: исключение → ROLLBACK
            for table, row_id, value in values:
                cursor = conn.execute(f"UPDATE {check_table(table)} SET warehouse=? WHERE ID=?", (value, row_id))
                if cursor.rowcount != 1:
                    raise RuntimeError(f"Запись {table}#{row_id} не найдена — склад не изменён")
    finally:
        conn.close()


def apply(plan: WriteOffPlan, db: Optional[DB] = None) -> List[Tuple[str, int, object]]:
    """Списать (всё или ничего). Возвращает данные для :func:`undo`."""
    if not plan.ok:
        raise ValueError("Списание невозможно: " + "; ".join(plan.errors + plan.shortages or ["нечего списывать"]))
    db = db or DB()
    _write(db, [(c.table, c.row_id, _encode(db, normalize_number(c.new))) for c in plan.changes])
    return [(c.table, c.row_id, c.old_raw) for c in plan.changes]


def undo(undo_data: List[Tuple[str, int, object]], db: Optional[DB] = None) -> None:
    """Вернуть остатки, какими они были до списания."""
    _write(db or DB(), undo_data)
