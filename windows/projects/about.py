"""Профиль пользователя (бывший ``projects.WindowSettings``) и сведения о программе (``ApplicationInfo``).

Оба окна — диалоги с родителем, оформление — из темы. В сведениях больше нет «Ключ действителен до None»
(активация отключена) и устаревшего «© 2022-2023» (U-31).
"""
from __future__ import annotations

import datetime

from PySide6 import QtWidgets
from PySide6.QtCore import Qt

from common import theme
from common.settings import get_app_version, get_config_param, update_config_param
from common.ui_elements import set_window_icon
from windows.projects.icons import Logo
from windows.projects.widgets import label

CONTACTS = (("Telegram", "@degree298"), ("E-mail", "lkmshik@yandex.ru"), ("Сайт", "https://лкмщик.рф"))


class UserProfileDialog(QtWidgets.QDialog):
    """Имя, e-mail и компания пользователя (настройки профиля)."""

    FIELDS = (("name", "Ваше имя:", "Для разделения пользователей при многопользовательском режиме"),
              ("email", "E-mail:", "Для уведомлений о крупных обновлениях"),
              ("company", "Компания:", "Для статистики"))

    def __init__(self, parent=None):
        super().__init__(parent)
        set_window_icon(self)
        self.setWindowTitle("Профиль пользователя")
        self.setMinimumWidth(420)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 16)
        form = QtWidgets.QFormLayout()
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.edits = {}
        for key, text, tip in self.FIELDS:
            edit = QtWidgets.QLineEdit(str(get_config_param(key) or ""), self)
            edit.setToolTip(tip)
            edit.setAccessibleName(text.rstrip(":"))
            caption = QtWidgets.QLabel(text, self)
            caption.setToolTip(tip)
            caption.setBuddy(edit)
            form.addRow(caption, edit)
            self.edits[key] = edit
        layout.addLayout(form)
        layout.addWidget(label("Данные хранятся только на этом компьютере.", self, role="caption"))
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Save | QtWidgets.QDialogButtonBox.StandardButton.Cancel, self)
        save = buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Save)
        save.setText("Сохранить")
        theme.set_variant(save, "primary")
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("Отмена")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def save(self):
        for key, edit in self.edits.items():
            update_config_param(key, edit.text().strip())
        self.accept()


class AppInfoDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        set_window_icon(self)
        self.setWindowTitle("Информация о приложении")
        self.setMinimumWidth(380)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(8)
        layout.addWidget(Logo(self))
        layout.addWidget(label("Среда разработки лакокрасочных рецептур", self, role="heading"))
        layout.addWidget(label(f"Версия {get_app_version()}", self, tone="secondary"))
        layout.addSpacing(8)
        layout.addWidget(label("Автор: Андрей Первушин", self))
        for name, value in CONTACTS:
            if value.startswith("http"):
                text = f'{name}: <a href="{value}">{value.removeprefix("https://")}</a>'
            elif "@" in value and "." in value:
                text = f'{name}: <a href="mailto:{value}">{value}</a>'
            else:
                text = f"{name}: {value}"
            row = QtWidgets.QLabel(text, self)
            row.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            row.setOpenExternalLinks(True)
            layout.addWidget(row)
        layout.addSpacing(8)
        layout.addWidget(label(f"© 2022–{datetime.date.today().year} ЛКМщик", self, role="caption"))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close, self)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Close).setText("Закрыть")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
