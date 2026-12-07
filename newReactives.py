"""Совместимость: «Моя лаборатория» переехала в пакет ``windows.lab``.

Модуль оставлен ради прежних импортов (``projects``, ``recepture``, тесты, скрипт скриншотов):
``MyComponentsUi``, ``DarkBtn_Ui``, ``InfoWindow``, ``SettingsWindow``, ``choose_database_file`` и др.
Новый код импортирует из ``windows.lab.*`` и ``common.dialogs``.
"""
from PySide6 import QtWidgets

from common import paths
from windows.lab.settings import SettingsWindow, choose_database_file, run_import
from windows.lab.table_model import ComponentsProxyModel, ComponentsTableModel
from windows.lab.widgets import CastomInput, DarkBtn_Ui, SearchField
from windows.lab.window import ComponentsTable, CustomTable, MyComponentsUi

BASE_DIR = str(paths.resource_dir())

__all__ = [
    "MyComponentsUi", "DarkBtn_Ui", "InfoWindow", "SettingsWindow", "choose_database_file", "run_import",
    "CustomTable", "ComponentsTable", "CastomInput", "SearchField", "ComponentsTableModel",
    "ComponentsProxyModel", "BASE_DIR",
]


class InfoWindow(QtWidgets.QMessageBox):
    """Совместимость со старыми вызовами ``InfoWindow(text[, cancel_f]).exec()``.

    Тонкая обёртка над ``common.dialogs``: стандартный ``QMessageBox`` с родителем (активное окно),
    без картинок и прозрачности. ``exec()`` возвращает 1, если нажата «ОК» (или подтверждающая кнопка),
    и 0 при «Отмена»/Esc. В новом коде используйте ``dialogs.info/confirm/error/ask_save`` напрямую.
    """

    def __init__(self, text, cancel_f=True, parent=None):
        from common import dialogs
        window = dialogs._parent_window(parent)
        super().__init__(window)
        dialogs.install_translations()
        self.cancel_f = cancel_f
        text = str(text)
        if cancel_f:
            destructive = "удалить" in text.lower()
            dialogs._setup_message_box(
                self, QtWidgets.QMessageBox.Icon.Warning if destructive else QtWidgets.QMessageBox.Icon.Question,
                "Подтверждение", text)
            self._ok = dialogs._button(self, QtWidgets.QMessageBox.StandardButton.Ok,
                                       "Удалить" if destructive else "ОК")
            cancel = dialogs._button(self, QtWidgets.QMessageBox.StandardButton.Cancel, "Отмена")
            self.setEscapeButton(cancel)
            if destructive:
                self._ok.setProperty("variant", "danger")
                self.setDefaultButton(cancel)
            else:
                self._ok.setProperty("variant", "primary")
                self.setDefaultButton(self._ok)
        else:
            dialogs._setup_message_box(self, QtWidgets.QMessageBox.Icon.Information, "Сообщение", text)
            self._ok = dialogs._button(self, QtWidgets.QMessageBox.StandardButton.Ok, "ОК")
            self.setEscapeButton(self._ok)
            self.setDefaultButton(self._ok)

    def exec(self):
        from common import dialogs
        kind = "confirm" if self.cancel_f else "info"
        result = dialogs._run(kind, self.text(), self, delete=False,
                              exec_fn=lambda: QtWidgets.QMessageBox.exec(self))
        if result is not dialogs._EXEC:
            return 1 if (result or not self.cancel_f) else 0
        return 1 if self.clickedButton() is self._ok else 0

    exec_ = exec
