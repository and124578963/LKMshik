"""Импорт компонентов из Excel (C-35, без Qt).

* Лист сопоставляется с категорией **по названию** («Растворители», «Пигменты», … или ключ таблицы
  ``Solvents``), регистр, «ё» и лишние пробелы не важны. Неизвестные листы попадают в отчёт.
* Столбцы читаются по порядку, как в шаблоне ``import.xlsx``: параметры категории из
  ``common.settings``, затем «Заметки», затем паспорт безопасности (у поставщиков паспорта нет).
  Проверяются заголовки первых столбцов и что столбцов не больше, чем ожидается.
* Числа приводятся к виду «1,25» только в числовых столбцах; шифр и название не меняются («007»
  остаётся «007»).
* Запись — транзакциями (``DB.import_rows``: лист целиком или ничего; без него — весь файл одной
  транзакцией). Повторы (такое название или шифр уже есть) пропускаются и перечисляются в отчёте.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from common.settings import PASSPORT, TABLE_DICT, get_category
from database import DB, check_table

PRODUCER = "Producer"
PRODUCER_COLUMNS = [("Поставщик", "provider", 0), ("Менеджер", "manager", 0), ("Телефон", "phone", 0),
                    ("E-mail", "email", 0), ("Сайт", "site", 0)]


def _norm(text) -> str:
    return " ".join(str(text or "").replace("ё", "е").replace("Ё", "Е").split()).lower().rstrip(".")


_SHEETS = {}
for _title, _table in TABLE_DICT.items():
    _SHEETS[_norm(_title)] = _table
    _SHEETS[_norm(_table)] = _table


def category_for_sheet(sheet: str) -> Optional[str]:
    return _SHEETS.get(_norm(sheet))


def expected_columns(category: str) -> List[Tuple[str, str, bool]]:
    """(подпись, столбец базы, числовой) в порядке столбцов шаблона."""
    table = check_table(category)
    if table == PRODUCER:
        cols = [(label, column, bool(numeric)) for label, column, numeric in PRODUCER_COLUMNS]
        return cols + [("Заметки", "note", False)]
    cols = [(item[0], item[1], bool(item[3])) for item in get_category(table, gloval_check=False)]
    cols.append(("Заметки", "note", False))
    cols += [(label, column, False) for label, column, _ in PASSPORT]
    return cols


def normalize_number(value: str) -> str:
    """«0.880» → «0,88»; «5.0» → «5»; не число — без изменений."""
    text = str(value).strip()
    try:
        number = float(text.replace(",", "."))
    except ValueError:
        return text
    if math.isnan(number) or math.isinf(number):
        return text
    if number == int(number) and abs(number) < 1e15:
        return str(int(number))
    return repr(number).replace(".", ",")


@dataclass
class ImportReport:
    added: Dict[str, int] = field(default_factory=dict)       # лист → сколько добавлено
    skipped: List[str] = field(default_factory=list)          # «Лист: название — причина»
    sheet_errors: List[str] = field(default_factory=list)     # листы, которые не загружены

    @property
    def total(self) -> int:
        return sum(self.added.values())

    def text(self) -> str:
        lines = [f"Добавлено компонентов: {self.total}."]
        lines += [f"• {sheet}: {n}" for sheet, n in self.added.items() if n]
        if self.sheet_errors:
            lines.append("")
            lines.append("Не загружены листы:")
            lines += [f"• {e}" for e in self.sheet_errors]
        if self.skipped:
            lines.append("")
            lines.append(f"Пропущено строк: {len(self.skipped)}")
            lines += [f"• {s}" for s in self.skipped[:30]]
            if len(self.skipped) > 30:
                lines.append(f"… и ещё {len(self.skipped) - 30}")
        return "\n".join(lines)


def _check_headers(category: str, headers: List[str]) -> Optional[str]:
    expected = expected_columns(category)
    if len(headers) > len(expected):
        return f"столбцов {len(headers)}, ожидается не больше {len(expected)}"
    first = [_norm(h) for h in headers[:2]]
    if check_table(category) == PRODUCER:
        if not first or first[0] != "поставщик":
            return "первый столбец должен называться «Поставщик»"
    elif first != ["шифр", "название"]:
        return "первые столбцы должны называться «Шифр» и «Название»"
    return None


def read_workbook(path: str) -> Dict[str, Tuple[List[str], List[List[str]]]]:
    """Лист → (заголовки, строки); все значения — строки, пустые ячейки — ''."""
    import pandas as pd
    sheets = pd.read_excel(path, sheet_name=None, dtype=str)
    result = {}
    for sheet, frame in sheets.items():
        frame = frame.fillna("")
        headers = [str(h) for h in frame.columns]
        rows = [[str(v).strip() for v in row] for row in frame.itertuples(index=False, name=None)]
        rows = [r for r in rows if any(r)]
        result[str(sheet)] = (headers, rows)
    return result


def _prepare(workbook, report: ImportReport):
    """Листы → (лист, категория, столбцы, строки значений, названия строк); пустые названия — в отчёт."""
    result = []
    for sheet, (headers, rows) in workbook.items():
        category = category_for_sheet(sheet)
        if category is None:
            report.sheet_errors.append(f"{sheet}: неизвестная категория")
            continue
        problem = _check_headers(category, headers)
        if problem:
            report.sheet_errors.append(f"{sheet}: {problem}")
            continue
        columns = expected_columns(category)[:len(headers)]
        prepared, titles = [], []
        for row in rows:
            values = [normalize_number(v) if numeric and v else v for v, (_, _, numeric) in zip(row, columns)]
            values += [""] * (len(columns) - len(values))
            title = values[0] if category == PRODUCER else (values[1] or values[0])
            if category != PRODUCER and not values[1]:
                report.skipped.append(f"{sheet}: строка без названия ({title or '—'})")
                continue
            if not title:
                report.skipped.append(f"{sheet}: строка без названия")
                continue
            prepared.append(values)
            titles.append(title)
        result.append((sheet, category, [c for _, c, _ in columns], prepared, titles))
    return result


def import_rows(workbook: Dict[str, Tuple[List[str], List[List[str]]]], db: Optional[DB] = None) -> ImportReport:
    """Добавить строки ``workbook`` (см. ``read_workbook``) в базу.

    Если в ``database.DB`` есть ``import_rows`` (транзакция на лист), используется он; иначе —
    одна транзакция на весь файл через соединение ``DB``.
    """
    db = db or DB()
    report = ImportReport()
    sheets = _prepare(workbook, report)
    if hasattr(db, "import_rows"):
        for sheet, category, columns, rows, titles in sheets:
            skipped = db.import_rows(category, ", ".join(columns), rows)
            for i in skipped:
                report.skipped.append(f"{sheet}: {titles[i]} — такое название или шифр уже есть")
            report.added[sheet] = len(rows) - len(skipped)
        return report
    encode = getattr(db, "_encode", lambda v: v)
    conn = db._connect()
    db.conn, db.c = conn, conn.cursor()
    try:
        for sheet, category, columns, rows, titles in sheets:
            column_sql = db._columns_sql(category, columns)
            marks = ", ".join("?" * len(columns))
            added = 0
            for values, title in zip(rows, titles):
                if not db.check_unique(list(values[0:2]), category):
                    report.skipped.append(f"{sheet}: {title} — такое название или шифр уже есть")
                    continue
                db.c.execute(f"INSERT INTO {check_table(category)} ({column_sql}) VALUES ({marks})",
                             [encode(v) for v in values])
                added += 1
            report.added[sheet] = added
        conn.commit()
        return report
    except Exception:
        conn.rollback()
        logging.error("Импорт из Excel отменён", exc_info=True)
        raise
    finally:
        db.c.close()
        conn.close()


def import_file(path: str, db: Optional[DB] = None) -> ImportReport:
    return import_rows(read_workbook(path), db)
