"""Окно «Моя лаборатория»: категории, таблица компонентов с поиском, сведения о выбранном.

Все действия над таблицей берут строки через ``mapToSource`` и ``ID`` строки (C-31); удаление — по
``ID`` с копией строк для отмены (C-32, U-05). Сортировка и поиск живут в одном прокси, поэтому поиск
не сбрасывает сортировку (U-07).
"""
from __future__ import annotations

import logging
import os
import sys
import traceback
from typing import List, Optional

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import dialogs, paths, theme
from common.settings import TABLE_DICT, get_database_path, update_config_param
from common.ui_elements import set_window_icon
from database import DB
from windows.lab import store
from windows.lab.category_bar import CategoryBar
from windows.lab.component_card import ComponentCard, EditComponentCard
from windows.lab.details import DetailsPanel
from windows.lab.settings import SettingsWindow, choose_database_file, run_import
from windows.lab.table_model import ComponentsProxyModel, ComponentsTableModel
from windows.lab.usages import describe, find_usages, plural
from windows.lab.widgets import DarkBtn_Ui, SearchField, Separator, ThemedGlyph

WINDOW_TITLE = "ЛКМщик — Моя лаборатория"
NOUNS = {  # (1, 2–4, 5+) для подписи «N компонентов» под категорией
    "Producer": ("поставщик", "поставщика", "поставщиков"),
}


def count_text(category: str, n: int) -> str:
    one, few, many = NOUNS.get(category, ("компонент", "компонента", "компонентов"))
    return f"{n} {plural(n, one, few, many)}"


class ComponentsTable(QtWidgets.QTableView):
    """Таблица компонентов: строки целиком, множественный выбор, сортировка по заголовку."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("table")
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(32)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSortingEnabled(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setIconSize(QtCore.QSize(14, 14))
        self.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionsMovable(False)
        header.setStretchLastSection(True)
        header.setMinimumSectionSize(48)
        self.setAccessibleName("Компоненты")


# Совместимость: прежнее имя таблицы
CustomTable = ComponentsTable


class MyComponentsUi(QtWidgets.QWidget):
    """Окно лаборатории. ``MyComponentsUi._instance`` — открытое окно (проверяет ``projects``)."""

    _instance = None

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.db = DB()
        self.selected_category: Optional[str] = None
        self.dialogs: list = []
        self.data: List[List[str]] = []
        self._loading_error = False
        set_window_icon(self)
        self.setObjectName("MainWindow")
        self.setWindowTitle(WINDOW_TITLE)
        theme.set_role(self, "window")
        self.setupUi()
        self._fit_to_screen()
        MyComponentsUi._instance = self
        self.select_category("Solvents")

    # ------------------------------------------------------------------ интерфейс

    def setupUi(self):
        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = CategoryBar(self)
        self.sidebar.category_selected.connect(self.select_category)
        self.sidebar.import_requested.connect(self.import_components)
        self.sidebar.settings_requested.connect(self.open_settings)
        root.addWidget(self.sidebar)
        self.setting_btn = self.sidebar.settings_btn

        right = QtWidgets.QWidget(self)
        right.setObjectName("right_side")
        root.addWidget(right, 1)
        column = QtWidgets.QVBoxLayout(right)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        # -- заголовок: название категории, количество, поиск, «Добавить», меню
        self.toolbar = QtWidgets.QFrame(right)
        self.toolbar.setObjectName("toolbar")
        theme.set_role(self.toolbar, "toolbar")
        bar = QtWidgets.QHBoxLayout(self.toolbar)
        bar.setContentsMargins(20, 12, 12, 12)
        bar.setSpacing(8)
        self.title_label = QtWidgets.QLabel(self.toolbar)
        theme.set_role(self.title_label, "title")
        bar.addWidget(self.title_label)
        self.count_label = QtWidgets.QLabel(self.toolbar)
        theme.set_role(self.count_label, "caption")
        bar.addWidget(self.count_label, 0, Qt.AlignmentFlag.AlignBottom)
        bar.addStretch(1)

        self.search_lineEdit = SearchField(self.toolbar, "Поиск по названию, шифру, поставщику…")
        self.search_lineEdit.setMinimumWidth(200)
        self.search_lineEdit.setMaximumWidth(360)
        self.search_lineEdit.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                                           QtWidgets.QSizePolicy.Policy.Fixed)
        find_key = QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Find).toString(
            QtGui.QKeySequence.SequenceFormat.NativeText)
        self.search_lineEdit.setToolTip(f"Поиск в категории ({find_key}); Esc — очистить")
        self.search_lineEdit.textChanged.connect(self.search_result)
        bar.addWidget(self.search_lineEdit, 1)

        self.add_btn = DarkBtn_Ui(self.toolbar, "add")
        self.add_btn.setToolTip("Добавить компонент в категорию (%s)" % QtGui.QKeySequence(
            QtGui.QKeySequence.StandardKey.New).toString(QtGui.QKeySequence.SequenceFormat.NativeText))
        self.add_btn.clicked.connect(self.open_component_card)
        bar.addWidget(self.add_btn)

        self.menu_btn = QtWidgets.QPushButton(self.toolbar)
        theme.set_variant(self.menu_btn, "icon")
        self.menu_btn._glyph = ThemedGlyph(self.menu_btn, "more", "text2", 18)
        self.menu_btn.setToolTip("Ещё действия")
        self.menu_btn.setAccessibleName("Ещё действия")
        self.menu_btn.setFixedSize(32, 32)
        self.menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        menu = QtWidgets.QMenu(self.menu_btn)
        self.action_edit = menu.addAction("Открыть карточку", self.edit_component_card)
        self.action_delete = menu.addAction("Удалить выбранное…", self.delete_selected)
        menu.addSeparator()
        menu.addAction("Импорт из Excel…", self.import_components)
        menu.addAction("Хранилище и настройки…", self.open_settings)
        self.menu_btn.setMenu(menu)
        bar.addWidget(self.menu_btn)
        column.addWidget(self.toolbar)

        self.found_label = QtWidgets.QLabel(right)
        theme.set_role(self.found_label, "caption")
        self.found_label.setContentsMargins(20, 6, 20, 6)
        self.found_label.hide()
        column.addWidget(self.found_label)

        # -- таблица (или пустое состояние) и панель сведений
        content = QtWidgets.QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        self.stack = QtWidgets.QStackedWidget(right)
        self.table = ComponentsTable(self.stack)
        self.proxyModel = ComponentsProxyModel(self)
        self.model = ComponentsTableModel("Solvents", [], self)
        self.proxyModel.setSourceModel(self.model)
        self.table.setModel(self.proxyModel)
        self.table.doubleClicked.connect(self.edit_component_card)
        self.table.selectionModel().selectionChanged.connect(self._on_selection)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self._build_empty_page())
        content.addWidget(self.stack, 1)

        content.addWidget(Separator(Qt.Orientation.Vertical, right))
        self.details = DetailsPanel(right)
        self.details.edit_requested.connect(self.edit_component_card)
        self.details.delete_requested.connect(self.delete_selected)
        content.addWidget(self.details)
        column.addLayout(content, 1)
        self.del_btn = self.details.delete_btn

        # -- строка состояния
        self.status = QtWidgets.QStatusBar(right)
        self.status.setSizeGripEnabled(False)
        self.storage_label = QtWidgets.QLabel(self.status)
        self.selected_label = QtWidgets.QLabel(self.status)
        delete_key = "⌘⌫" if sys.platform == "darwin" else "Del"
        hints = QtWidgets.QLabel(f"Enter — открыть · {delete_key} — удалить", self.status)
        for label in (self.storage_label, self.selected_label, hints):
            theme.set_role(label, "caption")
        self.status.addWidget(self.storage_label, 1)
        self.status.addWidget(self.selected_label)
        self.status.addPermanentWidget(hints)
        column.addWidget(self.status)

        # -- горячие клавиши
        self._shortcut(QtGui.QKeySequence.StandardKey.Find, self.focus_search, self)
        self._shortcut(QtGui.QKeySequence.StandardKey.New, self.open_component_card, self)
        for key in (QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Delete),
                    QtGui.QKeySequence("Ctrl+Backspace")):
            self._shortcut(key, self.delete_selected, self.table)
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._shortcut(QtGui.QKeySequence(key), self.edit_component_card, self.table)
        self._shortcut(QtGui.QKeySequence(Qt.Key.Key_Down), self._focus_table, self.search_lineEdit)
        self._update_storage_label()

    def _shortcut(self, key, slot, widget):
        shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), widget)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(slot)
        return shortcut

    def _build_empty_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        theme.set_role(page, "page")
        layout = QtWidgets.QVBoxLayout(page)
        layout.addStretch(1)
        self.empty_label = QtWidgets.QLabel(page)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        theme.set_props(self.empty_label, tone="secondary")
        layout.addWidget(self.empty_label)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        self.empty_btn = QtWidgets.QPushButton(page)
        self.empty_btn.clicked.connect(self._on_empty_action)
        row.addWidget(self.empty_btn)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(2)
        return page

    def _fit_to_screen(self):
        screen = self.screen() or QtGui.QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.setMinimumSize(min(900, area.width()), min(520, area.height()))
        width = min(1280, area.width() - 40)
        height = min(800, area.height() - 40)
        self.resize(max(width, self.minimumWidth()), max(height, self.minimumHeight()))
        frame = self.frameGeometry()
        frame.moveCenter(area.center())
        self.move(max(area.left(), frame.left()), max(area.top(), frame.top()))

    # ------------------------------------------------------------------ данные

    def _update_storage_label(self):
        path = get_database_path()
        home = os.path.expanduser("~")
        shown = "~" + path[len(home):] if home and path.startswith(home) else path
        self.storage_label.setText(f"Хранилище: {shown}")
        self.storage_label.setToolTip(path)

    def _update_counts(self):
        for category in TABLE_DICT.values():
            try:
                self.sidebar.set_count(category, store.count_rows(category, self.db))
            except Exception:
                self.sidebar.set_count(category, None)

    def _load_rows(self, category: str) -> Optional[List[store.Row]]:
        try:
            return store.load_rows(category, self.db)
        except Exception as e:
            logging.error("Не удалось загрузить категорию %s", category, exc_info=True)
            self.model.set_rows([])  # C-37: не показывать данные прошлой категории
            self.data = []
            if dialogs.confirm(self, "Не удалось открыть хранилище компонентов.", ok_text="Выбрать файл…",
                               informative=f"{e}\n\nХранилище — файл базы (*.db) с вашими компонентами. "
                                           f"Выберите другой файл или верните файл по умолчанию:\n"
                                           f"{paths.default_database_path()}",
                               title="Хранилище компонентов"):
                file_name = choose_database_file(self)
                if file_name:
                    update_config_param("database_path", file_name)
                    self._update_storage_label()
                    try:
                        return store.load_rows(category, self.db)
                    except Exception:
                        logging.error("Выбранное хранилище тоже не открылось", exc_info=True)
                        dialogs.error(self, "Выбранный файл не похож на хранилище компонентов.",
                                      details=traceback.format_exc())
            return None

    def select_category(self, category: str, select_ids=()):
        """Показать категорию (и выделить строки с ``ID`` из ``select_ids``)."""
        changed = category != self.selected_category
        self.selected_category = category
        self.sidebar.select(category)
        rows = self._load_rows(category)
        self._loading_error = rows is None
        rows = rows or []
        if changed or self.model.category != category:
            model = ComponentsTableModel(category, rows, self)
            self.proxyModel.setSourceModel(model)
            self.model.deleteLater()
            self.model = model
            self._setup_columns()
            self.table.sortByColumn(model.name_index, Qt.SortOrder.AscendingOrder)
        else:
            self.model.set_rows(rows)
        self.data = [list(r.values) for r in rows]
        self.index_name = self.model.name_index
        self.title_label.setText(store.category_title(category))
        self.count_label.setText(count_text(category, len(rows)))
        self.sidebar.set_count(category, len(rows))
        if changed:
            self._update_counts()
        self._select_ids(select_ids)
        self._update_empty_state()
        self._on_selection()

    def reload(self, select_ids=()):
        if self.selected_category:
            self.select_category(self.selected_category, select_ids)

    def _setup_columns(self):
        header = self.table.horizontalHeader()
        metrics = self.table.fontMetrics()
        for i, column in enumerate(self.model.columns):
            header.setSectionResizeMode(i, QtWidgets.QHeaderView.ResizeMode.Interactive)
            width = max(int(column.width * 1.15), metrics.horizontalAdvance(column.label) + 32)
            if i == self.model.name_index:
                width = max(width, 240)
            self.table.setColumnWidth(i, width)

    def _select_ids(self, ids):
        ids = set(ids or ())
        selection = self.table.selectionModel()
        selection.clearSelection()
        first = None
        for row, record in enumerate(self.model.rows):
            if record.id in ids:
                index = self.proxyModel.mapFromSource(self.model.index(row, 0))
                if index.isValid():
                    selection.select(index, QtCore.QItemSelectionModel.SelectionFlag.Select |
                                     QtCore.QItemSelectionModel.SelectionFlag.Rows)
                    first = first or index
        if first is not None:
            selection.setCurrentIndex(first, QtCore.QItemSelectionModel.SelectionFlag.NoUpdate)
            self.table.scrollTo(first)

    # ------------------------------------------------------------------ поиск

    def focus_search(self):
        self.search_lineEdit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search_lineEdit.selectAll()

    def _focus_table(self):
        self.table.setFocus(Qt.FocusReason.OtherFocusReason)
        if not self.table.currentIndex().isValid() and self.proxyModel.rowCount():
            self.table.selectRow(0)

    def search_result(self, text: str):
        self.proxyModel.set_search(text)
        self._update_empty_state()
        self._on_selection()

    def _update_empty_state(self):
        total = self.model.rowCount()
        shown = self.proxyModel.rowCount()
        needle = self.search_lineEdit.text().strip()
        if needle:
            self.found_label.setText(f"Найдено {shown} из {total} по «{needle}»")
            self.found_label.show()
        else:
            self.found_label.hide()
        if shown:
            self.stack.setCurrentIndex(0)
            return
        title = store.category_title(self.selected_category or "")
        if self._loading_error:
            self.empty_label.setText("Хранилище компонентов не открылось.")
            self.empty_btn.setText("Выбрать хранилище…")
            self._empty_action = self.open_settings
        elif total:
            self.empty_label.setText(f"Ничего не найдено по «{needle}».\n"
                                     f"Всего в категории: {total}, все скрыты поиском.")
            self.empty_btn.setText("Сбросить поиск")
            self._empty_action = self.search_lineEdit.clear
        else:
            self.empty_label.setText(f"В категории «{title}» пока ничего нет.")
            self.empty_btn.setText("Добавить" if self.selected_category == store.PRODUCER else "Добавить компонент")
            self._empty_action = self.open_component_card
        self.stack.setCurrentIndex(1)

    def _on_empty_action(self):
        action = getattr(self, "_empty_action", None)
        if action is not None:
            action()

    # ------------------------------------------------------------------ выделение

    def selected_source_rows(self) -> List[int]:
        """Строки исходной модели под выделением (через ``mapToSource``), по порядку."""
        rows = set()
        for index in self.table.selectionModel().selectedRows():
            source = self.proxyModel.mapToSource(index)
            if source.isValid():
                rows.add(source.row())
        return sorted(rows)

    def selected_ids(self) -> List[int]:
        return [self.model.row_id(r) for r in self.selected_source_rows()]

    def _current_source_row(self, index=None) -> int:
        if isinstance(index, QtCore.QModelIndex) and index.isValid():
            proxy_index = index if index.model() is self.proxyModel else self.proxyModel.mapFromSource(index)
        else:
            proxy_index = self.table.currentIndex()
            selected = self.table.selectionModel().selectedRows()
            if selected and not self.table.selectionModel().isRowSelected(proxy_index.row(), QtCore.QModelIndex()):
                proxy_index = selected[0]
        if not proxy_index.isValid():
            return -1
        return self.proxyModel.mapToSource(proxy_index).row()

    def _on_selection(self, *_):
        rows = self.selected_source_rows()
        n = len(rows)
        self.selected_label.setText(f"Выбрано: {n}" if n else "")
        self.action_delete.setEnabled(bool(n))
        self.action_edit.setEnabled(n == 1)
        if n == 1:
            row = rows[0]
            url = None
            if self.model.category != store.PRODUCER:
                try:
                    found = self.db.search_records("url", self.model.category, (self.model.row_id(row),), "ID = ?")
                    url = found[0][0] if found else None
                except Exception:
                    logging.warning("Не удалось прочитать ссылку на ТДС", exc_info=True)
            self.details.show_row(self.model, row, url)
        else:
            self.details.show_empty(n)

    # ------------------------------------------------------------------ действия

    def open_component_card(self, *_):
        if self.selected_category is None:
            return None
        card = ComponentCard(self, self.selected_category)
        return self._show_card(card)

    def edit_component_card(self, index=None):
        row = self._current_source_row(index)
        if row < 0 or row >= self.model.rowCount():
            return None
        record_id = self.model.row_id(row)
        for card in self._open_cards():
            if getattr(card, "record_id", None) == record_id and card.category == self.model.category:
                card.raise_()
                card.activateWindow()
                return card
        card = EditComponentCard(self, self.model.category, self.model.row_name(row), record_id=record_id)
        return self._show_card(card)

    def _show_card(self, card):
        card.saved.connect(self._on_card_saved)
        card.destroyed.connect(lambda *_, c=card: self.dialogs.remove(c) if c in self.dialogs else None)
        self.dialogs.append(card)
        card.show()
        card.raise_()
        return card

    def _open_cards(self):
        result = []
        for card in self.dialogs:
            try:
                if isinstance(card, ComponentCard) and card.isVisible():
                    result.append(card)
            except RuntimeError:
                pass
        return result

    def _on_card_saved(self, category: str, record_id: int):
        if category == self.selected_category:
            self.reload([record_id] if record_id else ())
        else:
            self._update_counts()

    def delete_selected(self, *_):
        category = self.model.category
        rows = self.selected_source_rows()
        if not rows:
            return False
        ids = [self.model.row_id(r) for r in rows]
        names = [self.model.row_name(r) for r in rows]
        if len(names) == 1:
            text = f"Удалить «{names[0]}»?"
        else:
            text = f"Удалить {count_text(category, len(names))}?"
        informative = []
        if category != store.PRODUCER:
            usages = find_usages(names)
            if usages:
                informative.append(describe(usages) + "\nВ этих рецептурах компонент станет неизвестным («?»).")
        informative.append("Удаление можно отменить в уведомлении внизу окна.")
        if not dialogs.confirm(self, text, ok_text="Удалить", destructive=True,
                               informative="\n\n".join(informative), title="Удаление"):
            return False
        try:
            snapshot = store.delete_rows(category, ids, self.db)
        except Exception:
            logging.error("Не удалось удалить компоненты", exc_info=True)
            dialogs.error(self, "Не удалось удалить.", details=traceback.format_exc())
            return False
        self.reload()
        message = f"«{names[0]}» удалён" if len(names) == 1 else f"Удалено: {count_text(category, len(names))}"
        self.last_deleted = snapshot
        dialogs.toast(self, message, action_text="Отменить",
                      action=lambda s=snapshot: self.undo_delete(s), timeout_ms=10000)
        return True

    def undo_delete(self, snapshot: store.Snapshot):
        try:
            restored = store.restore_rows(snapshot, self.db)
        except Exception:
            logging.error("Не удалось восстановить компоненты", exc_info=True)
            dialogs.error(self, "Не удалось восстановить удалённое.", details=traceback.format_exc())
            return []
        if snapshot.table == self.selected_category:
            self.reload(restored)
        else:
            self._update_counts()
        dialogs.toast(self, "Восстановлено", timeout_ms=3000)
        return restored

    def import_components(self, *_):
        if run_import(self) is not None:
            self.reload()
            self._update_counts()

    def open_settings(self, *_):
        for d in self.dialogs:
            try:
                if isinstance(d, SettingsWindow) and d.isVisible():
                    d.raise_()
                    d.activateWindow()
                    return d
            except RuntimeError:
                pass
        dialog = SettingsWindow(self)
        dialog.storage_changed.connect(self._on_storage_changed)
        dialog.imported.connect(self.reload)
        dialog.destroyed.connect(lambda *_, d=dialog: self.dialogs.remove(d) if d in self.dialogs else None)
        self.dialogs.append(dialog)
        dialog.show()
        return dialog

    def _on_storage_changed(self, *_):
        self._update_storage_label()
        self.reload()
        self._update_counts()

    # ------------------------------------------------------------------ закрытие

    def closeEvent(self, event: QtGui.QCloseEvent):
        for card in self._open_cards():
            if not card.close():  # карточка спросит про несохранённые изменения
                event.ignore()
                return
        MyComponentsUi._instance = None
        super().closeEvent(event)
