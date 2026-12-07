"""Панель сведений о выбранном компоненте (справа от таблицы, по макету docs/ux/mockups/reagents.html)."""
from __future__ import annotations

from typing import Optional

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from common import theme
from windows.lab.links import safe_url, open_url
from windows.lab.table_model import ComponentsTableModel
from windows.lab.usages import plural
from windows.lab.widgets import set_themed_icon, swatch_pixmap

SINGULAR = {
    "Solvents": "Растворитель", "Pigments": "Пигмент", "PigmPast": "Пигментная паста",
    "Fillers": "Наполнитель", "Films": "Плёнкообразователь", "Additives": "Функц. добавка",
    "Hardener": "Отвердитель", "Producer": "Поставщик",
}


class DetailsPanel(QtWidgets.QFrame):
    """Сведения о выбранной строке; сигналы ``edit_requested`` и ``delete_requested``."""

    edit_requested = QtCore.Signal()
    delete_requested = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("details")
        theme.set_role(self, "page")
        self.setMinimumWidth(260)
        self.setMaximumWidth(340)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(12)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(8)
        self.swatch = QtWidgets.QLabel(self)
        self.swatch.setFixedSize(20, 20)
        head.addWidget(self.swatch)
        self.title = QtWidgets.QLabel(self)
        theme.set_role(self.title, "heading")
        self.title.setWordWrap(True)
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        head.addWidget(self.title, 1)
        self.badge = QtWidgets.QLabel(self)
        theme.set_role(self.badge, "badge")
        head.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(head)

        self.scroll = QtWidgets.QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QtWidgets.QWidget()
        theme.set_role(body, "page")
        self.form = QtWidgets.QFormLayout(body)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setHorizontalSpacing(12)
        self.form.setVerticalSpacing(8)
        self.form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)

        self.hint = QtWidgets.QLabel("Выберите компонент в таблице, чтобы увидеть сведения.", self)
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme.set_props(self.hint, tone="secondary")
        outer.addWidget(self.hint, 1)

        buttons = QtWidgets.QHBoxLayout()
        buttons.setSpacing(8)
        self.edit_btn = QtWidgets.QPushButton("Редактировать", self)
        theme.set_variant(self.edit_btn, "primary")
        set_themed_icon(self.edit_btn, "edit.png", "onAccent", 16)
        self.edit_btn.setToolTip("Открыть карточку компонента (Enter)")
        self.edit_btn.clicked.connect(self.edit_requested)
        buttons.addWidget(self.edit_btn, 1)
        self.delete_btn = QtWidgets.QPushButton(self)
        theme.set_variant(self.delete_btn, "danger")
        set_themed_icon(self.delete_btn, "del.png", "danger", 16)
        self.delete_btn.setToolTip("Удалить выбранное (Delete)")
        self.delete_btn.setAccessibleName("Удалить")
        self.delete_btn.clicked.connect(self.delete_requested)
        buttons.addWidget(self.delete_btn)
        outer.addLayout(buttons)
        for btn in (self.edit_btn, self.delete_btn):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_empty()

    def _clear_form(self):
        while self.form.rowCount():
            self.form.removeRow(0)

    def show_empty(self, selected: int = 0) -> None:
        self._clear_form()
        self.scroll.hide()
        self.swatch.hide()
        self.badge.hide()
        self.title.setText("" if not selected else
                           f"Выбрано {selected} {plural(selected, 'компонент', 'компонента', 'компонентов')}")
        self.title.setVisible(bool(selected))
        self.hint.setVisible(not selected)
        self.edit_btn.setVisible(False)
        self.delete_btn.setVisible(bool(selected))
        self.delete_btn.setText("Удалить выбранное" if selected else "")

    def show_row(self, model: ComponentsTableModel, row: int, url: Optional[str] = None) -> None:
        self._clear_form()
        record = model.rows[row]
        self.hint.hide()
        self.scroll.show()
        self.title.show()
        self.title.setText(model.row_name(row) or "—")
        pixmap = swatch_pixmap(record.hexcolor, 20)
        self.swatch.setVisible(pixmap is not None)
        if pixmap is not None:
            self.swatch.setPixmap(pixmap)
        self.badge.setText(SINGULAR.get(model.category, ""))
        theme.set_props(self.badge, role="badge", category=model.category)
        self.badge.show()
        for i, column in enumerate(model.columns):
            if i == model.name_index:
                continue
            value = record.values[i].strip()
            label = QtWidgets.QLabel(column.label)
            theme.set_props(label, tone="secondary")
            label.setWordWrap(True)
            field = QtWidgets.QLabel(value or "—")
            field.setWordWrap(True)
            field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            field.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if not value:
                theme.set_props(field, tone="tertiary")
            self.form.addRow(label, field)
        if url and safe_url(url) is not None:
            link = QtWidgets.QPushButton("Открыть ТДС")
            theme.set_variant(link, "link")
            link.setToolTip(url)
            link.setCursor(Qt.CursorShape.PointingHandCursor)
            link.clicked.connect(lambda *_, u=url: open_url(u))
            label = QtWidgets.QLabel("ТДС")
            theme.set_props(label, tone="secondary")
            self.form.addRow(label, link)
        self.edit_btn.show()
        self.delete_btn.show()
        self.delete_btn.setText("")
