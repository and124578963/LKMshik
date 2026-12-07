"""Модель таблицы лаборатории и прокси сортировки/поиска.

Строки модели знают свой ``ID`` (``ID_ROLE``), поэтому действия над выделением не зависят от
сортировки и поиска (C-31): окно переводит индексы прокси в исходные через ``mapToSource`` и
берёт ``ID`` из исходной модели. Пустая категория — 0 строк, без фиктивной пустой строки (C-33).
"""
from __future__ import annotations

import re
from typing import List, Optional

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt

from common import theme
from windows.lab import store
from windows.lab.widgets import swatch_pixmap

ID_ROLE = Qt.ItemDataRole.UserRole + 1
SORT_ROLE = Qt.ItemDataRole.UserRole + 2
COLOR_ROLE = Qt.ItemDataRole.UserRole + 3

_NUMBER_RE = re.compile(r"^\s*-?\d+(?:[.,]\d+)?\s*$")


def as_number(text) -> Optional[float]:
    if text is None:
        return None
    text = str(text)
    if not _NUMBER_RE.match(text):
        return None
    return float(text.replace(",", "."))


class ComponentsTableModel(QAbstractTableModel):
    """Строки категории: ``store.Row`` (``ID``, значения, цвет)."""

    def __init__(self, category: str, rows: Optional[List[store.Row]] = None, parent=None):
        super().__init__(parent)
        self.category = category
        self.columns = store.table_columns(category)
        self.labels = [c.label for c in self.columns]
        self.name_index = [c.name for c in self.columns].index(store.name_column(category))
        self.rows: List[store.Row] = list(rows or [])
        self._swatches = {}
        theme.manager().changed.connect(self._on_theme)

    # ---------------------------------------------------------------- данные

    def set_rows(self, rows: List[store.Row]) -> None:
        self.beginResetModel()
        self.rows = list(rows)
        self._swatches.clear()
        self.endResetModel()

    def row_id(self, row: int) -> int:
        return self.rows[row].id

    def row_name(self, row: int) -> str:
        return self.rows[row].values[self.name_index]

    def find_row(self, record_id: int) -> int:
        for i, row in enumerate(self.rows):
            if row.id == record_id:
                return i
        return -1

    def value(self, row: int, label: str) -> str:
        return self.rows[row].values[self.labels.index(label)]

    def _on_theme(self, *_):
        self._swatches.clear()
        if self.rows:
            self.dataChanged.emit(self.index(0, self.name_index), self.index(len(self.rows) - 1, self.name_index),
                                  [Qt.ItemDataRole.DecorationRole])

    # ---------------------------------------------------------------- Qt API

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return self.labels[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                align = Qt.AlignmentFlag.AlignRight if self.columns[section].numeric else Qt.AlignmentFlag.AlignLeft
                return int(align | Qt.AlignmentFlag.AlignVCenter)
        elif role == Qt.ItemDataRole.DisplayRole:
            return str(section + 1)
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        column = self.columns[index.column()]
        value = row.values[index.column()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return value
        if role == ID_ROLE:
            return row.id
        if role == COLOR_ROLE:
            return row.hexcolor
        if role == SORT_ROLE:
            number = as_number(value) if column.numeric else None
            # числа раньше текста, пустые — в конце
            if number is not None:
                return (0, number, "")
            return (1 if value.strip() else 2, 0.0, value.casefold())
        if role == Qt.ItemDataRole.TextAlignmentRole:
            align = Qt.AlignmentFlag.AlignRight if column.numeric else Qt.AlignmentFlag.AlignLeft
            return int(align | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.DecorationRole and index.column() == self.name_index and row.hexcolor:
            key = row.hexcolor
            if key not in self._swatches:
                self._swatches[key] = swatch_pixmap(key)
            return self._swatches[key]
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable


class ComponentsProxyModel(QSortFilterProxyModel):
    """Поиск по всем колонкам без учёта регистра; сортировка «по-человечески» (числа как числа)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setFilterKeyColumn(-1)
        self.setSortRole(SORT_ROLE)
        self.setDynamicSortFilter(True)
        self._needle = ""

    def set_search(self, text: str) -> None:
        needle = " ".join(str(text or "").split()).casefold()
        if hasattr(self, "beginFilterChange"):  # Qt ≥ 6.10
            self.beginFilterChange()
            self._needle = needle
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
        else:
            self._needle = needle
            self.invalidateFilter()

    @property
    def search_text(self) -> str:
        return self._needle

    def filterAcceptsRow(self, source_row, source_parent):
        if not self._needle:
            return True
        model = self.sourceModel()
        for column in range(model.columnCount()):
            value = model.index(source_row, column, source_parent).data(Qt.ItemDataRole.DisplayRole)
            if value and self._needle in str(value).casefold():
                return True
        return False

    def lessThan(self, left, right):
        a, b = left.data(SORT_ROLE), right.data(SORT_ROLE)
        if a is None or b is None:
            return super().lessThan(left, right)
        return a < b
