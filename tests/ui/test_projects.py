"""Экран «Проекты»: каждый проект, кнопки, окна проекта, поиск, открытие и перетаскивание карточек, корзина."""
from __future__ import annotations

import os

import pytest
from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from tests.ui import helpers as h


def project_list(window) -> QtWidgets.QAbstractItemView:
    """Список проектов: представление с accessibleName «Проекты» или то, где есть «Примеры»."""
    views = [v for v in window.findChildren(QtWidgets.QAbstractItemView)
             if v.isVisibleTo(window) and v.model() is not None]
    named = [v for v in views if v.accessibleName() == "Проекты"]
    for view in named + views:
        if any("Примеры" in r for r in h.view_rows(view)):
            return view
    raise AssertionError("не найден список проектов")


def project_rows(view):
    return h.view_rows(view)


def open_project(window, title: str):
    view = project_list(window)
    rows = project_rows(view)
    for r, text in enumerate(rows):
        if text.replace("_", " ") == title.replace("_", " "):
            h.click_row(view, r)
            return
    raise AssertionError(f"нет проекта {title!r} в списке {rows}")


def search_field(window) -> QtWidgets.QLineEdit:
    edits = [e for e in window.findChildren(QtWidgets.QLineEdit)
             if e.isVisibleTo(window) and "поиск" in (e.accessibleName() + e.placeholderText()).lower()]
    assert edits, "нет поля поиска рецептур"
    return edits[0]


def search(window, text: str):
    field = search_field(window)
    field.setFocus()
    field.setText(text)
    QTest.keyClick(field, Qt.Key.Key_Return)  # Enter — искать сразу, без задержки ввода
    h.process_events()


def _only(items, what):
    assert items, f"не найдено: {what}"
    return items[0]


def _recipe_cards(window):
    """Карточки рецептур: открываются двойным щелчком; предпочтительно — с accessibleName «Рецептура …»."""
    cards = [w for w in window.findChildren(QtWidgets.QWidget)
             if w.isVisibleTo(window) and h.overrides(w, "mouseDoubleClickEvent")]
    named = [w for w in cards if w.accessibleName().startswith("Рецептура")]
    return named or cards


def _card_order(cards):
    def key(c):
        p = c.mapToGlobal(QtCore.QPoint())
        return p.y(), p.x()
    return [c.accessibleName() for c in sorted(cards, key=key)]


def _iteration_cards(window, names=None):
    cards = _recipe_cards(window)
    if names is not None:
        cards = [c for c in cards if c.accessibleName() in names]
    return [c for c in cards if c.parentWidget() is cards[0].parentWidget()] if cards else []


def create_project(window, name: str):
    """Создать проект через «Новый проект»: поле названия, кнопка сохранения."""
    add_button = _only(h.find_buttons(window, "новый проект") or h.find_buttons(window, "добавить проект"),
                       "кнопка «Новый проект»")
    add_window = _only(h.click_and_collect(add_button), "окно нового проекта")
    edits = [e for e in add_window.findChildren(QtWidgets.QLineEdit) if e.isVisibleTo(add_window)]
    name_edit = _only([e for e in edits if "назван" in e.accessibleName().lower()] or edits,
                      "поле названия проекта")
    name_edit.setText(name)
    save = [b for b in h.visible_buttons(add_window)
            if any(x in b.text().lower() for x in ("сохран", "добавить проект", "создать"))]
    _only(save, "кнопка сохранения проекта").click()
    h.process_events()


# ------------------------------------------------------------------ тесты

def test_project_list(main_window):
    rows = project_rows(project_list(main_window))
    assert "Примеры" in rows
    assert any("Тарировочные" in r for r in rows)


@pytest.mark.parametrize("title", ["Примеры", "Тарировочные кривые"])
def test_open_project_click_buttons(main_window, title):
    """Открыть проект, навести мышь на всё, нажать все безопасные кнопки (и в открывшихся окнах)."""
    open_project(main_window, title)
    labels = " ".join(lb.text() for lb in main_window.findChildren(QtWidgets.QLabel)
                      if lb.isVisibleTo(main_window))
    assert title.split()[0] in labels.replace("_", " ")
    h.hover_all(main_window)
    report = h.click_all(main_window)
    assert report.clicked
    for window in report.opened:
        if window.isVisible():
            h.hover_all(window)
            h.click_all(window)


def test_open_projects_in_turn(main_window):
    """Переключение между всеми проектами по кругу (пересборка экрана) без ошибок."""
    titles = project_rows(project_list(main_window))
    for title in titles + titles[:1]:
        open_project(main_window, title)


def test_double_click_opens_recipe(main_window):
    import recepture
    open_project(main_window, "Примеры")
    cards = _recipe_cards(main_window)
    assert cards, "на экране проекта нет карточек рецептур"
    before = h.top_levels()
    h.double_click(cards[0], QtCore.QPoint(10, 10))
    opened = h.new_windows(before)
    assert any(isinstance(w, recepture.ReceptureWindow) for w in opened), opened
    # повторный двойной щелчок поднимает уже открытое окно, а не открывает второе (C-24)
    before = h.top_levels()
    h.double_click(_recipe_cards(main_window)[0], QtCore.QPoint(10, 10))
    assert not [w for w in h.new_windows(before) if isinstance(w, recepture.ReceptureWindow)]


def test_drag_recipe_card(main_window, recorder):
    """Перетащить первую карточку итерации на вторую: порядок меняется и сохраняется в файл итерации."""
    open_project(main_window, "Примеры")
    siblings = _iteration_cards(main_window)
    assert len(siblings) >= 2, "в итерации меньше двух карточек"
    order = _card_order(siblings)
    first = next(c for c in siblings if c.accessibleName() == order[0])
    second = next(c for c in siblings if c.accessibleName() == order[1])
    assert h.drag_item(first, second, recorder), "перетаскивание карточки не началось"
    after = _card_order(_iteration_cards(main_window, order))
    assert after[:2] == [order[1], order[0]], after
    open_project(main_window, "Тарировочные кривые")  # пересобрать экран: порядок читается из файла
    open_project(main_window, "Примеры")
    assert _card_order(_iteration_cards(main_window, order))[:2] == after[:2]


def test_inline_search(main_window):
    """Поиск рецептур по компоненту в сайдбаре: результаты — карточки, «Сбросить поиск» очищает поле."""
    open_project(main_window, "Примеры")
    search(main_window, "Ксилол")
    assert _recipe_cards(main_window), "поиск по «Ксилол» ничего не нашёл"
    h.hover_all(main_window)
    search(main_window, "zzzz-нет-такого")
    assert not _recipe_cards(main_window)
    reset = _only(h.find_buttons(main_window, "сбросить поиск"), "кнопка «Сбросить поиск»")
    reset.click()
    h.process_events()
    assert search_field(main_window).text() == ""


@pytest.fixture
def ask_text_answers(monkeypatch):
    """Ответы на «введите название»: и для QInputDialog.getText, и для dialogs.ask_text."""
    from common import dialogs
    from tests.ui.conftest import responder
    answers = {}

    def answer(*texts):
        joined = " ".join(str(t) for t in texts).lower()
        for key, value in answers.items():
            if key in joined:
                return value
        return None

    def get_text(*args, **kwargs):
        value = answer(*args[1:3], kwargs.get("title", ""), kwargs.get("label", ""))
        return (value or "", value is not None)

    monkeypatch.setattr(QtWidgets.QInputDialog, "getText", staticmethod(get_text))

    def text_responder(kind, text, box):
        if kind == "ask_text":
            return answer(text, box.windowTitle(), getattr(box, "labelText", lambda: "")())
        return responder(kind, text, box)

    previous = dialogs.set_test_responder(text_responder)
    yield answers
    dialogs.set_test_responder(previous)


def test_create_project_iteration_recipe_rename_and_open(main_window, ask_text_answers):
    """C-56: новый проект → итерация → рецептура (сохранить) → переименовать проект → открыть рецептуру."""
    import recepture
    from common import paths
    w = main_window
    # 1. Новый проект
    create_project(w, "UI-тест")
    assert "UI-тест" in paths.list_projects()
    assert "UI-тест" in project_rows(project_list(w))

    # 2. Итерация
    open_project(w, "UI-тест")
    ask_text_answers["итерац"] = "Итерация 1"
    _only(h.find_buttons(w, "новая итерация") or h.find_buttons(w, "добавить итерацию"),
          "кнопка «Новая итерация»").click()
    h.process_events()
    assert "Итерация 1" in paths.list_iterations("UI-тест")

    # 3. Рецептура: окно новой рецептуры, сохранить, закрыть
    ask_text_answers.clear()
    ask_text_answers["рецептур"] = "Рецептура А"
    add_recipe = _only(h.find_buttons(w, "новая рецептура") or h.find_buttons(w, "добавить рецептуру"),
                       "кнопка «Новая рецептура»")
    opened = h.click_and_collect(add_recipe)
    recipe = _only([x for x in opened if isinstance(x, recepture.ReceptureWindow)], "окно новой рецептуры")
    save = [b for b in h.visible_buttons(recipe) if h.button_label(b).lower().startswith("сохранить")
            and "как" not in h.button_label(b).lower()]
    _only(save, "кнопка «Сохранить»").click()
    h.process_events()
    recipe.close()
    h.process_events()

    # 4. Переименовать проект
    open_project(w, "UI-тест")
    edit_window = _only(h.click_and_collect(_only(h.find_buttons(w, "изменить проект"),
                                                  "кнопка «Изменить проект»")), "окно изменения проекта")
    name_edit = _only([e for e in edit_window.findChildren(QtWidgets.QLineEdit) if e.text() == "UI-тест"],
                      "поле с названием проекта")
    name_edit.setText("UI-тест 2")
    save = [b for b in h.visible_buttons(edit_window)
            if any(x in b.text().lower() for x in ("сохран", "изменить проект"))]
    _only(save, "кнопка сохранения проекта").click()
    h.process_events()
    projects = paths.list_projects()
    assert "UI-тест 2" in projects and "UI-тест" not in projects

    # 5. Открыть рецептуру переименованного проекта двойным щелчком
    open_project(w, "UI-тест 2")
    cards = _recipe_cards(w)
    _only(cards, "карточка рецептуры")
    before = h.top_levels()
    h.double_click(cards[0], QtCore.QPoint(10, 10))
    opened = [x for x in h.new_windows(before) if isinstance(x, recepture.ReceptureWindow)]
    assert opened and "Рецептура А" in opened[0].windowTitle()


def test_empty_iteration_chart(main_window):
    """Пустая итерация (C-26): все кнопки экрана, в т. ч. «График», — без исключений."""
    from sqlitedict import SqliteDict
    from common import paths
    with SqliteDict(paths.saves_path("Примеры", "Пустая итерация")) as d:
        d.commit()
    try:
        open_project(main_window, "Тарировочные кривые")
        open_project(main_window, "Примеры")
        h.click_all(main_window)
    finally:
        os.remove(paths.saves_path("Примеры", "Пустая итерация"))


def _toasts(window):
    from common import dialogs
    return [t for t in window.findChildren(dialogs.Toast) if t.isVisible()]


def test_delete_project_to_trash_and_undo(main_window):
    """Удалить проект с подтверждением → пропал из списка; «Отменить» в уведомлении возвращает его (U-05)."""
    from common import dialogs, paths
    create_project(main_window, "Удаляемый")
    open_project(main_window, "Удаляемый")
    action = _only(h.find_actions(main_window, "удалить проект"), "действие «Удалить проект»")
    asked = []
    with dialogs.test_responder(lambda kind, text, box: asked.append(text) or kind == "confirm"):
        action.trigger()
        h.process_events()
    assert asked and "Удаляемый" in asked[0]
    assert "Удаляемый" not in paths.list_projects()
    assert "Удаляемый" not in project_rows(project_list(main_window))
    toast = _only(_toasts(main_window), "уведомление с «Отменить»")
    toast.trigger()
    h.process_events()
    assert "Удаляемый" in paths.list_projects()
    assert "Удаляемый" in project_rows(project_list(main_window))
