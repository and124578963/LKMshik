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


def category_button(window, title):
    for b in window.findChildren(QtWidgets.QAbstractButton):
        if b.isVisibleTo(window) and b.text().strip() == title:
            return b
    raise AssertionError(f"нет кнопки категории «{title}»")


def search_field(window) -> QtWidgets.QLineEdit:
    edits = [e for e in window.findChildren(QtWidgets.QLineEdit)
             if e.isVisibleTo(window) and not isinstance(e.parent(), QtWidgets.QAbstractSpinBox)
             and not isinstance(e.parent(), QtWidgets.QComboBox)]
    assert edits, "нет поля поиска"
    return edits[0]


def test_lab_hover_and_buttons(lab):
    h.hover_all(lab)
    report = h.click_all(lab)
    assert len(report.clicked) >= len(CATEGORIES)
    assert any("Удал" in s for s in report.skipped), "кнопка удаления должна пропускаться"
    for window in report.opened:
        h.hover_all(window)
        h.click_all(window)


@pytest.mark.parametrize("title", category_titles())
def test_lab_category_and_edit_card(lab, title):
    """Категория открывается; двойной щелчок по первой строке открывает карточку компонента."""
    import component_card
    category_button(lab, title).click()
    h.process_events()
    view = table(lab)
    model = view.model()
    assert model is not None
    if h.filled_rows(view) == 0:
        pytest.skip(f"в категории «{title}» тестовой базы нет компонентов")
    index = model.index(0, min(1, model.columnCount(QtCore.QModelIndex()) - 1))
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
    category_button(lab, "Пигменты").click()
    h.process_events()
    view = table(lab)
    model = view.model()
    root = QtCore.QModelIndex()
    columns = [str(model.headerData(c, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole))
               for c in range(model.columnCount(root))]
    column = columns.index("Название")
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


@pytest.mark.xfail(reason="C-31: после сортировки открывается карточка не того компонента "
                          "(строка прокси ищется в self.data); newReactives.py, B3", strict=False)
def test_lab_sort_then_edit_opens_same_component(lab):
    import component_card
    view, column, name = _sorted_pigments(lab)
    before = h.top_levels()
    h.double_click(view.viewport(), view.visualRect(view.model().index(0, column)).center())
    cards = [w for w in h.new_windows(before) if isinstance(w, component_card.ComponentCard)]
    assert cards, "карточка не открылась"
    texts = [e.text() for e in cards[0].findChildren(QtWidgets.QLineEdit)]
    assert name in texts, f"открыта карточка другого компонента: ожидали «{name}»"


@pytest.mark.xfail(reason="C-31: после сортировки удаляется не тот компонент; newReactives.py, B3", strict=False)
def test_lab_sort_then_delete_asks_about_same_component(lab):
    from common import dialogs
    view, column, name = _sorted_pigments(lab)
    view.selectRow(0)
    h.process_events(1)
    asked = []
    delete = [b for b in h.visible_buttons(lab) if "удал" in h.button_label(b).lower()]
    assert delete, "нет кнопки «Удалить»"
    with dialogs.test_responder(lambda kind, text, box: asked.append(text) or False):
        delete[0].click()
        h.process_events()
    assert asked, "удаление без подтверждения"
    assert name in asked[0], f"подтверждение спрашивает не о «{name}»: {asked[0]!r}"


def test_lab_delete_component(lab):
    """Удаление с подтверждением «Да»: компонент исчезает из таблицы (данные — во временной папке)."""
    from common import dialogs
    category_button(lab, "Растворители").click()
    h.process_events()
    view = table(lab)
    names = {str(view.model().index(r, 1).data()) for r in range(h.row_count(view))}
    view.selectRow(h.row_count(view) - 1)
    victim = str(view.model().index(h.row_count(view) - 1, 1).data())
    delete = [b for b in h.visible_buttons(lab) if "удал" in h.button_label(b).lower()]
    with dialogs.test_responder(lambda kind, text, box: kind == "confirm" or None):
        delete[0].click()
        h.process_events()
    view = table(lab)
    after = {str(view.model().index(r, 1).data()) for r in range(h.row_count(view))}
    assert victim in names and victim not in after
