"""Карточка компонента: создание (``ComponentCard``) и редактирование (``EditComponentCard``).

* Окно помещается в 1280×640: вкладки прокручиваются, минимальный размер 520×400, окно ставится
  в пределах экрана рядом с окном лаборатории (U-01).
* Формы — ``QFormLayout`` без фиксированных ширин (U-21); обязательные поля помечены «*».
* Ошибки — под полем (``dialogs.set_field_error``): пустое название, не число, повтор названия или
  шифра (U-14).
* Одна основная кнопка «Сохранить» внизу окна (Ctrl/Cmd+S) и «Отмена»; закрытие с изменениями
  спрашивает «Сохранить / Не сохранять / Отмена» (U-04, U-17).
* Запись редактируется по ``ID`` (C-31/C-32); перед переименованием карточка предупреждает, если
  компонент используется в рецептурах (C-36). Ссылки открываются только безопасные (C-38),
  ``NULL`` из базы — пустая строка (C-39), сигналы подключаются один раз (C-34), окно закрывается
  через ``close()`` и удаляется (C-40).
"""
from __future__ import annotations

import logging
import re
import traceback
from typing import Dict, List, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import dialogs, theme
from common.settings import PASSPORT, get_category
from common.ui_elements import CustomCombobox, CustomEntry, set_window_icon
from database import DB
from windows.lab import store
from windows.lab.store import display_label
from windows.lab.details import SINGULAR
from windows.lab.links import open_url, safe_url
from windows.lab.usages import describe, find_usages
from windows.lab.widgets import swatch_pixmap

NUMBER_RE = re.compile(r"^\s*-?\d+(?:[.,]\d+)?\s*$")
PASSPORT_HINT = "Если в материале несколько веществ, разделяйте значения точкой с запятой «;»."


def _documents_dir() -> str:
    return QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.DocumentsLocation)


class _Field:
    """Поле формы: столбец базы, виджет, числовое ли."""

    def __init__(self, label: str, column: str, widget: QtWidgets.QWidget, numeric: bool = False):
        self.label, self.column, self.widget, self.numeric = label, column, widget, numeric

    def text(self) -> str:
        w = self.widget
        if isinstance(w, QtWidgets.QPlainTextEdit):
            return w.toPlainText()
        return w.text()

    def set_text(self, value) -> None:
        value = "" if value is None else str(value)
        w = self.widget
        if isinstance(w, QtWidgets.QPlainTextEdit):
            w.setPlainText(value.strip())
        elif isinstance(w, QtWidgets.QComboBox):
            if w.isEditable():
                w.setEditText(value)
            else:
                i = w.findText(value)
                w.setCurrentIndex(i if i >= 0 else 0)
        else:
            w.setText(value)


class ComponentCard(QtWidgets.QWidget):
    """Новый компонент категории ``category``. Сигнал ``saved(category, id)`` — после записи в базу."""

    saved = QtCore.Signal(str, int)

    def __init__(self, parent_window, category, btn_save_name="Сохранить", global_check=False):
        # global_check оставлен для совместимости: общая база отключена, карточка работает со своей.
        parent = parent_window if isinstance(parent_window, QtWidgets.QWidget) else None
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        set_window_icon(self)
        self.parent_window = parent_window
        self.db = DB()
        self.category = store.check_table(category)
        self.category_name = store.category_title(self.category)
        self.record_id: Optional[int] = None
        self.original_name = ""
        self.btn_save_name = btn_save_name
        self.hexcolor = ""
        self._site = ""
        self._email = ""
        self._saved_state: Tuple = ()
        self.fields: Dict[str, _Field] = {}
        self.list_general_entry: Dict[str, QtWidgets.QWidget] = {}
        self.list_count_entry: Dict[str, QtWidgets.QWidget] = {}
        self.list_pb_entry: Dict[str, QtWidgets.QWidget] = {}
        self.application_flg = False
        self.passport_flg = self.category != store.PRODUCER
        self.setObjectName("component_card")
        theme.set_role(self, "window")
        self.load_structure()
        self._build()
        self._update_title()
        self._mark_saved()
        self._fit_to_screen()

    # ------------------------------------------------------------------ структура

    def load_structure(self):
        params = list(get_category(self.category, gloval_check=False))
        self.general_params: List[tuple] = []
        self.countable_params: List[tuple] = []
        for label, column, desc, numeric, for_count, _view in params:
            if column == "application":
                self.application_flg = True
                continue
            target = self.countable_params if for_count else self.general_params
            target.append((label, column, desc, bool(numeric)))
        self.pb_params = [(label, column, desc, False) for label, column, desc in PASSPORT]
        self.name_column = store.name_column(self.category)

    def _build(self):
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        head = QtWidgets.QFrame(self)
        theme.set_role(head, "toolbar")
        head_layout = QtWidgets.QHBoxLayout(head)
        head_layout.setContentsMargins(20, 12, 20, 12)
        head_layout.setSpacing(8)
        self.swatch = QtWidgets.QLabel(head)
        self.swatch.setFixedSize(20, 20)
        self.swatch.hide()
        head_layout.addWidget(self.swatch)
        self.title_label = QtWidgets.QLabel(head)
        theme.set_role(self.title_label, "title")
        head_layout.addWidget(self.title_label, 1)
        badge = QtWidgets.QLabel(SINGULAR.get(self.category, self.category_name), head)
        theme.set_props(badge, role="badge", category=self.category)
        head_layout.addWidget(badge)
        outer.addWidget(head)

        self.tabWidget = QtWidgets.QTabWidget(self)
        self.tabWidget.setObjectName("tabWidget")
        self.tabWidget.setDocumentMode(True)
        outer.addWidget(self.tabWidget, 1)

        self._build_general_tab()
        if self.countable_params:
            form = self._add_form_tab("Расчётные параметры",
                                      "Эти значения используются в расчётах рецептур. "
                                      "Дробные числа можно вводить через запятую или точку: 1,25.")
            self._add_rows(form, self.countable_params, self.list_count_entry)
        if self.passport_flg:
            form = self._add_form_tab("Паспорт безопасности", PASSPORT_HINT)
            self._add_rows(form, self.pb_params, self.list_pb_entry)
        if self.application_flg:
            self.application_text_area = self._add_text_tab(
                "Применение", "application",
                "Где и как применяется компонент: системы, рекомендуемые дозировки, особенности ввода…")
        self.note_text_area = self._add_text_tab(
            "Заметки", "note", "Любые заметки: результаты испытаний, условия хранения, контакты…")

        bottom = QtWidgets.QFrame(self)
        theme.set_role(bottom, "window")
        bottom_layout = QtWidgets.QHBoxLayout(bottom)
        bottom_layout.setContentsMargins(20, 10, 20, 12)
        bottom_layout.setSpacing(8)
        self.status_label = QtWidgets.QLabel(bottom)
        theme.set_role(self.status_label, "error")
        self.status_label.setWordWrap(True)
        bottom_layout.addWidget(self.status_label, 1)
        self.cancel_btn = QtWidgets.QPushButton("Отмена", bottom)
        self.cancel_btn.clicked.connect(self.close)
        self.save_btn = QtWidgets.QPushButton(self.btn_save_name, bottom)
        theme.set_variant(self.save_btn, "primary")
        self.save_btn.setDefault(True)
        key = QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Save)
        self.save_btn.setToolTip(f"Сохранить ({key.toString(QtGui.QKeySequence.SequenceFormat.NativeText)})")
        self.save_btn.clicked.connect(self.save_data)
        for btn in (self.cancel_btn, self.save_btn):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        bottom_layout.addWidget(self.cancel_btn)
        bottom_layout.addWidget(self.save_btn)
        outer.addWidget(bottom)
        self.list_save_btn = [self.save_btn]

        QtGui.QShortcut(key, self, activated=self.save_data)
        QtGui.QShortcut(QtGui.QKeySequence(Qt.Key.Key_Escape), self, activated=self.close)
        self.tabWidget.setCurrentIndex(0)

    def _scroll_page(self, title: str) -> Tuple[QtWidgets.QWidget, QtWidgets.QVBoxLayout]:
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        page = QtWidgets.QWidget()
        theme.set_role(page, "page")
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        scroll.setWidget(page)
        theme.set_role(scroll, "page")
        self.tabWidget.addTab(scroll, title)
        return page, layout

    def _new_form(self, parent) -> QtWidgets.QFormLayout:
        form = QtWidgets.QFormLayout()
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.DontWrapRows)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return form

    def _add_form_tab(self, title: str, hint: str = "") -> QtWidgets.QFormLayout:
        page, layout = self._scroll_page(title)
        if hint:
            caption = QtWidgets.QLabel(hint, page)
            caption.setWordWrap(True)
            theme.set_role(caption, "caption")
            layout.addWidget(caption)
        holder = QtWidgets.QWidget(page)
        form = self._new_form(holder)
        holder.setLayout(form)
        layout.addWidget(holder)
        layout.addStretch(1)
        return form

    def _add_text_tab(self, title: str, column: str, placeholder: str) -> QtWidgets.QPlainTextEdit:
        page = QtWidgets.QWidget()
        theme.set_role(page, "page")
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        edit = QtWidgets.QPlainTextEdit(page)
        edit.setPlaceholderText(placeholder)
        edit.setAccessibleName(title)
        layout.addWidget(edit)
        self.tabWidget.addTab(page, title)
        self.fields[column] = _Field(title, column, edit)
        edit.textChanged.connect(self._update_modified)
        return edit

    def _build_general_tab(self):
        page, layout = self._scroll_page("Общие")
        if self.category != store.PRODUCER:
            actions = QtWidgets.QHBoxLayout()
            actions.setSpacing(8)
            self.tds_btn = QtWidgets.QPushButton("Открыть ТДС", page)
            self.www_btn = QtWidgets.QPushButton("Сайт поставщика", page)
            self.email_btn = QtWidgets.QPushButton("Написать поставщику", page)
            self.color_btn = QtWidgets.QPushButton("Цвет в таблице…", page)
            self.tds_btn.clicked.connect(lambda *_: self.open_tds(self.tds_entry.text()))
            self.www_btn.clicked.connect(self.open_site)
            self.email_btn.clicked.connect(self.open_email)
            self.color_btn.clicked.connect(lambda *_: self.set_color())
            self.tds_btn.setToolTip("Станет доступна, когда указана ссылка на ТДС (https://… или файл PDF/DOC)")
            self.www_btn.setToolTip("Станет доступна, когда у выбранного поставщика указан сайт")
            self.email_btn.setToolTip("Станет доступна, когда у выбранного поставщика указан e-mail")
            self.color_btn.setToolTip("Цвет-метка компонента в таблицах и рецептурах")
            for btn in (self.tds_btn, self.www_btn, self.email_btn):
                theme.set_variant(btn, "ghost")
                btn.setEnabled(False)
                actions.addWidget(btn)
            actions.addStretch(1)
            actions.addWidget(self.color_btn)
            for btn in (self.tds_btn, self.www_btn, self.email_btn, self.color_btn):
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
            layout.addLayout(actions)
        holder = QtWidgets.QWidget(page)
        form = self._new_form(holder)
        holder.setLayout(form)
        self._add_rows(form, self.general_params, self.list_general_entry)
        layout.addWidget(holder)
        layout.addStretch(1)

    def _add_rows(self, form: QtWidgets.QFormLayout, params, registry: Dict[str, QtWidgets.QWidget]):
        parent = form.parentWidget()
        for label, column, desc, numeric in params:
            required = column == self.name_column
            text = display_label(label) + (" *" if required else "")
            label_widget = QtWidgets.QLabel(text, parent)
            label_widget.setWordWrap(True)
            label_widget.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            label_widget.setMinimumWidth(80)
            label_widget.setMaximumWidth(220)
            if isinstance(desc, str) and desc:
                label_widget.setToolTip(desc)
            field_widget, container = self._make_field(parent, label, column, desc, numeric)
            label_widget.setBuddy(field_widget)
            field_widget.setAccessibleName(display_label(label))
            form.addRow(label_widget, container)
            registry[label] = field_widget
            self.fields[column] = _Field(label, column, field_widget, numeric)

    def _make_field(self, parent, label, column, desc, numeric):
        if column == "url":
            entry = CustomEntry(parent, padding=False)
            entry.setMinimumWidth(160)
            entry.setPlaceholderText("https://site.ru/tds.pdf или файл на диске")
            self.tds_entry = entry
            entry.textChanged.connect(self.check_tds_param)
            entry.textChanged.connect(self._update_modified)
            container = QtWidgets.QWidget(parent)
            row = QtWidgets.QHBoxLayout(container)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            row.addWidget(entry, 1)
            browse = QtWidgets.QPushButton("Файл…", container)
            browse.setToolTip("Выбрать файл ТДС на диске")
            browse.clicked.connect(lambda *_, e=entry: self.open_file_dialog(e))
            row.addWidget(browse)
            return entry, container
        if column == "provider" and self.category != store.PRODUCER:
            combo = CustomCombobox(parent)
            combo.setMinimumSize(160, 32)
            combo.setEditable(True)
            combo.addItem("")
            try:
                providers = sorted({str(r[0] or "") for r in self.db.load_reactives("Producer", "provider")} - {""},
                                   key=str.casefold)
            except Exception:
                logging.warning("Не удалось загрузить поставщиков", exc_info=True)
                providers = []
            combo.addItems(providers)
            combo.lineEdit().setPlaceholderText("Выберите или введите поставщика")
            self.provider_entry = combo
            combo.currentTextChanged.connect(self.check_contact_params)
            combo.currentTextChanged.connect(self._update_modified)
            container = QtWidgets.QWidget(parent)
            col = QtWidgets.QVBoxLayout(container)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(2)
            col.addWidget(combo)
            self.contacts_label = QtWidgets.QLabel(container)
            theme.set_role(self.contacts_label, "caption")
            self.contacts_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.contacts_label.hide()
            col.addWidget(self.contacts_label)
            # совместимость со старыми атрибутами
            self.manager_label = self.phone_label = self.contacts_label
            return combo, container
        if isinstance(desc, list):
            combo = CustomCombobox(parent)
            combo.setMinimumSize(160, 32)
            combo._type = "Валюта"
            if label != "Валюта":
                combo.addItem("")
                combo.setEditable(True)
            combo.addItems(desc)
            combo.currentTextChanged.connect(self._update_modified)
            return combo, combo
        entry = CustomEntry(parent, padding=False)
        entry.setMinimumWidth(160)
        if isinstance(desc, str) and desc:
            entry.setToolTip(desc)
            if not desc.startswith("Для нескольких компонентов"):  # это уже сказано над формой
                entry.setPlaceholderText(desc)
        if numeric:
            entry.setValidator(QtGui.QRegularExpressionValidator(
                QtCore.QRegularExpression(r"^-?\d*([.,]\d*)?$"), entry))
        entry.textChanged.connect(self._update_modified)
        return entry, entry

    # ------------------------------------------------------------------ окно

    def _fit_to_screen(self):
        owner = self.parentWidget()
        screen = (owner.screen() if owner is not None else None) or self.screen() or \
            QtGui.QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.setMinimumSize(min(520, area.width()), min(400, area.height()))
        width = min(760, area.width() - 40)
        height = min(640, area.height() - 40)
        self.resize(max(width, self.minimumWidth()), max(height, self.minimumHeight()))
        center = owner.frameGeometry().center() if owner is not None and owner.isVisible() else area.center()
        frame = self.frameGeometry()
        frame.moveCenter(center)
        left = min(max(area.left(), frame.left()), area.right() - frame.width())
        top = min(max(area.top(), frame.top()), area.bottom() - frame.height())
        self.move(max(area.left(), left), max(area.top(), top))

    def _update_title(self):
        name = self.original_name
        title = name if name else ("Новый поставщик" if self.category == store.PRODUCER else "Новый компонент")
        self.title_label.setText(title)
        self.setWindowTitle(f"{title} — {self.category_name}[*]")

    # ------------------------------------------------------------------ состояние

    def _state(self) -> Tuple:
        return tuple((c, f.text()) for c, f in self.fields.items()) + (("hexcolor", self.hexcolor),)

    def _mark_saved(self):
        self._saved_state = self._state()
        self.setWindowModified(False)

    def is_modified(self) -> bool:
        return self._state() != self._saved_state

    def _update_modified(self, *_):
        if self._saved_state:
            self.setWindowModified(self.is_modified())

    # ------------------------------------------------------------------ проверка и запись

    def _collect(self) -> Tuple[List[str], List[str]]:
        columns, values = [], []
        for column, field in self.fields.items():
            columns.append(column)
            text = field.text()
            if field.numeric:
                text = text.strip().replace(".", ",")
            values.append(text.strip() if not isinstance(field.widget, QtWidgets.QPlainTextEdit) else text)
        if self.category != store.PRODUCER:
            columns.append("hexcolor")
            values.append(self.hexcolor)
        return columns, values

    def validate(self) -> bool:
        errors = dialogs.FieldErrors()
        self.status_label.clear()
        for field in self.fields.values():
            dialogs.set_field_error(field.widget, None)
        name_field = self.fields[self.name_column]
        if not name_field.text().strip():
            what = "название компании" if self.category == store.PRODUCER else "название компонента"
            self._show_tab(name_field.widget)
            errors.add(name_field.widget, f"Укажите {what}")
        for field in self.fields.values():
            text = field.text().strip()
            if field.numeric and text and not NUMBER_RE.match(text):
                if not errors:
                    self._show_tab(field.widget)
                errors.add(field.widget, "Введите число, например 1,25")
        if errors:
            self.status_label.setText("Исправьте отмеченные поля" + (
                "" if len(errors) == 1 else f" ({len(errors)})"))
        return not errors

    def _show_tab(self, widget: QtWidgets.QWidget):
        for i in range(self.tabWidget.count()):
            if self.tabWidget.widget(i).isAncestorOf(widget):
                self.tabWidget.setCurrentIndex(i)
                return

    def _unique_error(self):
        name = self.fields[self.name_column]
        if self.category == store.PRODUCER:
            message = "Поставщик с таким названием уже есть"
        else:
            message = "Компонент с таким названием или шифром уже есть (в любой категории)"
            code = self.fields.get("code")
            if code is not None and code.text().strip():
                dialogs.set_field_error(code.widget, "Проверьте шифр: он тоже должен быть уникальным")
        self._show_tab(name.widget)
        dialogs.set_field_error(name.widget, message)
        name.widget.setFocus()
        self.status_label.setText("Не сохранено: название или шифр уже заняты")

    def save_data(self, *_) -> bool:
        """Проверить поля и записать в базу. True — сохранено, окно закрывается."""
        if not self._write():
            return False
        self.close()
        return True

    def _write(self) -> bool:
        if not self.validate():
            return False
        columns, values = self._collect()
        self.concat_columns, self.list_values = ", ".join(columns), values
        try:
            record_id = self.exec_db_update()
        except Exception:
            logging.error("Не удалось сохранить компонент", exc_info=True)
            dialogs.error(self, "Не удалось сохранить.", details=traceback.format_exc())
            return False
        if record_id is None:
            return False
        if record_id is False:
            self._unique_error()
            return False
        self.record_id = int(record_id)
        self.original_name = self.fields[self.name_column].text().strip()
        self._mark_saved()
        self._update_title()
        self.saved.emit(self.category, self.record_id)
        return True

    def _find_id(self, name: str) -> Optional[int]:
        rows = self.db.search_records("ID", self.category, (name,), f"LOWER({self.name_column}) = LOWER(?)")
        return int(rows[-1][0]) if rows else None

    def exec_db_update(self):
        """Записать новую строку. Возвращает ``ID``, ``False`` (не уникально) или ``None`` (отмена)."""
        if not self.db.new_insert_data(self.category, self.concat_columns, self.list_values):
            return False
        return self._find_id(self.fields[self.name_column].text().strip()) or 0

    # ------------------------------------------------------------------ ссылки и контакты

    def open_tds(self, path):
        if not open_url(path, "link"):
            dialogs.set_field_error(self.tds_entry, "Можно открыть только адрес https://… или документ "
                                                    "(PDF, DOC, XLS, изображение)")

    def check_tds_param(self, *_):
        if hasattr(self, "tds_btn"):
            self.tds_btn.setEnabled(safe_url(self.tds_entry.text(), "link") is not None)

    def open_site(self, *_):
        open_url(self._site, "site")

    def open_email(self, *_):
        open_url(self._email, "email")

    def check_contact_params(self, *_):
        """Контакты выбранного поставщика: кнопки «Сайт», «Написать» и строка с менеджером."""
        provider = self.provider_entry.text().strip()
        email = site = manager = phone = ""
        if provider:
            try:
                rows = self.db.search_records("email, site, manager, phone", "Producer", (provider,),
                                              "LOWER(provider) = LOWER(?)")
            except Exception:
                logging.warning("Не удалось прочитать контакты поставщика", exc_info=True)
                rows = []
            if rows:
                email, site, manager, phone = (str(v or "").strip() for v in rows[0])
        self._email = email if safe_url(email, "email") is not None else ""
        self._site = site if safe_url(site, "site") is not None else ""
        if hasattr(self, "email_btn"):
            self.email_btn.setEnabled(bool(self._email))
            self.email_btn.setToolTip(self._email or "Станет доступна, когда у выбранного поставщика указан e-mail")
            self.www_btn.setEnabled(bool(self._site))
            self.www_btn.setToolTip(self._site or "Станет доступна, когда у выбранного поставщика указан сайт")
        parts = [p for p in (f"Менеджер: {manager}" if manager else "", f"Телефон: {phone}" if phone else "") if p]
        self.contacts_label.setText(" · ".join(parts))
        self.contacts_label.setVisible(bool(parts))

    def open_file_dialog(self, goal_entry: QtWidgets.QLineEdit):
        file_name, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Файл ТДС", _documents_dir(), "Документы (*.pdf *.doc *.docx *.odt *.rtf *.txt *.xls *.xlsx);;Все файлы (*)")
        if file_name:
            goal_entry.setText(file_name)

    def set_color(self, hexcolor=None):
        if hexcolor is None:
            col = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.hexcolor or "#FFFFFFFF"), self, "Цвет компонента",
                                                  QtWidgets.QColorDialog.ColorDialogOption.ShowAlphaChannel)
            if not col.isValid():
                return
            hexcolor = col.name(QtGui.QColor.NameFormat.HexArgb)
        self.hexcolor = hexcolor or ""
        pixmap = swatch_pixmap(self.hexcolor, 16)
        if hasattr(self, "color_btn"):
            self.color_btn.setIcon(QtGui.QIcon(pixmap) if pixmap is not None else QtGui.QIcon())
        self.swatch.setVisible(pixmap is not None)
        if pixmap is not None:
            self.swatch.setPixmap(swatch_pixmap(self.hexcolor, 20))
        self._update_modified()

    # ------------------------------------------------------------------ закрытие

    def closeEvent(self, event: QtGui.QCloseEvent):
        if self.is_modified():
            name = self.fields[self.name_column].text().strip() or self.title_label.text()
            answer = dialogs.ask_save(self, name)
            if answer == "cancel" or (answer == "save" and not self._write()):
                event.ignore()
                return
        super().closeEvent(event)


class EditComponentCard(ComponentCard):
    """Карточка существующей записи. ``record_id`` — ``ID`` строки; без него запись ищется по названию."""

    def __init__(self, parent_window, category, name, global_check=False, record_id=None):
        super().__init__(parent_window, category, btn_save_name="Сохранить", global_check=global_check)
        self.name = name
        if record_id is None:
            record_id = self._find_id(name)
            if record_id is None:
                raise LookupError(f"Компонент «{name}» не найден в категории {self.category}")
        self.record_id = int(record_id)
        self.load_data()
        self._update_title()
        self._mark_saved()

    def load_data(self, name=None):
        columns = list(self.fields)
        if self.category != store.PRODUCER:
            columns.append("hexcolor")
        rows = self.db.search_records(", ".join(columns), self.category, (self.record_id,), "ID = ?")
        if not rows:
            raise LookupError(f"Запись {self.record_id} не найдена в категории {self.category}")
        values = dict(zip(columns, rows[0]))
        for column, field in self.fields.items():
            field.set_text(values.get(column))
        if self.category != store.PRODUCER:
            hexcolor = str(values.get("hexcolor") or "")
            self.set_color(hexcolor if len(hexcolor) > 6 else "")
        self.original_name = str(values.get(self.name_column) or "").strip()
        self.name = self.original_name

    def exec_db_update(self):
        new_name = self.fields[self.name_column].text().strip()
        if self.category != store.PRODUCER and new_name.casefold() != self.original_name.casefold():
            usages = find_usages([self.original_name])
            if usages and not dialogs.confirm(
                    self, f"Переименовать «{self.original_name}» в «{new_name}»?", ok_text="Переименовать",
                    informative=describe(usages) + "\n\nРецептуры ссылаются на компонент по названию: "
                                                   "после переименования они его не найдут (строки станут «?»).",
                    title="Переименование"):
                return None
        if not store.update_row(self.category, self.record_id, self.concat_columns.split(", "),
                                self.list_values, self.db):
            return False
        return self.record_id
