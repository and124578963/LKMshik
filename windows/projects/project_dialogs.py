"""Диалог «Новый проект» / «Изменить проект» (бывшие ``AddProjectWindow`` и ``EditProjectWindow``).

Одна форма без вкладок (U-21): название, цвет, требования ТЗ, описание. Имя проверяется сразу и
показывается под полем (C-27); переименование переносит папку через ``store.rename_project`` и
запрещено, пока открыты окна рецептур проекта (C-25), а также для встроенных проектов (C-22).
"""
from __future__ import annotations

from typing import Callable, List, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import dialogs, paths, theme
from common.ui_elements import ChoiceColor, set_window_icon
from windows.projects import icons, store
from windows.projects.recipe_card import swatch
from windows.projects.widgets import label

DEFAULT_REQUIREMENTS = (
    "Стоимость, руб/кг",
    "Цвет",
    "Блеск, у.е.",
    "Адгезия, балл",
    "Массовая доля нелетучих веществ, %",
    "Условная вязкость В3-4, с",
    "Время высыхания до ст. 3, ч",
    "Время высыхания до ст. 5, ч",
    "Стойкость к NaCl 3%, ч",
    "Водостойкость, ч",
    "Прочность при ударе, см",
    "Прочность при изгибе, мм",
    "Тиксотропность, мм",
    "Термостойкость 100 °С, ч",
)


class ProjectDialog(QtWidgets.QDialog):
    """``project=None`` — новый проект, иначе — изменение существующего.

    ``rename_guard(old_name) -> str | None`` — почему переименовать нельзя (например, открыты окна рецептур).
    После «Сохранить» сигнал ``saved(name)`` несёт итоговое имя проекта.
    """

    saved = QtCore.Signal(str)
    instance: Optional["ProjectDialog"] = None  # совместимость: projects.AddProjectWindow.instance

    def __init__(self, parent=None, project: Optional[str] = None,
                 rename_guard: Optional[Callable[[str], Optional[str]]] = None):
        super().__init__(parent)
        ProjectDialog.instance = self
        set_window_icon(self)
        self.project = project
        self.rename_guard = rename_guard
        self.choice_color_window = None
        self.rows: List[Tuple[QtWidgets.QWidget, QtWidgets.QLineEdit, QtWidgets.QLineEdit]] = []
        self.info = store.load_project(project) if project else store.ProjectInfo(name="")
        self.color = self.info.color

        self.setWindowTitle(f"Проект «{project}»" if project else "Новый проект")
        self.setMinimumSize(480, 420)
        self.resize(600, 560)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 16)
        layout.setSpacing(12)

        form = QtWidgets.QFormLayout()
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.name_edit = QtWidgets.QLineEdit(self.info.name, self)
        self.name_edit.setPlaceholderText("Например, Эмаль ПФ-115 серая")
        self.name_edit.setMaxLength(store.MAX_NAME_LENGTH)
        self.name_edit.setAccessibleName("Название проекта")
        self.name_edit.textEdited.connect(lambda _: dialogs.set_field_error(self.name_edit, None))
        if project and store.is_reserved(project):
            self.name_edit.setReadOnly(True)
            self.name_edit.setToolTip("Встроенный проект нельзя переименовать")
        name_box = QtWidgets.QVBoxLayout()
        name_box.setSpacing(2)
        name_box.addWidget(self.name_edit)
        form.addRow("Название:", name_box)

        color_row = QtWidgets.QHBoxLayout()
        self.swatch_holder = QtWidgets.QHBoxLayout()
        self.swatch = swatch(self, self.color, 20)
        self.swatch_holder.addWidget(self.swatch)
        color_row.addLayout(self.swatch_holder)
        color_btn = QtWidgets.QPushButton("Выбрать цвет…", self)
        color_btn.clicked.connect(self.open_choice_color)
        color_row.addWidget(color_btn)
        clear_btn = QtWidgets.QPushButton("Без цвета", self)
        theme.set_variant(clear_btn, "ghost")
        clear_btn.clicked.connect(lambda: self.set_selected_color(store.DEFAULT_COLOR))
        color_row.addWidget(clear_btn)
        color_row.addStretch(1)
        form.addRow("Требуемый цвет:", color_row)
        layout.addLayout(form)

        head = QtWidgets.QHBoxLayout()
        head.addWidget(label("Требования ТЗ", self, role="heading"))
        head.addStretch(1)
        head.addWidget(label("характеристика и требуемое значение", self, role="caption"))
        layout.addLayout(head)

        self.scroll = QtWidgets.QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.rows_widget = QtWidgets.QWidget()
        theme.set_role(self.rows_widget, "page")
        self.rows_layout = QtWidgets.QVBoxLayout(self.rows_widget)
        self.rows_layout.setContentsMargins(0, 0, 4, 0)
        self.rows_layout.setSpacing(4)
        self.rows_layout.addStretch(1)
        self.scroll.setWidget(self.rows_widget)
        layout.addWidget(self.scroll, 1)

        add_row = QtWidgets.QPushButton("Добавить характеристику", self)
        theme.set_variant(add_row, "link")
        icons.set_icon(add_row, "plus", "accent", 16)
        add_row.clicked.connect(lambda: self.add_row(focus=True))
        layout.addWidget(add_row, alignment=Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(label("Описание", self, role="label"))
        self.description = QtWidgets.QPlainTextEdit(self.info.description, self)
        self.description.setPlaceholderText("Назначение, заказчик, особенности…")
        self.description.setAccessibleName("Описание проекта")
        self.description.setTabChangesFocus(True)
        self.description.setMaximumHeight(90)
        layout.addWidget(self.description)

        self.buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Save | QtWidgets.QDialogButtonBox.StandardButton.Cancel,
            self)
        save = self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Save)
        save.setText("Сохранить" if project else "Создать проект")
        theme.set_variant(save, "primary")
        save.setDefault(True)
        self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("Отмена")
        self.buttons.accepted.connect(self.save_data)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        if project:
            for name, value in zip(self.info.params, self.info.values):
                if name.strip() or value.strip():
                    self.add_row(name, value)
        else:
            for name in DEFAULT_REQUIREMENTS:
                self.add_row(name)
        self.name_edit.setFocus()

    # ----------------------------------------------------------------- строки требований

    def add_row(self, text: str = "", value_text: str = "", focus: bool = False):
        row = QtWidgets.QWidget(self.rows_widget)
        lo = QtWidgets.QHBoxLayout(row)
        lo.setContentsMargins(0, 0, 0, 0)
        lo.setSpacing(6)
        name = QtWidgets.QLineEdit(text, row)
        name.setPlaceholderText("Характеристика")
        name.setAccessibleName("Характеристика")
        value = QtWidgets.QLineEdit(value_text, row)
        value.setPlaceholderText("Значение")
        value.setAccessibleName(f"Требуемое значение: {text}" if text else "Требуемое значение")
        lo.addWidget(name, 3)
        lo.addWidget(value, 1)
        remove = icons.icon_button(row, "x", f"Удалить характеристику «{text}»" if text else
                                   "Удалить характеристику", size=14)
        remove.clicked.connect(lambda: self.remove_row(row))
        lo.addWidget(remove)
        self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
        self.rows.append((row, name, value))
        if focus:
            name.setFocus()
            QtCore.QTimer.singleShot(0, lambda: self.scroll.ensureWidgetVisible(row))
        return row

    def remove_row(self, row: QtWidgets.QWidget):
        self.rows = [r for r in self.rows if r[0] is not row]
        row.hide()
        row.deleteLater()

    def collect(self) -> store.ProjectInfo:
        params, values = [], []
        for _, name, value in self.rows:
            if name.text().strip() or value.text().strip():
                params.append(name.text().strip())
                values.append(value.text().strip())
        return store.ProjectInfo(name=store.normalize_name(self.name_edit.text()), params=params, values=values,
                                 description=self.description.toPlainText(), color=self.color,
                                 encrypted=self.info.encrypted)

    # ----------------------------------------------------------------- цвет

    def open_choice_color(self):
        if self.choice_color_window is None:
            self.choice_color_window = ChoiceColor(self, self.set_selected_color)
            self.choice_color_window.show()
        else:
            self.choice_color_window.raise_()
            self.choice_color_window.activateWindow()

    def set_selected_color(self, argb: Optional[str]):
        if not argb:  # «Сохранить» без выбора цвета (C-05)
            return
        self.color = argb
        new = swatch(self, argb, 20)
        self.swatch_holder.replaceWidget(self.swatch, new)
        self.swatch.deleteLater()
        self.swatch = new

    # ----------------------------------------------------------------- сохранение

    def validate(self) -> Optional[str]:
        """Текст ошибки имени (и показ её под полем) или None."""
        name = self.name_edit.text()
        existing = paths.list_projects()
        unchanged = bool(self.project) and store.normalize_name(name) == self.project
        # Старый проект с именем, которое теперь запрещено, всё равно можно редактировать — проверяем только новое имя
        error = None if unchanged else store.name_error(name, store.KIND_PROJECT, existing, current=self.project)
        if error is None and self.project and store.normalize_name(name) != self.project:
            if store.is_reserved(self.project):
                error = f"Встроенный проект «{self.project}» нельзя переименовать."
            elif self.rename_guard is not None:
                error = self.rename_guard(self.project)
        dialogs.set_field_error(self.name_edit, error)
        if error:
            self.name_edit.setFocus()
        return error

    def save_data(self) -> bool:
        if self.validate():
            return False
        info = self.collect()
        try:
            if self.project:
                info = store.update_project(info, old_name=self.project)
            else:
                info = store.create_project(info)
        except store.InvalidName as error:
            dialogs.set_field_error(self.name_edit, str(error))
            self.name_edit.setFocus()
            return False
        except OSError as error:
            dialogs.error(self, "Не удалось сохранить проект.", details=str(error))
            return False
        self.saved.emit(info.name)
        self.accept()
        return True

    def done(self, result):
        if ProjectDialog.instance is self:
            ProjectDialog.instance = None
        if self.choice_color_window is not None:
            self.choice_color_window.close()
        super().done(result)

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        # Enter в поле характеристики не должен закрывать диалог
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.focusWidget() is not self.name_edit \
                and isinstance(self.focusWidget(), QtWidgets.QLineEdit):
            self.focusNextChild()
            return
        super().keyPressEvent(event)
