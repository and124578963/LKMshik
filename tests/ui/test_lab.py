"""«Моя лаборатория» (склад компонентов) и карточка компонента."""
from __future__ import annotations

import pytest
from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from tests.ui import helpers as h

CATEGORIES = ["Solvents", "Pigments", "PigmPast", "Fillers", "Films", "Additives", "Hardener", "Producer"]


def category_titles():
    from common.settings import TABLE_DICT
    return list(TABLE_DICT)


@pytest.fixture
def lab(ui_env):
    import newReactives
    return h.show(newReactives.MyComponentsUi())


def table(window) -> QtWidgets.QAbstractItemView:
    views = [v for v in window.findChildren(QtWidgets.QTableView) if v.isVisibleTo(window)]
    assert views, "в окне лаборатории нет таблицы"
    return max(views, key=lambda v: v.width() * v.height())


def category_list(window) -> QtWidgets.QAbstractItemView:
    views = [v for v in window.findChildren(QtWidgets.QAbstractItemView)
             if v.isVisibleTo(window) and "категор" in v.accessibleName().lower()]
    assert views, "нет списка категорий"
    return views[0]


def select_category(window, title):
    """Выбрать категорию щелчком в списке категорий (строки-заголовки пропускаются)."""
    view = category_list(window)
    model = view.model()
    selectable = [r for r in range(h.row_count(view)) if model.flags(model.index(r, 0)) & Qt.ItemFlag.ItemIsEnabled]
    index = category_titles().index(title)
    h.click_row(view, selectable[index])


def name_column(view) -> int:
    model = view.model()
    headers = [str(model.headerData(c, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole))
               for c in range(model.columnCount(QtCore.QModelIndex()))]
    for name in ("Название", "Поставщик"):
        if name in headers:
            return headers.index(name)
    return 0


def delete_action(window):
    actions = h.find_actions(window, "удал")
    assert actions, "нет действия «Удалить»"
    return actions[0]


def search_field(window) -> QtWidgets.QLineEdit:
    edits = [e for e in window.findChildren(QtWidgets.QLineEdit)
             if e.isVisibleTo(window) and not isinstance(e.parent(), QtWidgets.QAbstractSpinBox)
             and not isinstance(e.parent(), QtWidgets.QComboBox)]
    assert edits, "нет поля поиска"
    return edits[0]


def test_lab_hover_and_buttons(lab):
    h.hover_all(lab)
    report = h.click_all(lab)
    assert report.clicked
    for window in report.opened:
        h.hover_all(window)
        h.click_all(window)


@pytest.mark.parametrize("title", category_titles())
def test_lab_category_and_edit_card(lab, title):
    """Категория открывается; двойной щелчок по первой строке открывает карточку компонента."""
    import component_card
    select_category(lab, title)
    view = table(lab)
    model = view.model()
    assert model is not None
    if h.filled_rows(view) == 0:
        pytest.skip(f"в категории «{title}» тестовой базы нет компонентов")
    index = model.index(0, name_column(view))
    shown = str(index.data())
    view.scrollTo(index)
    before = h.top_levels()
    h.double_click(view.viewport(), view.visualRect(index).center())
    cards = [w for w in h.new_windows(before) if isinstance(w, component_card.ComponentCard)]
    assert cards, "двойной щелчок по компоненту не открыл карточку"
    texts = [e.text() for e in cards[0].findChildren(QtWidgets.QLineEdit)]
    assert shown in texts, f"в карточке нет «{shown}»"
    for card in cards:
        h.hover_all(card)
        for _ in h.tab_pages(card):
            card.grab()


def test_lab_search(lab):
    field = search_field(lab)
    view = table(lab)
    field.setText("а")
    h.process_events()
    field.setText("zzzzzzzzz-нет-такого")
    h.process_events()
    assert h.filled_rows(view) == 0
    field.clear()
    h.process_events()
    assert h.filled_rows(view) > 0


@pytest.mark.parametrize("category", CATEGORIES)
def test_new_component_card(lab, category):
    """Пустая карточка нового компонента: все вкладки, наведение, все безопасные кнопки."""
    import component_card
    card = h.show(component_card.ComponentCard(lab, category))
    h.hover_all(card)
    report = h.click_all(card)
    for window in report.opened:
        h.hover_all(window)


def _sorted_pigments(lab):
    """Категория «Пигменты», таблица отсортирована по названию по убыванию; → (таблица, колонка, имя 1-й строки)."""
    select_category(lab, "Пигменты")
    view = table(lab)
    model = view.model()
    column = name_column(view)
    first_before = str(model.index(0, column).data())
    view.sortByColumn(column, Qt.SortOrder.DescendingOrder)
    h.process_events()
    model = view.model()
    first = str(model.index(0, column).data())
    if first == first_before:
        view.sortByColumn(column, Qt.SortOrder.AscendingOrder)
        h.process_events()
        first = str(view.model().index(0, column).data())
    assert first != first_before, "сортировка не изменила первую строку — тест ничего не проверит"
    return view, column, first


def test_lab_sort_then_edit_opens_same_component(lab):
    import component_card
    view, column, name = _sorted_pigments(lab)
    before = h.top_levels()
    h.double_click(view.viewport(), view.visualRect(view.model().index(0, column)).center())
    cards = [w for w in h.new_windows(before) if isinstance(w, component_card.ComponentCard)]
    assert cards, "карточка не открылась"
    texts = [e.text() for e in cards[0].findChildren(QtWidgets.QLineEdit)]
    assert name in texts, f"открыта карточка другого компонента: ожидали «{name}»"


def test_lab_sort_then_delete_asks_about_same_component(lab):
    from common import dialogs
    view, column, name = _sorted_pigments(lab)
    view.selectRow(0)
    h.process_events(1)
    asked = []
    with dialogs.test_responder(lambda kind, text, box: asked.append(text) or False):
        delete_action(lab).trigger()
        h.process_events()
    assert asked, "удаление без подтверждения"
    assert name in asked[0], f"подтверждение спрашивает не о «{name}»: {asked[0]!r}"


def test_lab_delete_component(lab):
    """Удаление с подтверждением «Да»: компонент исчезает из таблицы (данные — во временной папке)."""
    from common import dialogs
    select_category(lab, "Растворители")
    view = table(lab)
    col = name_column(view)
    names = {str(view.model().index(r, col).data()) for r in range(h.row_count(view))}
    view.selectRow(h.row_count(view) - 1)
    victim = str(view.model().index(h.row_count(view) - 1, col).data())
    with dialogs.test_responder(lambda kind, text, box: kind == "confirm" or None):
        delete_action(lab).trigger()
        h.process_events()
    view = table(lab)
    after = {str(view.model().index(r, col).data()) for r in range(h.row_count(view))}
    assert victim in names and victim not in after
    # «Отменить» в уведомлении возвращает компонент (U-05)
    from common import dialogs as d
    toasts = [t for t in lab.findChildren(d.Toast) if t.isVisible()]
    assert toasts, "нет уведомления с «Отменить»"
    toasts[-1].trigger()
    h.process_events()
    view = table(lab)
    assert victim in {str(view.model().index(r, col).data()) for r in range(h.row_count(view))}
