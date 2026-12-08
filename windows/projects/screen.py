"""Экран «Проекты» (бывший ``projects.Projects_Ui``) по макету docs/ux/mockups/projects.html.

Слева — логотип, поиск рецептур, список проектов с числом рецептур, «Новый проект», «Моя лаборатория»,
«Профиль». Справа — тулбар проекта, требования ТЗ, итерации с карточками рецептур, пустые состояния.

* Удаление проекта, итерации и рецептуры — в корзину с «Отменить» в тосте (U-05).
* Повторное открытие рецептуры активирует уже открытое окно (C-24); переименование и удаление при
  открытых окнах рецептур запрещено с объяснением (C-25).
* Встроенные «Тарировочные кривые» не показывают «Изменить/Удалить» (U-20).
* Состояние — в экземпляре, а не в атрибутах классов (C-30); ``Projects_Ui.instance`` оставлен для
  совместимости.
"""
from __future__ import annotations

import logging
from typing import Dict, Iterable, List, Optional, Tuple

import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import dialogs, paths, theme, trash
from windows.projects import icons, store
from windows.projects.about import AppInfoDialog, UserProfileDialog
from windows.projects.chart import open_chart
from windows.projects.iteration import IterationSection
from windows.projects.project_dialogs import ProjectDialog
from windows.projects.recipe_card import RecipeCard, badge, plural
from windows.projects.search import SearchField
from windows.projects.widgets import Divider, ElidedLabel, FlowLayout, label

_log = logging.getLogger(__name__)

SIDEBAR_WIDTH = 248
MAX_CHIPS = 10
UNDO_TIMEOUT_MS = 8000


def native_shortcut(key) -> str:
    return QtGui.QKeySequence(key).toString(QtGui.QKeySequence.SequenceFormat.NativeText)


class EmptyState(QtWidgets.QWidget):
    """Пустое состояние: значок, заголовок, подсказка и кнопка действия (U-19)."""

    def __init__(self, icon_name: str, title: str, text: str, action_text: Optional[str] = None,
                 action=None, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(24, 48, 24, 48)
        layout.setSpacing(8)
        layout.addStretch(1)
        pic = QtWidgets.QLabel(self)
        icons.set_icon(pic, icon_name, "text3", 40)
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(pic)
        heading = label(title, self, role="title")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        heading.setWordWrap(True)
        layout.addWidget(heading)
        hint = label(text, self, tone="secondary")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.button = None
        if action_text:
            self.button = QtWidgets.QPushButton(action_text, self)
            theme.set_variant(self.button, "primary")
            icons.set_icon(self.button, "plus", "onAccent", 16)
            self.button.clicked.connect(action)
            row = QtWidgets.QHBoxLayout()
            row.addStretch(1)
            row.addWidget(self.button)
            row.addStretch(1)
            layout.addSpacing(8)
            layout.addLayout(row)
        layout.addStretch(2)


class ProjectListItem(QtWidgets.QWidget):
    """Строка списка проектов: значок, имя с многоточием, число рецептур."""

    def __init__(self, name: str, count: int, curves: bool, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lo = QtWidgets.QHBoxLayout(self)
        lo.setContentsMargins(4, 0, 8, 0)
        lo.setSpacing(8)
        pic = QtWidgets.QLabel(self)
        icons.set_icon(pic, "chart" if curves else "folder", "text2", 16)
        lo.addWidget(pic)
        self.name = ElidedLabel(name, self)
        lo.addWidget(self.name, 1)
        self.count = label(str(count), self, role="caption")
        self.count.setToolTip(f"{count} {plural(count, ('рецептура', 'рецептуры', 'рецептур'))}")
        lo.addWidget(self.count)

    def set_selected(self, selected: bool):
        font = QtGui.QFont(self.name.font())
        font.setWeight(QtGui.QFont.Weight.DemiBold if selected else QtGui.QFont.Weight.Normal)
        self.name.setFont(font)


class ProjectsScreen(QtWidgets.QWidget):
    """Экран проектов. Методы с прежними именами (``select_project``, ``add_project``, ``open_search`` …)
    вызываются из главного меню (main.py) и окна рецептуры (``project_window.select_project``)."""

    project_selected = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        theme.set_role(self, "window")
        self.list_projects: List[str] = []
        self.selected_project = ""
        self.search_query = ""
        self.sections: List[IterationSection] = []
        self.dialogs: List[QtWidgets.QWidget] = []
        self._recipe_windows: List[QtWidgets.QWidget] = []
        self._summary_cache: Dict[Tuple[str, str, str], store.RecipeSummary] = {}
        self.last_toast = None

        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())
        root.addWidget(self._build_main(), 1)

        self.load_list_projects()
        self.show_empty_state()
        theme.manager().changed.connect(self._on_theme_changed)
        QtCore.QTimer.singleShot(0, self._install_shortcuts)

    # ================================================================= каркас

    def _build_sidebar(self) -> QtWidgets.QWidget:
        side = QtWidgets.QWidget(self)
        theme.set_role(side, "sidebar")
        side.setFixedWidth(SIDEBAR_WIDTH)
        lo = QtWidgets.QVBoxLayout(side)
        lo.setContentsMargins(12, 14, 12, 12)
        lo.setSpacing(6)

        self.logo = icons.Logo(side)
        lo.addWidget(self.logo)
        lo.addSpacing(8)

        self.search_field = SearchField(side)
        self.search_field.query_changed.connect(self.run_search)
        self.search_field.submitted.connect(self.focus_first_card)
        lo.addWidget(self.search_field)
        lo.addSpacing(6)

        head = QtWidgets.QHBoxLayout()
        head.setContentsMargins(4, 0, 0, 0)
        head.addWidget(label("ПРОЕКТЫ", side, role="label"))
        head.addStretch(1)
        lo.addLayout(head)

        self.listView = QtWidgets.QListWidget(side)
        theme.set_role(self.listView, "sidebar-list")
        self.listView.setAccessibleName("Проекты")
        self.listView.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.listView.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.listView.currentRowChanged.connect(self._on_row_changed)
        self.listView.itemActivated.connect(lambda _: self.focus_first_card())
        self.listView.installEventFilter(self)
        lo.addWidget(self.listView, 1)

        self.add_project_btn = QtWidgets.QPushButton("Новый проект", side)
        theme.set_variant(self.add_project_btn, "link")
        icons.set_icon(self.add_project_btn, "plus", "accent", 16)
        self.add_project_btn.setToolTip(f"Создать проект ({native_shortcut(QtGui.QKeySequence.StandardKey.New)})")
        self.add_project_btn.clicked.connect(self.add_project)
        lo.addWidget(self.add_project_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        lo.addSpacing(6)
        lo.addWidget(Divider(side))
        self.components = QtWidgets.QPushButton("Моя лаборатория", side)
        self.settings_btn = QtWidgets.QPushButton("Профиль", side)
        for button, name, tip, slot in ((self.components, "flask", "Компоненты и склад (Ctrl+L)",
                                         self.open_my_components),
                                        (self.settings_btn, "settings", "Имя, e-mail и компания пользователя",
                                         self.open_settings)):
            theme.set_variant(button, "ghost")
            icons.set_icon(button, name, "text2", 18)
            button.setToolTip(tip)
            button.clicked.connect(slot)
            lo.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        return side

    def _build_main(self) -> QtWidgets.QWidget:
        main = QtWidgets.QWidget(self)
        lo = QtWidgets.QVBoxLayout(main)
        lo.setContentsMargins(0, 0, 0, 0)
        lo.setSpacing(0)

        self.toolbar = QtWidgets.QWidget(main)
        theme.set_role(self.toolbar, "toolbar")
        self.toolbar.setMinimumHeight(56)
        bar = QtWidgets.QHBoxLayout(self.toolbar)
        bar.setContentsMargins(20, 8, 12, 8)
        bar.setSpacing(8)
        self.label_name_project = ElidedLabel("", self.toolbar, role="display")
        self.label_name_project.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred,
                                              QtWidgets.QSizePolicy.Policy.Preferred)
        bar.addWidget(self.label_name_project)
        self.meta_label = ElidedLabel("", self.toolbar, role="caption")
        bar.addWidget(self.meta_label, 1)
        self.edit_btn = icons.icon_button(self.toolbar, "pencil", "Изменить проект")
        self.edit_btn.clicked.connect(self.edit_project)
        bar.insertWidget(1, self.edit_btn)

        self.reset_search_btn = QtWidgets.QPushButton("Сбросить поиск", self.toolbar)
        icons.set_icon(self.reset_search_btn, "x", "text2", 16)
        self.reset_search_btn.clicked.connect(self.clear_search)
        bar.addWidget(self.reset_search_btn)

        self.add_iter_btn = QtWidgets.QPushButton("Новая итерация", self.toolbar)
        theme.set_variant(self.add_iter_btn, "primary")
        icons.set_icon(self.add_iter_btn, "plus", "onAccent", 16)
        self.add_iter_btn.setToolTip("Добавить итерацию — серию рецептур для сравнения")
        self.add_iter_btn.clicked.connect(self.add_iter)
        bar.addWidget(self.add_iter_btn)

        self.more_btn = icons.icon_button(self.toolbar, "more", "Действия с проектом")
        self.project_menu = QtWidgets.QMenu(self.more_btn)
        self.edit_action = self.project_menu.addAction(icons.icon("pencil"), "Изменить проект…", self.edit_project)
        self.project_menu.addSeparator()
        self.delete_action = self.project_menu.addAction(icons.icon("trash", "danger"), "Удалить проект…",
                                                         self.del_project)
        self.more_btn.setMenu(self.project_menu)
        bar.addWidget(self.more_btn)
        lo.addWidget(self.toolbar)

        self.scrollArea = QtWidgets.QScrollArea(main)
        self.scrollArea.setWidgetResizable(True)
        self.scrollArea.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scrollArea.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        lo.addWidget(self.scrollArea, 1)
        self._new_content()
        return main

    def _new_content(self):
        """Новая страница содержимого (старая удаляется целиком — без утечек виджетов)."""
        self.sections = []
        self.content = QtWidgets.QWidget()
        theme.set_role(self.content, "window")
        self.main_grid = QtWidgets.QVBoxLayout(self.content)
        self.main_grid.setContentsMargins(24, 16, 24, 32)
        self.main_grid.setSpacing(24)
        old = self.scrollArea.takeWidget()
        self.scrollArea.setWidget(self.content)
        if old is not None:
            old.deleteLater()

    def _set_toolbar(self, title: str, meta: str = "", project_actions: bool = False, search: bool = False):
        self.label_name_project.setText(title)
        self.meta_label.setText(meta)
        editable = project_actions and self.selected_project != store.CURVES_PROJECT
        self.edit_btn.setVisible(editable)
        self.edit_action.setEnabled(editable)
        self.delete_action.setEnabled(editable)
        self.more_btn.setVisible(editable)
        self.add_iter_btn.setVisible(project_actions)
        self.reset_search_btn.setVisible(search)
        title_text = f"ЛКМщик — {title}" if title else "ЛКМщик — Проекты"
        if self.window() is not None and self.window() is not self:
            self.window().setWindowTitle(title_text)

    # ================================================================= список проектов

    def load_list_projects(self):
        self.list_projects = sorted(paths.list_projects(), key=lambda n: (n == store.CURVES_PROJECT, n.casefold()))
        self.listView.blockSignals(True)
        self.listView.clear()
        for name in self.list_projects:
            _, count = store.project_counts(name)
            shown = store.display_name(name) if name == store.CURVES_PROJECT else name
            item = QtWidgets.QListWidgetItem(shown)  # текст — для поиска набором; рисует его виджет ниже
            item.setForeground(QtGui.QColor(0, 0, 0, 0))
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, f"{shown}, {count} рецептур")
            item.setSizeHint(QtCore.QSize(0, 32))
            self.listView.addItem(item)
            self.listView.setItemWidget(item, ProjectListItem(shown, count, name == store.CURVES_PROJECT))
        row = self.list_projects.index(self.selected_project) if self.selected_project in self.list_projects \
            and not self.search_query else -1
        self.listView.setCurrentRow(row)
        self._mark_selected(row)
        self.listView.blockSignals(False)

    def _mark_selected(self, row: int):
        for i in range(self.listView.count()):
            widget = self.listView.itemWidget(self.listView.item(i))
            if isinstance(widget, ProjectListItem):
                widget.set_selected(i == row)

    def _on_row_changed(self, row: int):
        self._mark_selected(row)
        if 0 <= row < len(self.list_projects):
            name = self.list_projects[row]
            if self.search_query:
                self.search_field.blockSignals(True)
                self.search_field.clear()
                self.search_field.blockSignals(False)
                self.search_query = ""
                self.search_field._last = ""
            if name != self.selected_project or not self.sections:
                self.select_project(name)

    def eventFilter(self, obj, event):
        if obj is self.listView and event.type() == QtCore.QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Delete or (event.key() == Qt.Key.Key_Backspace and
                                                    event.modifiers() & Qt.KeyboardModifier.ControlModifier):
                self.del_project()
                return True
        return super().eventFilter(obj, event)

    # ================================================================= проект

    def select_project(self, name: str, _filter=None):
        """Показать проект ``name`` (вызывается и окном рецептуры после сохранения)."""
        if name not in paths.list_projects():
            self.load_list_projects()
            self.selected_project = ""
            self.show_empty_state()
            return
        same = name == self.selected_project and not self.search_query
        scroll = self.scrollArea.verticalScrollBar().value() if same else 0
        focused = self._focused_card_key() if same else None
        self.selected_project = name
        self._summary_cache.clear()
        if name not in self.list_projects or self.listView.currentRow() != self.list_projects.index(name):
            self.load_list_projects()
        else:
            self._refresh_counts()
        self.load_data_project()
        if same:
            QtCore.QTimer.singleShot(0, lambda: self.scrollArea.verticalScrollBar().setValue(scroll))
            if focused:
                self.focus_card(*focused)
        self.project_selected.emit(name)

    def _refresh_counts(self):
        for i, name in enumerate(self.list_projects):
            widget = self.listView.itemWidget(self.listView.item(i))
            if isinstance(widget, ProjectListItem):
                count = store.project_counts(name)[1]
                widget.count.setText(str(count))

    def load_data_project(self, _filter=None):
        project = self.selected_project
        self._new_content()
        info = store.load_project(project)
        iterations = sorted(paths.list_iterations(project), key=str.casefold)
        sections = []
        total = 0
        for iteration in iterations:
            try:
                names = store.list_recipes(project, iteration)
            except Exception as error:  # noqa: BLE001
                _log.warning("Не удалось прочитать итерацию %s / %s", project, iteration, exc_info=True)
                bad = label(f"Итерация «{iteration}» не читается: {error}", self.content, tone="danger")
                self.main_grid.addWidget(bad)
                continue
            summaries = [store.load_summary(project, iteration, n) for n in names]
            total += len(summaries)
            sections.append((iteration, summaries))

        shown = store.display_name(project) if project == store.CURVES_PROJECT else project
        meta = f"{len(iterations)} {plural(len(iterations), ('итерация', 'итерации', 'итераций'))} · " \
               f"{total} {plural(total, ('рецептура', 'рецептуры', 'рецептур'))}"
        self._set_toolbar(shown, meta, project_actions=True)

        if not iterations:
            hint = ("Кривая — итерация с рецептурами-точками." if project == store.CURVES_PROJECT else
                    "Итерация — серия рецептур, которые вы сравниваете между собой.")
            self.empty = EmptyState("folder", "В проекте пока нет итераций", hint, "Новая итерация",
                                    self.add_iter, self.content)
            self.main_grid.addWidget(self.empty, 1)
            self.fix_tab_order()
            return

        self._add_requirements(info)
        for iteration, summaries in sections:
            self._add_section(IterationSection(project, iteration, summaries, self.content))
        add = QtWidgets.QPushButton("Новая итерация", self.content)
        theme.set_variant(add, "link")
        icons.set_icon(add, "plus", "accent", 16)
        add.clicked.connect(self.add_iter)
        self.add_iter_link = add
        self.main_grid.addWidget(add, alignment=Qt.AlignmentFlag.AlignLeft)
        self.main_grid.addStretch(1)
        self.fix_tab_order()

    def _add_requirements(self, info: store.ProjectInfo):
        requirements = [(p, v) for p, v in info.requirements()]
        box = QtWidgets.QWidget(self.content)
        lo = QtWidgets.QVBoxLayout(box)
        lo.setContentsMargins(0, 0, 0, 0)
        lo.setSpacing(6)
        if requirements:
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(label("ТЗ проекта:", box, role="label"), 0, Qt.AlignmentFlag.AlignTop)
            chips = QtWidgets.QWidget(box)
            flow = FlowLayout(chips, spacing=6)
            for name, value in requirements[:MAX_CHIPS]:
                text = f"{name}: {store.format_number(value)}" if value.strip() else name
                chip = badge(chips, text, category="Producer")
                chip.setToolTip(text)
                flow.addWidget(chip)
            rest = requirements[MAX_CHIPS:]
            if rest:
                more = badge(chips, f"+{len(rest)}", category="Producer")
                more.setToolTip("\n".join(f"{n}: {v}" for n, v in rest))
                flow.addWidget(more)
            row.addWidget(chips, 1)
            lo.addLayout(row)
        legend = label("✓ в норме    ✕ вне ТЗ    — не измерено", box, role="caption")
        legend.setToolTip("Статусы характеристик в карточках рецептур")
        lo.addWidget(legend, alignment=Qt.AlignmentFlag.AlignRight)
        self.main_grid.addWidget(box)

    def _add_section(self, section: IterationSection):
        section.open_recipe.connect(self.open_recipe)
        section.delete_recipe.connect(self.delete_recipe)
        section.add_recipe.connect(self.add_recepture)
        section.delete_iteration.connect(self.del_iter)
        section.chart_requested.connect(self.open_chart)
        self.sections.append(section)
        self.main_grid.addWidget(section)

    def show_empty_state(self):
        self._new_content()
        self._set_toolbar("Проекты")
        if self.list_projects:
            state = EmptyState("folder", "Выберите проект слева",
                               "или создайте новый — в нём будут итерации и рецептуры.",
                               "Новый проект", self.add_project, self.content)
        else:
            state = EmptyState("folder", "Проектов пока нет",
                               "Создайте первый проект: задайте требования ТЗ и добавьте итерации рецептур.",
                               "Новый проект", self.add_project, self.content)
        self.empty = state
        self.main_grid.addWidget(state, 1)
        self.fix_tab_order()

    # ================================================================= фокус и клавиатура

    def _install_shortcuts(self):
        """Ctrl/Cmd+F и Ctrl/Cmd+N — если их не дало главное меню (иначе сочетание стало бы неоднозначным)."""
        window = self.window()
        if not hasattr(window, "find_action"):
            find = QtGui.QShortcut(QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Find), self)
            find.setContext(Qt.ShortcutContext.WindowShortcut)
            find.activated.connect(self.open_search)
        if not hasattr(window, "new_project_action"):
            new = QtGui.QShortcut(QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.New), self)
            new.setContext(Qt.ShortcutContext.WindowShortcut)
            new.activated.connect(self.add_project)

    def all_cards(self) -> List[RecipeCard]:
        return [card for section in self.sections for card in section.cards]

    def focus_first_card(self):
        cards = self.all_cards()
        if cards:
            cards[0].setFocus(Qt.FocusReason.TabFocusReason)

    def focus_card(self, project: str, iteration: str, name: str) -> bool:
        for card in self.all_cards():
            if (card.project, card.iteration, card.name) == (project, iteration, name):
                card.setFocus(Qt.FocusReason.OtherFocusReason)
                return True
        return False

    def _focused_card_key(self) -> Optional[Tuple[str, str, str]]:
        widget = QtWidgets.QApplication.focusWidget()
        if isinstance(widget, RecipeCard):
            return widget.project, widget.iteration, widget.name
        return None

    def fix_tab_order(self):
        chain: List[QtWidgets.QWidget] = [self.search_field, self.listView, self.add_project_btn, self.components,
                                          self.settings_btn]
        chain += [w for w in (self.edit_btn, self.reset_search_btn, self.add_iter_btn, self.more_btn)
                  if not w.isHidden()]
        for section in self.sections:
            chain += section.focusable()
        if getattr(self, "empty", None) is not None and shiboken6.isValid(self.empty) and self.empty.button:
            chain.append(self.empty.button)
        link = getattr(self, "add_iter_link", None)
        if link is not None and shiboken6.isValid(link) and link.parent() is self.content:
            chain.append(link)
        window = self.window()
        chain = [w for w in chain if shiboken6.isValid(w) and w.window() is window]
        for first, second in zip(chain, chain[1:]):
            QtWidgets.QWidget.setTabOrder(first, second)

    def _on_theme_changed(self, *_):
        if shiboken6.isValid(self):
            icons.refresh_icons(self)
            self.search_field.refresh_icon()

    # ================================================================= поиск (U-07)

    def open_search(self):
        """Ctrl/Cmd+F: фокус в поле поиска."""
        self.window().raise_()
        self.search_field.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search_field.selectAll()

    def clear_search(self):
        self.search_field.clear()
        self.search_field.flush()

    def _cached_summary(self, project, iteration, name) -> store.RecipeSummary:
        key = (project, iteration, name)
        if key not in self._summary_cache:
            self._summary_cache[key] = store.load_summary(project, iteration, name)
        return self._summary_cache[key]

    def run_search(self, query: str):
        query = query.strip()
        if len(query) < store.MIN_QUERY:
            if self.search_query:
                self.search_query = ""
                if self.selected_project in paths.list_projects():
                    self.load_list_projects()
                    self.select_project(self.selected_project)
                else:
                    self.show_empty_state()
            return
        self.search_query = query
        self._summary_cache.clear()
        self.listView.blockSignals(True)
        self.listView.setCurrentRow(-1)
        self._mark_selected(-1)
        self.listView.blockSignals(False)
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            hits = store.search(query, summary_loader=self._cached_summary)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.show_search_results(query, hits)

    def show_search_results(self, query: str, hits: List[store.SearchHit]):
        self._new_content()
        count = len(hits)
        self._set_toolbar("Результаты поиска",
                          f"{count} {plural(count, ('рецептура', 'рецептуры', 'рецептур'))} по «{query}»",
                          search=True)
        if not hits:
            self.empty = EmptyState("search", f"Ничего не найдено по «{query}»",
                                    "Проверьте написание или поищите по другому компоненту.", None, None,
                                    self.content)
            reset = QtWidgets.QPushButton("Сбросить поиск", self.empty)
            reset.clicked.connect(self.clear_search)
            self.empty.layout().insertWidget(self.empty.layout().count() - 1, reset,
                                             alignment=Qt.AlignmentFlag.AlignHCenter)
            self.empty.button = reset
            self.main_grid.addWidget(self.empty, 1)
            self.fix_tab_order()
            return
        groups: Dict[Tuple[str, str], List[store.RecipeSummary]] = {}
        for hit in hits:
            groups.setdefault((hit.project, hit.iteration), []).append(
                self._cached_summary(hit.project, hit.iteration, hit.recipe))
        for (project, iteration), summaries in groups.items():
            self._add_section(IterationSection(project, iteration, summaries, self.content, search=True))
        self.main_grid.addStretch(1)
        self.fix_tab_order()

    def refresh(self):
        """Перерисовать текущее состояние (проект или результаты поиска)."""
        if self.search_query:
            self.load_list_projects()
            self.run_search_now()
        elif self.selected_project:
            self.select_project(self.selected_project)
        else:
            self.load_list_projects()
            self.show_empty_state()

    def run_search_now(self):
        query, self.search_query = self.search_query, ""
        self.run_search(query)

    # ================================================================= окна рецептур (C-24, C-25)

    def recipe_windows(self, project: Optional[str] = None, iteration: Optional[str] = None,
                       name: Optional[str] = None) -> List[QtWidgets.QWidget]:
        """Открытые окна рецептур (видимые), отфильтрованные по проекту/итерации/имени."""
        candidates = list(self._recipe_windows)
        candidates += [w for w in QtWidgets.QApplication.topLevelWidgets()
                       if w.__class__.__name__ == "ReceptureWindow" and w not in candidates]
        alive = [w for w in candidates if shiboken6.isValid(w) and w.isVisible()]
        self._recipe_windows = [w for w in self._recipe_windows if w in alive]
        result = []
        for window in alive:
            if project is not None and getattr(window, "project", None) != project:
                continue
            if iteration is not None and getattr(window, "iter", None) != iteration:
                continue
            if name is not None and getattr(window, "name", None) != name:
                continue
            result.append(window)
        return result

    def open_recipe(self, project: str, iteration: str, name: str, is_new: bool = False):
        existing = self.recipe_windows(project, iteration, name)
        if existing:
            window = existing[0]
            if window.isMinimized():
                window.showNormal()
            window.raise_()
            window.activateWindow()
            return window
        try:
            from recepture import ReceptureWindow
            window = ReceptureWindow(project, iteration, name, project_window=self, is_new=is_new)
        except Exception as error:  # noqa: BLE001
            _log.error("Не удалось открыть рецептуру %s / %s / %s", project, iteration, name, exc_info=True)
            dialogs.error(self, f"Не удалось открыть рецептуру «{name}».", details=str(error))
            return None
        self._recipe_windows.append(window)
        window.show()
        return window

    def _busy_message(self, windows: List[QtWidgets.QWidget], what: str) -> str:
        names = ", ".join(f"«{getattr(w, 'name', '')}»" for w in windows[:3])
        more = f" и ещё {len(windows) - 3}" if len(windows) > 3 else ""
        return f"Открыты окна рецептур {names}{more}. Закройте их, чтобы {what}."

    def _rename_guard(self, project: str) -> Optional[str]:
        windows = self.recipe_windows(project)
        return self._busy_message(windows, "переименовать проект") if windows else None

    # ================================================================= добавление

    def add_project(self):
        if ProjectDialog.instance is not None and shiboken6.isValid(ProjectDialog.instance):
            ProjectDialog.instance.raise_()
            ProjectDialog.instance.activateWindow()
            return ProjectDialog.instance
        dialog = ProjectDialog(self.window())
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.saved.connect(self._on_project_saved)
        self.dialogs.append(dialog)
        dialog.open()
        return dialog

    def edit_project(self):
        project = self.selected_project
        if not project or project == store.CURVES_PROJECT or self.search_query:
            return None  # U-20: кнопки для «Тарировочных кривых» скрыты
        if ProjectDialog.instance is not None and shiboken6.isValid(ProjectDialog.instance):
            ProjectDialog.instance.raise_()
            return ProjectDialog.instance
        dialog = ProjectDialog(self.window(), project, rename_guard=self._rename_guard)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.saved.connect(self._on_project_saved)
        self.dialogs.append(dialog)
        dialog.open()
        return dialog

    def _on_project_saved(self, name: str):
        self.clear_search()
        self.selected_project = name
        self.load_list_projects()
        self.select_project(name)

    def _ask_name(self, title: str, prompt: str, kind: str, existing: Iterable[str]) -> Optional[str]:
        """Спросить имя, пока оно не станет допустимым (C-24, C-27). None — отмена."""
        existing = list(existing)
        text = ""
        while True:
            answer = dialogs.ask_text(self, title, prompt, text, ok_text="Создать")
            if answer is None:
                return None
            error = store.name_error(answer, kind, existing)
            if error is None:
                return store.normalize_name(answer)
            dialogs.warning(self, error, title=title)
            text = answer

    def add_iter(self):
        project = self.selected_project
        if not project:
            return None
        name = self._ask_name("Новая итерация", f"Название итерации в проекте «{project}»:", store.KIND_ITERATION,
                              paths.list_iterations(project))
        if name is None:
            return None
        try:
            store.create_iteration(project, name)
        except (store.InvalidName, OSError) as error:
            dialogs.error(self, "Не удалось создать итерацию.", details=str(error))
            return None
        self.select_project(project)
        section = next((s for s in self.sections if s.iteration == name), None)
        if section is not None:
            section.add_tile.setFocus()
            self.scrollArea.ensureWidgetVisible(section)
        return name

    def add_recepture(self, project: str, iteration: str):
        name = self._ask_name("Новая рецептура", f"Название рецептуры в итерации «{store.display_name(iteration)}»:",
                              store.KIND_RECIPE, store.recipe_names(project, iteration))
        if name is None:
            return None
        return self.open_recipe(project, iteration, name, is_new=True)

    # ================================================================= удаление (U-05)

    def _undo(self, item: trash.TrashItem, project: Optional[str] = None):
        try:
            restored = store.restore(item)
        except Exception as error:  # noqa: BLE001
            dialogs.error(self, "Не удалось восстановить из корзины.", details=str(error))
            return
        self.load_list_projects()
        if project:
            self.select_project(project)
        else:
            self.refresh()
        if restored.name != item.name:
            dialogs.toast(self, f"Восстановлено как «{restored.name}»")

    def _toast_deleted(self, text: str, item: trash.TrashItem, project: Optional[str]):
        self.last_toast = dialogs.toast(self, text, action_text="Отменить",
                                        action=lambda: self._undo(item, project), timeout_ms=UNDO_TIMEOUT_MS)

    def delete_recipe(self, project: str, iteration: str, name: str) -> Optional[trash.TrashItem]:
        windows = self.recipe_windows(project, iteration, name)
        if windows:
            dialogs.warning(self, f"Рецептура «{name}» открыта в отдельном окне.",
                            informative="Закройте окно рецептуры, чтобы удалить её.")
            return None
        if not dialogs.confirm(self, f"Удалить рецептуру «{name}»?", ok_text="Удалить", destructive=True,
                               informative="Рецептура попадёт в корзину; удаление можно отменить."):
            return None
        try:
            item = store.delete_recipe(project, iteration, name)
        except Exception as error:  # noqa: BLE001
            dialogs.error(self, f"Не удалось удалить рецептуру «{name}».", details=str(error))
            return None
        self.refresh()
        self._toast_deleted(f"Рецептура «{name}» удалена", item, None)
        return item

    def del_iter(self, project: Optional[str] = None, iteration: Optional[str] = None) -> Optional[trash.TrashItem]:
        project = project or self.selected_project
        if iteration is None:
            return None
        windows = self.recipe_windows(project, iteration)
        if windows:
            dialogs.warning(self, f"В итерации «{store.display_name(iteration)}» есть открытые рецептуры.",
                            informative=self._busy_message(windows, "удалить итерацию"))
            return None
        count = len(store.recipe_names(project, iteration))
        if not dialogs.confirm(self, f"Удалить итерацию «{store.display_name(iteration)}»?", ok_text="Удалить",
                               destructive=True,
                               informative=f"В ней {count} {plural(count, ('рецептура', 'рецептуры', 'рецептур'))}. "
                                           "Итерация попадёт в корзину; удаление можно отменить."):
            return None
        try:
            item = store.delete_iteration(project, iteration)
        except Exception as error:  # noqa: BLE001
            dialogs.error(self, "Не удалось удалить итерацию.", details=str(error))
            return None
        self.select_project(project)
        self._toast_deleted(f"Итерация «{store.display_name(iteration)}» удалена", item, project)
        return item

    def del_project(self) -> Optional[trash.TrashItem]:
        name = self.selected_project
        if not name or self.search_query or name == store.CURVES_PROJECT:
            return None  # U-20, C-27: пустое имя никогда не превращается в путь saves/
        windows = self.recipe_windows(name)
        if windows:
            dialogs.warning(self, f"В проекте «{name}» есть открытые рецептуры.",
                            informative=self._busy_message(windows, "удалить проект"))
            return None
        iterations, recipes = store.project_counts(name)
        if not dialogs.confirm(
                self, f"Удалить проект «{name}»?", ok_text="Удалить", destructive=True,
                informative=f"{iterations} {plural(iterations, ('итерация', 'итерации', 'итераций'))}, "
                            f"{recipes} {plural(recipes, ('рецептура', 'рецептуры', 'рецептур'))}. "
                            "Проект попадёт в корзину; удаление можно отменить."):
            return None
        try:
            item = store.delete_project(name)
        except Exception as error:  # noqa: BLE001
            dialogs.error(self, f"Не удалось удалить проект «{name}».", details=str(error))
            return None
        self.selected_project = ""
        self.load_list_projects()
        self.show_empty_state()
        self._toast_deleted(f"Проект «{name}» удалён", item, name)
        return item

    # ================================================================= прочие окна

    def open_chart(self, section: IterationSection):
        if not section.models():
            dialogs.info(self, "В итерации нет рецептур — строить график не по чему.")
            return None
        chart = open_chart(section, self.window())
        self.dialogs.append(chart)
        return chart

    def open_my_components(self):
        from newReactives import MyComponentsUi
        if getattr(MyComponentsUi, "_instance", None):
            for widget in QtWidgets.QApplication.topLevelWidgets():
                if isinstance(widget, MyComponentsUi) and widget.isVisible():
                    widget.raise_()
                    widget.activateWindow()
            return None
        dialog = MyComponentsUi()
        self.dialogs.append(dialog)
        dialog.show()
        return dialog

    def _open_dialog(self, cls):
        for dialog in self.dialogs:
            if isinstance(dialog, cls) and shiboken6.isValid(dialog) and dialog.isVisible():
                dialog.raise_()
                dialog.activateWindow()
                return dialog
        dialog = cls(self.window())
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.dialogs = [d for d in self.dialogs if shiboken6.isValid(d)] + [dialog]
        dialog.open()
        return dialog

    def _open_app_settings(self, page: str):
        """Общие настройки приложения (windows/app_settings.py, B5), если модуль есть; иначе — свой диалог."""
        try:
            from windows.app_settings import AppSettingsDialog
        except ImportError:
            return None
        for dialog in self.dialogs:
            if isinstance(dialog, AppSettingsDialog) and shiboken6.isValid(dialog) and dialog.isVisible():
                dialog.show_page(page)
                dialog.raise_()
                dialog.activateWindow()
                return dialog
        dialog = AppSettingsDialog(self.window(), page=page)
        if hasattr(dialog, "dataRestored"):
            dialog.dataRestored.connect(lambda: shiboken6.isValid(self) and self.refresh())
        self.dialogs = [d for d in self.dialogs if shiboken6.isValid(d)] + [dialog]
        dialog.show()
        return dialog

    def open_settings(self):
        return self._open_app_settings("profile") or self._open_dialog(UserProfileDialog)

    def open_info(self):
        return self._open_app_settings("about") or self._open_dialog(AppInfoDialog)


class Projects_Ui(object):  # noqa: N801 — прежнее имя, его импортирует main.py
    """Совместимость: ``Projects_Ui().setupUi(main_window)`` ставит :class:`ProjectsScreen` центральным виджетом.

    Атрибуты и методы экрана доступны напрямую (``ui.select_project``, ``ui.add_project`` …).
    """

    instance: Optional["Projects_Ui"] = None

    def __init__(self):
        self.screen: Optional[ProjectsScreen] = None
        Projects_Ui.instance = self

    def setupUi(self, MainWindow):  # noqa: N802, N803
        self.parent = MainWindow
        self.screen = ProjectsScreen(MainWindow)
        self.centralwidget = self.screen
        MainWindow.setCentralWidget(self.screen)
        MainWindow.setWindowTitle("ЛКМщик — Проекты")
        MainWindow.setMinimumSize(800, 480)

    def __getattr__(self, name):
        screen = self.__dict__.get("screen")
        if screen is None:
            raise AttributeError(name)
        return getattr(screen, name)
