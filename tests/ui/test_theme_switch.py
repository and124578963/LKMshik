"""Светлая/тёмная тема на каждом окне: переключение без исключений, окно действительно перекрашивается.

«Перекрашивается» проверяется по средней светлоте снимка окна: в тёмной теме < 0.5, в светлой > 0.5.
Окна с локальными ``setStyleSheet`` (жёсткие светлые фоны) в тёмной теме остаются светлыми — они
помечены ``xfail(strict=False)`` до перевода на тему (волна 2: B1–B3).
"""
from __future__ import annotations

import pytest
from PySide6 import QtGui, QtWidgets

from tests.ui import helpers as h
from tests.ui import windows

LEGACY = "локальные setStyleSheet со светлым фоном — в тёмной теме окно остаётся светлым"
KNOWN_LIGHT_IN_DARK = {
    "MainWindow:projects": f"{LEGACY} (projects.py; B2)",
    "SearchReceptureByComponent": f"{LEGACY} (projects.py; B2)",
    "ApplicationInfo": f"{LEGACY} (projects.py; B2)",
    "MyComponentsUi": f"{LEGACY} (newReactives.py; B3)",
    "ComponentCard:Функц. добавки": f"{LEGACY} (component_card.py; B3)",
    "ReceptureSettings": f"{LEGACY} (recepture.py; B1)",
    "CountAdditiveWindow": f"{LEGACY} (recepture.py; B1)",
    "CountHardenerWindow": f"{LEGACY} (recepture.py; B1)",
    "RecountOnMaslo": f"{LEGACY} (recepture.py; B1)",
    "CountReceptureCombo": f"{LEGACY} (recepture.py; B1)",
}


def lightness(window: QtWidgets.QWidget) -> float:
    image = window.grab().toImage().scaled(48, 48)
    values = [QtGui.QColor(image.pixel(x, y)).lightnessF()
              for y in range(image.height()) for x in range(image.width())]
    return sum(values) / len(values)


@pytest.fixture
def restore_theme(ui_env):
    from common import theme
    yield theme
    theme.set_mode("light")
    h.process_events()


def _params():
    for window_id in windows.WINDOWS:
        marks = []
        if window_id in KNOWN_LIGHT_IN_DARK:
            marks.append(pytest.mark.xfail(reason=KNOWN_LIGHT_IN_DARK[window_id], strict=False))
        yield pytest.param(window_id, id=window_id, marks=marks)


@pytest.mark.parametrize("group", list(windows.GROUPS))
def test_theme_switch_no_errors(restore_theme, group):
    """Светлая → тёмная → светлая на всех окнах группы: без исключений, окна перерисовываются."""
    theme = restore_theme
    opened = windows.open_group(group)
    assert opened
    for mode in ("dark", "light", "dark", "system"):
        assert theme.set_mode(mode) in ("light", "dark")
        h.process_events(1)
        for window in opened:
            window.grab()
            h.hover_all(window)
    assert theme.current_mode() == "system"


@pytest.mark.parametrize("window_id", list(_params()))
def test_dark_theme_applied(restore_theme, window_id):
    theme = restore_theme
    window = windows.find_window(window_id)
    theme.set_mode("light")
    h.process_events(1)
    assert lightness(window) > 0.5, f"{window_id}: в светлой теме окно тёмное"
    theme.set_mode("dark")
    h.process_events(1)
    value = lightness(window)
    assert value < 0.5, f"{window_id}: в тёмной теме средняя светлота {value:.2f}"


def test_theme_menu(main_window, restore_theme):
    """Вид → Тема → Тёмная/Светлая из главного меню."""
    theme = restore_theme
    bars = [m for m in QtWidgets.QApplication.topLevelWidgets() if isinstance(m, QtWidgets.QMenuBar)]
    bars += main_window.findChildren(QtWidgets.QMenuBar)
    actions = {}

    def walk(menu):
        for action in menu.actions():
            if action.menu() is not None:
                walk(action.menu())
            elif action.isCheckable() and action.data() in ("light", "dark", "system"):
                actions[action.data()] = action

    for bar in bars:
        for action in bar.actions():
            if action.menu() is not None:
                walk(action.menu())
    assert set(actions) == {"light", "dark", "system"}, actions
    actions["dark"].trigger()
    h.process_events(1)
    assert theme.current_scheme() == "dark"
    actions["light"].trigger()
    h.process_events(1)
    assert theme.current_scheme() == "light"
