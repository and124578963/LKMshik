"""Окно «Хранилище и настройки» лаборатории, выбор файла базы и импорт из Excel."""
from __future__ import annotations

import logging
import os
import traceback
from typing import Optional

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from common import dialogs, paths, theme
from common.settings import get_database_path, update_config_param
from common.ui_elements import set_window_icon
from windows.lab import import_excel
from windows.lab.links import open_url


def choose_database_file(parent=None) -> str:
    """Нативный диалог выбора существующего хранилища компонентов (*.db)."""
    start_dir = os.path.dirname(get_database_path())
    file_name, _ = QtWidgets.QFileDialog.getOpenFileName(parent, "Хранилище компонентов", start_dir,
                                                         "Хранилище компонентов (*.db);;Все файлы (*)")
    return file_name


def choose_import_file(parent=None) -> str:
    """Файл Excel для импорта (по умолчанию — шаблон в папке данных)."""
    file_name, _ = QtWidgets.QFileDialog.getOpenFileName(parent, "Импорт компонентов", paths.import_xlsx_path(),
                                                         "Книга Excel (*.xlsx *.xls);;Все файлы (*)")
    return file_name


IMPORT_HELP = ("Заполните шаблон Excel: один лист на категорию («Растворители», «Пигменты», …, «Поставщики»), "
               "столбцы — в порядке шаблона. В числовых столбцах — конкретные числа, не диапазоны. "
               "Названия и шифры не должны повторяться: повторы будут пропущены.")


def run_import(parent=None, file_name: Optional[str] = None) -> Optional[import_excel.ImportReport]:
    """Спросить файл, импортировать и показать отчёт. Возвращает отчёт или ``None`` (отмена/ошибка)."""
    file_name = file_name or choose_import_file(parent)
    if not file_name:
        return None
    try:
        report = import_excel.import_file(file_name)
    except Exception as e:
        logging.error("Импорт из %s не выполнен", file_name, exc_info=True)
        dialogs.error(parent, "Импорт прерван. Листы, обработанные до ошибки, уже записаны в базу — проверьте их.", details=traceback.format_exc(),
                      informative=str(e))
        return None
    (dialogs.info if report.total and not report.sheet_errors else dialogs.warning)(
        parent, report.text(), title="Импорт из Excel")
    return report


class SettingsWindow(QtWidgets.QDialog):
    """Хранилище компонентов (путь, выбор другого файла, сброс) и импорт из Excel."""

    storage_changed = QtCore.Signal(str)
    imported = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        set_window_icon(self)
        self.setObjectName("lab_settings")
        self.setWindowTitle("Хранилище и настройки")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumWidth(420)
        self.resize(520, 300)
        theme.set_role(self, "page")

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(8)

        heading = QtWidgets.QLabel("Хранилище компонентов", self)
        theme.set_role(heading, "heading")
        layout.addWidget(heading)
        about = QtWidgets.QLabel("Файл базы (*.db), в котором хранятся ваши компоненты и поставщики. "
                                 "Можно выбрать другой файл, например общий для лаборатории.", self)
        about.setWordWrap(True)
        theme.set_role(about, "caption")
        layout.addWidget(about)
        self.path_label = QtWidgets.QLabel(self)
        theme.set_role(self.path_label, "mono")
        self.path_label.setWordWrap(True)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.path_label)
        row = QtWidgets.QHBoxLayout()
        self.select_db_btn = QtWidgets.QPushButton("Выбрать другой файл…", self)
        self.select_db_btn.clicked.connect(self.select_db)
        self.default_db_btn = QtWidgets.QPushButton("По умолчанию", self)
        self.default_db_btn.setToolTip(paths.default_database_path())
        self.default_db_btn.clicked.connect(self.reset_db)
        row.addWidget(self.select_db_btn)
        row.addWidget(self.default_db_btn)
        row.addStretch(1)
        layout.addLayout(row)

        layout.addSpacing(12)
        heading2 = QtWidgets.QLabel("Импорт из Excel", self)
        theme.set_role(heading2, "heading")
        layout.addWidget(heading2)
        help_label = QtWidgets.QLabel(IMPORT_HELP, self)
        help_label.setWordWrap(True)
        theme.set_role(help_label, "caption")
        layout.addWidget(help_label)
        row2 = QtWidgets.QHBoxLayout()
        self.import_btn = QtWidgets.QPushButton("Импортировать…", self)
        self.import_btn.clicked.connect(self.import_f)
        self.template_btn = QtWidgets.QPushButton("Открыть шаблон", self)
        self.template_btn.clicked.connect(lambda *_: open_url(paths.import_xlsx_path()))
        self.template_btn.setEnabled(os.path.isfile(paths.import_xlsx_path()))
        row2.addWidget(self.import_btn)
        row2.addWidget(self.template_btn)
        row2.addStretch(1)
        layout.addLayout(row2)

        layout.addSpacing(8)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close, self)
        box.button(QtWidgets.QDialogButtonBox.StandardButton.Close).setText("Закрыть")
        box.rejected.connect(self.reject)
        layout.addWidget(box)
        self._update_path()
        self._fit_height()

    def _fit_height(self):
        """Подписи с переносом: высота окна по ширине (иначе текст налезает при первом показе)."""
        width = max(self.width(), self.minimumWidth())
        self.resize(width, max(self.layout().totalHeightForWidth(width), self.layout().totalMinimumSize().height()))

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_height()

    def _update_path(self):
        self.path_label.setText(get_database_path())

    def _set_db(self, file_name: str):
        update_config_param("database_path", file_name)
        self._update_path()
        self.storage_changed.emit(get_database_path())

    def select_db(self):
        file_name = choose_database_file(self)
        if file_name:
            self._set_db(file_name)

    def reset_db(self):
        self._set_db(paths.default_database_path())

    def import_f(self):
        if run_import(self) is not None:
            self.imported.emit()
