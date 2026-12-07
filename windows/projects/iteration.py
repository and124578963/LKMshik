"""Раздел итерации на экране проекта (бывший ``projects.Iteration``): заголовок, действия, сетка карточек.

Порядок карточек меняется перетаскиванием, клавишами Ctrl+←/→ и пунктами меню карточки; он
сохраняется в рецептурах (``store.save_order``). Удаление и открытие решает экран (сигналы).
"""
from __future__ import annotations

from typing import Callable, List, Optional, Sequence

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from common import dialogs
from windows.projects import icons, store
from windows.projects.recipe_card import AddTile, RecipeCard, plural
from windows.projects.widgets import CardGrid, ElidedLabel, label

CARD_MIN_WIDTH = 260


class IterationSection(QtWidgets.QWidget):
    """Итерация ``iteration`` проекта ``project``.

    ``summaries`` — сводки рецептур в порядке показа. ``search`` — режим результатов поиска: без
    плитки «Новая рецептура», без перестановки, в заголовке — проект.
    """

    open_recipe = QtCore.Signal(str, str, str)
    delete_recipe = QtCore.Signal(str, str, str)
    add_recipe = QtCore.Signal(str, str)
    delete_iteration = QtCore.Signal(str, str)
    chart_requested = QtCore.Signal(object)

    def __init__(self, project: str, iteration: str, summaries: Sequence[store.RecipeSummary], parent=None,
                 search: bool = False):
        super().__init__(parent)
        self.project, self.iteration, self.search = project, iteration, search
        self.summaries: List[store.RecipeSummary] = list(summaries)
        self.cards: List[RecipeCard] = []

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(6)
        title_text = store.display_name(iteration)
        if search:
            title_text = f"{project} · {title_text}"
        self.title = ElidedLabel(title_text, self, role="title")
        self.title.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Preferred)
        if title_text != iteration and not search:
            self.title.setOwnToolTip(f"Файл итерации: {iteration}")
        head.addWidget(self.title)
        count = len(self.summaries)
        self.count_label = label(f"{count} {plural(count, ('рецептура', 'рецептуры', 'рецептур'))}", self,
                                 role="caption")
        head.addWidget(self.count_label)

        self.chart_btn = icons.icon_button(self, "chart", "График по итерации")
        self.chart_btn.clicked.connect(lambda: self.chart_requested.emit(self))
        if not self.summaries:  # C-26
            self.chart_btn.setEnabled(False)
            self.chart_btn.setToolTip("График по итерации: в итерации нет рецептур")
        head.addWidget(self.chart_btn)

        if not search:
            self.more_btn = icons.icon_button(self, "more", f"Действия с итерацией «{title_text}»")
            menu = QtWidgets.QMenu(self.more_btn)
            menu.addAction(icons.icon("plus"), "Новая рецептура…",
                           lambda: self.add_recipe.emit(self.project, self.iteration))
            chart = menu.addAction(icons.icon("chart"), "График…", lambda: self.chart_requested.emit(self))
            chart.setEnabled(bool(self.summaries))
            menu.addSeparator()
            menu.addAction(icons.icon("trash", "danger"), "Удалить итерацию…",
                           lambda: self.delete_iteration.emit(self.project, self.iteration))
            self.more_btn.setMenu(menu)
            head.addWidget(self.more_btn)
        head.addStretch(1)
        layout.addLayout(head)

        self.grid = CardGrid(self, min_width=CARD_MIN_WIDTH)
        layout.addWidget(self.grid)
        self._build_cards()

    # ----------------------------------------------------------------- карточки

    def _build_cards(self):
        widgets: List[QtWidgets.QWidget] = []
        for summary in self.summaries:
            card = RecipeCard(summary, self.grid, movable=not self.search)
            card.open_requested.connect(lambda c: self.open_recipe.emit(c.project, c.iteration, c.name))
            card.delete_requested.connect(lambda c: self.delete_recipe.emit(c.project, c.iteration, c.name))
            card.move_requested.connect(self.move_card)
            card.dropped.connect(self._on_drop)
            self.cards.append(card)
            widgets.append(card)
        if not self.search:
            self.add_tile = AddTile("Новая рецептура",
                                    "или перетащите карточку, чтобы изменить порядок" if self.cards else
                                    "в итерации пока нет рецептур", self.grid,
                                    min_height=160 if not self.cards else 120)
            self.add_tile.clicked.connect(lambda: self.add_recipe.emit(self.project, self.iteration))
            widgets.append(self.add_tile)
        self.grid.set_widgets(widgets)

    def names(self) -> List[str]:
        return [card.name for card in self.cards]

    def card(self, name: str) -> Optional[RecipeCard]:
        return next((c for c in self.cards if c.name == name), None)

    def focusable(self) -> List[QtWidgets.QWidget]:
        """Виджеты в порядке Tab: кнопки заголовка, карточки, плитка «Новая рецептура»."""
        result: List[QtWidgets.QWidget] = [self.chart_btn]
        if not self.search:
            result.append(self.more_btn)
        result += self.cards
        if not self.search:
            result.append(self.add_tile)
        return result

    def move_card(self, card: RecipeCard, delta: int):
        names = self.names()
        index = names.index(card.name)
        self.reorder(store.move_in_order(names, card.name, index + delta), focus=card.name)

    def _on_drop(self, target: RecipeCard, name: str):
        names = self.names()
        self.reorder(store.move_in_order(names, name, names.index(target.name)), focus=name)

    def reorder(self, order: Sequence[str], focus: Optional[str] = None, save: Callable = store.save_order):
        if list(order) == self.names():
            return
        try:
            save(self.project, self.iteration, list(order))
        except Exception as error:  # noqa: BLE001
            dialogs.error(self, "Не удалось сохранить порядок рецептур.", details=str(error))
            return
        by_name = {c.name: c for c in self.cards}
        self.cards = [by_name[n] for n in order if n in by_name]
        widgets: List[QtWidgets.QWidget] = list(self.cards)
        if not self.search:
            widgets.append(self.add_tile)
        self.grid.set_widgets(widgets)
        self.fix_tab_order()
        if focus and focus in by_name:
            by_name[focus].setFocus(Qt.FocusReason.OtherFocusReason)

    def fix_tab_order(self):
        chain = self.focusable()
        for first, second in zip(chain, chain[1:]):
            QtWidgets.QWidget.setTabOrder(first, second)

    def models(self) -> list:
        return [s.model for s in self.summaries if s.model is not None and not s.error]
