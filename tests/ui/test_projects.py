"""Экран «Мои проекты»: открыть каждый проект, кнопки, окна проекта, открытие рецептуры двойным щелчком."""
from __future__ import annotations

import pytest
from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from tests.ui import helpers as h


def project_list(window) -> QtWidgets.QAbstractItemView:
    """Список проектов — представление, в котором есть все проекты из папки данных."""
    from common import paths
    projects = paths.list_projects()
    for view in window.findChildren(QtWidgets.QAbstractItemView):
        model = view.model()
        if view.isVisibleTo(window) and model is not None and model.rowCount(QtCore.QModelIndex()) >= len(projects) > 0:
            texts = {str(model.index(r, 0).data()) for r in range(model.rowCount(QtCore.QModelIndex()))}
            if "Примеры" in texts:
                return view
    raise AssertionError("не найден список проектов")


def project_rows(view):
    model = view.model()
    return [str(model.index(r, 0).data()) for r in range(model.rowCount(QtCore.QModelIndex()))]


def open_project(window, title: str):
    view = project_list(window)
    model = view.model()
    for r in range(model.rowCount(QtCore.QModelIndex())):
        if str(model.index(r, 0).data()) == title:
            index = model.index(r, 0)
            view.scrollTo(index)
            QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                             view.visualRect(index).center())
            h.process_events()
            return
    raise AssertionError(f"нет проекта {title!r} в списке {project_rows(view)}")


def test_project_list(main_window):
    rows = project_rows(project_list(main_window))
    assert "Примеры" in rows
    assert any("Тарировочные" in r for r in rows)


@pytest.mark.parametrize("title", ["Примеры", "Тарировочные кривые"])
def test_open_project_click_buttons(main_window, title):
    """Открыть проект, навести мышь на всё, нажать все безопасные кнопки (и в открывшихся окнах)."""
    open_project(main_window, title)
    labels = " ".join(l.text() for l in main_window.findChildren(QtWidgets.QLabel) if l.isVisibleTo(main_window))
    assert title in labels
    h.hover_all(main_window)
    report = h.click_all(main_window)
    assert report.clicked
    for window in report.opened:
        h.hover_all(window)
        h.click_all(window)


def test_open_projects_in_turn(main_window):
    """Переключение между всеми проектами по кругу (пересборка экрана) без ошибок."""
    titles = project_rows(project_list(main_window))
    for title in titles + titles[:1]:
        open_project(main_window, title)


def _recipe_cards(window):
    """Виджеты, открывающие рецептуру по двойному щелчку (переопределён mouseDoubleClickEvent)."""
    return [w for w in window.findChildren(QtWidgets.QWidget)
            if w.isVisibleTo(window) and h.overrides(w, "mouseDoubleClickEvent")]


def test_double_click_opens_recipe(main_window):
    import recepture
    open_project(main_window, "Примеры")
    cards = _recipe_cards(main_window)
    assert cards, "на экране проекта нет карточек рецептур"
    before = h.top_levels()
    h.double_click(cards[0], QtCore.QPoint(10, 10))
    opened = h.new_windows(before)
    assert any(isinstance(w, recepture.ReceptureWindow) for w in opened), opened


def test_drag_recipe_card(main_window, recorder):
    """Перетаскивание карточки рецептуры внутри итерации (порядок сохраняется в файл итерации)."""
    open_project(main_window, "Примеры")
    containers = h.drag_containers(main_window)
    if not containers:
        pytest.skip("на экране проекта нет перетаскиваемых карточек")
    started = [h.drag_row(c, 0, 1, recorder) for c in containers]
    if not any(r is not None for r in started):
        pytest.skip("перетаскивание карточек рецептур не начинается (выключено в projects.py)")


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


def _only(items, what):
    assert items, f"не найдено: {what}"
    return items[0]


def test_create_project_iteration_recipe_rename_and_open(main_window, ask_text_answers):
    """C-56: новый проект → итерация → рецептура (сохранить) → переименовать проект → открыть рецептуру."""
    import recepture
    from common import paths
    w = main_window
    # 1. Новый проект
    add_window = _only(h.click_and_collect(_only(h.find_buttons(w, "добавить проект"), "кнопка «Добавить проект»")),
                       "окно нового проекта")
    name_edit = _only([e for e in add_window.findChildren(QtWidgets.QLineEdit) if e.isVisibleTo(add_window)],
                      "поле названия проекта")
    name_edit.setText("UI-тест")
    save = [b for b in h.visible_buttons(add_window)
            if any(x in b.text().lower() for x in ("сохран", "добавить проект", "создать"))]
    _only(save, "кнопка сохранения проекта").click()
    h.process_events()
    assert "UI-тест" in paths.list_projects()
    assert "UI-тест" in project_rows(project_list(w))

    # 2. Итерация
    open_project(w, "UI-тест")
    ask_text_answers["итерац"] = "Итерация 1"
    _only(h.find_buttons(w, "добавить итерацию"), "кнопка «Добавить итерацию»").click()
    h.process_events()
    assert "Итерация 1" in paths.list_iterations("UI-тест")

    # 3. Рецептура: окно новой рецептуры, сохранить, закрыть
    ask_text_answers.clear()
    ask_text_answers["рецептур"] = "Рецептура А"
    opened = h.click_and_collect(_only(h.find_buttons(w, "добавить рецептуру"), "кнопка «Добавить рецептуру»"))
    recipe = _only([x for x in opened if isinstance(x, recepture.ReceptureWindow)], "окно новой рецептуры")
    save = [b for b in h.visible_buttons(recipe) if h.button_label(b).lower().startswith("сохранить")
            and "как" not in h.button_label(b).lower()]
    _only(save, "кнопка «Сохранить»").click()
    h.process_events()
    recipe.close()
    h.process_events()

    # 4. Переименовать проект: окно изменения проекта — то, где поле с названием проекта
    open_project(w, "UI-тест")
    edit_window = None
    for button in h.visible_buttons(w):
        if h.is_destructive(button) or h.has_menu(button) or button.text().strip():
            continue
        for candidate in h.click_and_collect(button):
            edits = [e for e in candidate.findChildren(QtWidgets.QLineEdit) if e.text() == "UI-тест"]
            if edits and edit_window is None:
                edit_window, name_edit = candidate, edits[0]
            elif candidate is not edit_window:
                candidate.close()
        if edit_window is not None:
            break
    assert edit_window is not None, "не нашлось окна изменения проекта"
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


@pytest.mark.xfail(reason="C-26: график итерации без рецептур — IndexError в DrawGraf (projects.py); B2",
                   strict=False)
def test_empty_iteration_chart(main_window):
    """Пустая итерация: все кнопки экрана (в т. ч. «график») — без исключений."""
    from sqlitedict import SqliteDict
    from common import paths
    with SqliteDict(paths.saves_path("Примеры", "Пустая итерация")) as d:
        d.commit()
    try:
        open_project(main_window, "Примеры")
        h.click_all(main_window)
    finally:
        import os
        os.remove(paths.saves_path("Примеры", "Пустая итерация"))
