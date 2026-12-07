"""Таблицы компонентов по ``ID`` (без Qt).

Окно лаборатории работает со строками по первичному ключу, а не по названию или менеджеру
(C-31, C-32): ``load_rows`` возвращает ``ID`` каждой строки, ``delete_rows`` удаляет по ``ID`` и
возвращает полную копию удалённых строк, которую ``restore_rows`` вставляет обратно (кнопка
«Отменить» в уведомлении).

Значения ``NULL`` из базы превращаются в пустые строки (C-39).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence

from common.settings import TABLE_DICT, get_category
from database import DB, check_table

PRODUCER = "Producer"
CATEGORY_TITLES = {table: title for title, table in TABLE_DICT.items()}


# Подписи из common.settings, которые в окнах показываются в исправленном виде (U-31)
LABEL_FIXES = {
    "Маслоемкость 1 рода, г/100г": "Маслоёмкость I рода, г/100 г",
    "E-Mail": "E-mail",
    "Масс.д.н.в.": "Масс. доля нелетучих",
    "Масс. д.н.в.": "Масс. доля нелетучих",
    "масс.д.н.в": "Масс. доля нелетучих",
    "Масс.д. пигм.": "Масс. доля пигмента",
    "Масс.д. ПО": "Масс. доля плёнкообразователя",
    "Пленкообразователи": "Плёнкообразователи",
}


def display_label(label: str) -> str:
    return LABEL_FIXES.get(label, label)


@dataclass(frozen=True)
class Column:
    """Колонка таблицы лаборатории (из описания категории в ``common.settings``)."""
    label: str
    name: str
    numeric: bool
    width: int


@dataclass
class Row:
    id: int
    values: List[str]
    hexcolor: str = ""


@dataclass
class Snapshot:
    """Копия удалённых строк: имена столбцов и сырые значения (как в файле базы)."""
    table: str
    columns: List[str]
    rows: List[tuple] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.rows)


def name_column(category: str) -> str:
    return "provider" if check_table(category) == PRODUCER else "name"


def category_title(category: str) -> str:
    return display_label(CATEGORY_TITLES.get(category, category))


def table_columns(category: str) -> List[Column]:
    """Колонки, которые показываются в таблице (у описания есть параметры отображения)."""
    result = []
    for item in get_category(category, gloval_check=False, table_view=True):
        label, column, _desc, numeric, _for_count, view = item
        result.append(Column(display_label(label), column, bool(numeric), int((view or {}).get("width", 100))))
    return result


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}".replace(".", ",")
    return str(value)


def load_rows(category: str, db: Optional[DB] = None) -> List[Row]:
    """Строки категории для таблицы: ``ID``, значения колонок ``table_columns`` и цвет."""
    db = db or DB()
    columns = [c.name for c in table_columns(category)]
    with_color = check_table(category) != PRODUCER
    spec = ["ID", *columns] + (["hexcolor"] if with_color else [])
    rows = []
    for raw in db.load_reactives(category, ", ".join(spec)):
        values = [_text(v) for v in raw[1:1 + len(columns)]]
        color = _text(raw[-1]) if with_color else ""
        rows.append(Row(int(raw[0]), values, color))
    return rows


def count_rows(category: str, db: Optional[DB] = None) -> int:
    db = db or DB()
    return len(db.load_reactives(category, "ID"))


def _connect(db: Optional[DB]) -> sqlite3.Connection:
    return (db or DB())._connect()


def delete_rows(category: str, ids: Iterable[int], db: Optional[DB] = None) -> Snapshot:
    """Удалить строки по ``ID`` одной транзакцией и вернуть их полную копию."""
    table = check_table(category)
    ids = [int(i) for i in ids]
    conn = _connect(db)
    try:
        cur = conn.execute(f"SELECT * FROM {table} LIMIT 0")
        columns = [d[0] for d in cur.description]
        snapshot = Snapshot(table, columns)
        if not ids:
            return snapshot
        marks = ", ".join("?" * len(ids))
        snapshot.rows = conn.execute(f"SELECT * FROM {table} WHERE ID IN ({marks})", ids).fetchall()
        conn.execute(f"DELETE FROM {table} WHERE ID IN ({marks})", ids)
        conn.commit()
        return snapshot
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def restore_rows(snapshot: Snapshot, db: Optional[DB] = None) -> List[int]:
    """Вернуть удалённые строки. Если ``ID`` уже занят новой записью, строка получает новый ``ID``.

    Возвращает ``ID`` восстановленных строк.
    """
    table = check_table(snapshot.table)
    conn = _connect(db)
    try:
        known = {r[1].lower(): r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}
        for name in snapshot.columns:
            if name.lower() not in known:
                raise ValueError(f"Недопустимый столбец {name!r} для таблицы {table}")
        quoted = ", ".join(f'"{c}"' for c in snapshot.columns)
        id_index = [c.lower() for c in snapshot.columns].index("id")
        quoted_other = ", ".join(f'"{c}"' for i, c in enumerate(snapshot.columns) if i != id_index)
        restored = []
        for row in snapshot.rows:
            try:
                conn.execute(f"INSERT INTO {table} ({quoted}) VALUES ({', '.join('?' * len(row))})", row)
                restored.append(int(row[id_index]))
            except sqlite3.IntegrityError:
                values = [v for i, v in enumerate(row) if i != id_index]
                cur = conn.execute(f"INSERT INTO {table} ({quoted_other}) "
                                   f"VALUES ({', '.join('?' * len(values))})", values)
                restored.append(int(cur.lastrowid))
        conn.commit()
        return restored
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_row(category: str, record_id: int, columns: Sequence[str], values: Sequence,
               db: Optional[DB] = None) -> bool:
    """Изменить строку по ``ID``. False — новое название или шифр уже заняты другой записью.

    ``LookupError`` — записи с таким ``ID`` больше нет. Первые значения — шифр и название (у
    поставщика — название компании), как в ``DB.new_insert_data``.
    """
    db = db or DB()
    table = check_table(category)
    conn = db._connect()
    db.conn, db.c = conn, conn.cursor()
    try:
        values = ["" if v is None else str(v) for v in values]
        if not db._check_update_unique(table, values, "id", int(record_id)):
            return False
        set_sql = db._set_sql(table, list(columns))
        cur = conn.execute(f"UPDATE {table} SET {set_sql} WHERE ID = ?", [*values, int(record_id)])
        if cur.rowcount == 0:
            raise LookupError(f"Запись {record_id} не найдена в {table}")
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        db.c.close()
        conn.close()


def record_names(category: str, ids: Sequence[int], db: Optional[DB] = None) -> List[str]:
    """Названия (у поставщиков — имена компаний) строк с данными ``ID``."""
    db = db or DB()
    column = name_column(category)
    result = []
    for record_id in ids:
        rows = db.search_records(column, category, (int(record_id),), "ID = ?")
        if rows:
            result.append(_text(rows[0][0]))
    return result
