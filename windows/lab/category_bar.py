"""Боковая панель лаборатории: категории со значками и количеством, импорт и настройки хранилища."""
from __future__ import annotations

from typing import Dict

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import theme
from common.settings import TABLE_DICT
from windows.lab.store import display_label
from windows.lab.widgets import Separator, set_themed_icon, tinted_icon

CATEGORY_ICONS = {
    "Solvents": "solvent.png", "Pigments": "pigment.png", "PigmPast": "pigm_past.png",
    "Fillers": "filler.png", "Films": "film.png", "Additives": "additive.png",
    "Hardener": "hardener.png", "Producer": "warehouse.png",
}
CATEGORY_ROLE = Qt.ItemDataRole.UserRole + 1
COUNT_ROLE = Qt.ItemDataRole.UserRole + 2
HEADER_ROLE = Qt.ItemDataRole.UserRole + 3


class _CountDelegate(QtWidgets.QStyledItemDelegate):
    """Пункт категории + количество справа; заголовки разделов — мелкие прописные."""

    def paint(self, painter, option, index):
        if index.data(HEADER_ROLE):
            painter.save()
            font = QtGui.QFont(option.font)
            font.setPixelSize(theme.type_px("caption"))
            font.setWeight(QtGui.QFont.Weight.DemiBold)
            font.setLetterSpacing(QtGui.QFont.SpacingType.PercentageSpacing, 108)
            painter.setFont(font)
            painter.setPen(theme.color("text2"))
            rect = option.rect.adjusted(15, 0, -12, -4)
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom),
                             str(index.data(Qt.ItemDataRole.DisplayRole)).upper())
            painter.restore()
            return
        super().paint(painter, option, index)
        count = index.data(COUNT_ROLE)
        if count is None:
            return
        painter.save()
        painter.setPen(theme.color("text2"))
        painter.drawText(option.rect.adjusted(0, 0, -14, 0),
                         int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), str(count))
        painter.restore()

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        if index.data(HEADER_ROLE):
            return QtCore.QSize(size.width(), 34)
        return QtCore.QSize(size.width(), max(size.height(), 36))


class CategoryBar(QtWidgets.QFrame):
    """Сайдбар: ``category_selected(str)``, ``import_requested``, ``settings_requested``."""

    category_selected = QtCore.Signal(str)
    import_requested = QtCore.Signal()
    settings_requested = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        theme.set_role(self, "sidebar")
        self.setMinimumWidth(200)
        self.setMaximumWidth(260)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 16, 8, 8)
        layout.setSpacing(8)

        title = QtWidgets.QLabel("Моя лаборатория", self)
        theme.set_role(title, "title")
        title.setContentsMargins(8, 0, 0, 4)
        layout.addWidget(title)

        self.list = QtWidgets.QListWidget(self)
        self.list.setObjectName("categories")
        theme.set_role(self.list, "sidebar-list")
        self.list.setItemDelegate(_CountDelegate(self.list))
        self.list.setIconSize(QtCore.QSize(16, 16))
        self.list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setAccessibleName("Категории компонентов")
        self.items: Dict[str, QtWidgets.QListWidgetItem] = {}
        self._add_header("Категории")
        for title_text, category in TABLE_DICT.items():
            if category == "Producer":
                self._add_header("Справочники")
            item = QtWidgets.QListWidgetItem(display_label(title_text))
            item.setData(CATEGORY_ROLE, category)
            item.setSizeHint(QtCore.QSize(0, 36))
            self.list.addItem(item)
            self.items[category] = item
        self.list.currentItemChanged.connect(self._on_current)
        layout.addWidget(self.list, 1)

        layout.addWidget(Separator(Qt.Orientation.Horizontal, self))

        self.import_btn = QtWidgets.QToolButton(self)
        self.import_btn.setText("Импорт из Excel…")
        self.settings_btn = QtWidgets.QToolButton(self)
        self.settings_btn.setText("Хранилище и настройки")
        for btn, icon in ((self.import_btn, "add_iter.png"), (self.settings_btn, "setting.png")):
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            set_themed_icon(btn, icon, "text2", 16)
            row = QtWidgets.QHBoxLayout()
            row.setContentsMargins(4, 0, 0, 0)
            row.addWidget(btn)
            row.addStretch(1)
            layout.addLayout(row)
        self.import_btn.setToolTip("Загрузить компоненты из файла Excel по шаблону")
        self.settings_btn.setToolTip("Где хранится база компонентов, выбор другого файла базы")
        self.import_btn.clicked.connect(self.import_requested)
        self.settings_btn.clicked.connect(self.settings_requested)

        theme.manager().changed.connect(self._update_icons)
        self._update_icons()

    def _add_header(self, text: str) -> None:
        item = QtWidgets.QListWidgetItem(text)
        item.setData(HEADER_ROLE, True)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        item.setSizeHint(QtCore.QSize(0, 34))
        self.list.addItem(item)

    def _update_icons(self, *_):
        for category, item in self.items.items():
            _bg, fg = theme.category_colors(category)
            item.setIcon(tinted_icon(CATEGORY_ICONS[category], fg, 16))

    def _on_current(self, current, _previous):
        if current is not None and current.data(CATEGORY_ROLE):
            self.category_selected.emit(current.data(CATEGORY_ROLE))

    def select(self, category: str) -> None:
        """Выделить категорию без повторного сигнала, если она уже выбрана."""
        item = self.items[category]
        if self.list.currentItem() is not item:
            with QtCore.QSignalBlocker(self.list):
                self.list.setCurrentItem(item)

    def set_count(self, category: str, count) -> None:
        self.items[category].setData(COUNT_ROLE, count)

    def current(self) -> str:
        item = self.list.currentItem()
        return item.data(CATEGORY_ROLE) if item is not None else ""
