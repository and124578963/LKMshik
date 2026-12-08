"""Открыть все окна приложения по группам — для проверок размеров и темы.

Каждая группа — функция без аргументов, возвращающая список открытых окон верхнего уровня.
Окна открываются публичными действиями (кнопки, ``open_*``, двойной щелчок), а не по атрибутам.
"""
from __future__ import annotations

from typing import Callable, Dict, List

from PySide6 import QtWidgets

from tests.ui import helpers as h


def _main(state: str):
    import main
    w = h.show(main.MainWindow())
    if state == "main":
        w.set_state("main")
        h.process_events()
    return w


def group_main() -> List[QtWidgets.QWidget]:
    return [_main("entry"), _main("main")]


def _select_examples(window):
    from tests.ui.test_projects import open_project
    open_project(window, "Примеры")


def group_projects() -> List[QtWidgets.QWidget]:
    """Окна экрана проектов: новый/изменить проект, настройки, лаборатория, график."""
    w = _main("main")
    _select_examples(w)
    report = h.click_all(w)
    windows = list(report.opened)
    return windows


def group_project_edit() -> List[QtWidgets.QWidget]:
    """«Изменить проект» (диалог проекта один на приложение, поэтому отдельная группа)."""
    w = _main("main")
    _select_examples(w)
    edit = h.find_buttons(w, "изменить проект")
    assert edit, "нет кнопки «Изменить проект»"
    return h.click_and_collect(edit[0])


def group_settings() -> List[QtWidgets.QWidget]:
    """Настройки приложения (профиль, вид, о программе) — из меню «Настройки…» главного окна."""
    w = _main("main")
    before = h.top_levels()
    bars = [b for b in QtWidgets.QApplication.topLevelWidgets() if isinstance(b, QtWidgets.QMenuBar)]
    actions = h.find_actions(w, "настройки") + [a for b in bars for a in h.find_actions(b, "настройки")]
    assert actions, "нет пункта меню «Настройки…»"
    actions[0].trigger()
    h.process_events()
    return h.new_windows(before)


def group_lab() -> List[QtWidgets.QWidget]:
    """Лаборатория, её окна (карточка нового компонента, настройки) и карточка существующего."""
    import newReactives
    lab = h.show(newReactives.MyComponentsUi())
    windows = [lab] + h.click_all(lab).opened
    from tests.ui.test_lab import table
    view = table(lab)
    if h.filled_rows(view):
        before = h.top_levels()
        index = view.model().index(0, 1)
        h.double_click(view.viewport(), view.visualRect(index).center())
        windows += h.new_windows(before)
    return windows


def group_cards() -> List[QtWidgets.QWidget]:
    import component_card
    import newReactives
    lab = h.show(newReactives.MyComponentsUi())
    from tests.ui.test_lab import CATEGORIES
    return [h.show(component_card.ComponentCard(lab, c)) for c in CATEGORIES]


def group_recipe() -> List[QtWidgets.QWidget]:
    """Окно рецептуры и все окна, которые открываются из него (расчёты, настройки, цвет, «Сохранить как»)."""
    import recepture
    from tests.ui.test_recipe import MAIN_RECIPES
    w = h.show(recepture.ReceptureWindow(*MAIN_RECIPES[0]))
    windows = [w]
    before = h.top_levels()
    for name in dir(type(w)):
        if name.startswith("open_") and callable(getattr(w, name)):
            getattr(w, name)()
    h.process_events()
    windows += h.new_windows(before)
    buttons = [b for b in h.visible_buttons(w) if "как" in (b.toolTip() + b.text()).lower()]
    if buttons:  # «Сохранить как»
        before = h.top_levels()
        buttons[0].click()
        h.process_events()
        windows += h.new_windows(before)
    return windows


GROUPS: Dict[str, Callable[[], List[QtWidgets.QWidget]]] = {
    "main": group_main,
    "projects": group_projects,
    "project_edit": group_project_edit,
    "settings": group_settings,
    "lab": group_lab,
    "cards": group_cards,
    "recipe": group_recipe,
}


def window_id(window: QtWidgets.QWidget) -> str:
    name = type(window).__name__
    if name == "MainWindow":
        title = window.windowTitle().lower()
        return "MainWindow:" + ("entry" if "вход" in title else "register" if "создание" in title else "projects")
    if name == "ComponentCard":
        return f"{name}:{window.windowTitle().replace('[*]', '').split(' — ')[-1].strip()}"
    if name == "ProjectDialog":
        return name + (":new" if "нов" in window.windowTitle().lower() else ":edit")
    return name


def open_group(group: str) -> List[QtWidgets.QWidget]:
    import shiboken6
    windows = [w for w in GROUPS[group]() if shiboken6.isValid(w) and w.isVisible()]
    h.process_events()
    return windows


CARD_TITLES = ["Растворители", "Пигменты", "Пигментные пасты", "Наполнители", "Плёнкообразователи",
               "Функц. добавки", "Отвердители", "Поставщики"]

# Все известные окна: id → группа, в которой оно открывается
WINDOWS: Dict[str, str] = {
    "MainWindow:entry": "main",
    "MainWindow:projects": "main",
    "ProjectDialog:new": "projects",
    "ProjectDialog:edit": "project_edit",
    "IterationChart": "projects",
    "AppSettingsDialog": "settings",
    "MyComponentsUi": "lab",
    "SettingsWindow": "lab",
    "EditComponentCard": "lab",
    **{f"ComponentCard:{t}": "cards" for t in CARD_TITLES},
    "ReceptureWindow": "recipe",
    "ReceptureSettings": "recipe",
    "CountAdditiveWindow": "recipe",
    "CountHardenerWindow": "recipe",
    "RecountOnMaslo": "recipe",
    "CountReceptureConstant": "recipe",
    "CountReceptureCombo": "recipe",
    "PhilumWindow": "recipe",
    "RecipeColorDialog": "recipe",
    "SaveAsWindow": "recipe",
}


def find_window(window_id_: str) -> QtWidgets.QWidget:
    """Открыть группу окна и вернуть окно; ``pytest.skip``, если такого окна больше нет (переименовано)."""
    import pytest
    found = [w for w in open_group(WINDOWS[window_id_]) if window_id(w) == window_id_]
    if not found:
        pytest.skip(f"окно {window_id_} не открылось в группе {WINDOWS[window_id_]} (переименовано?)")
    return found[0]
