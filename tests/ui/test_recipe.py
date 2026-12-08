"""Окно рецептуры: открыть каждую рецептуру-пример, окна расчётов (open_*), кнопки, перетаскивание строк."""
from __future__ import annotations

import pytest
from PySide6 import QtWidgets

from tests.ui import helpers as h
from tests.ui.conftest import ROOT


def example_recipes():
    from sqlitedict import SqliteDict
    result = []
    for project in sorted((ROOT / "saves").iterdir()):
        if not project.is_dir():
            continue
        for iteration in sorted(project.iterdir()):
            if iteration.name == "params" or not iteration.is_file():
                continue
            with SqliteDict(str(iteration), flag="r") as d:
                for name in sorted(d.keys()):
                    result.append((project.name, iteration.name, name))
    return result


RECIPES = example_recipes()
# Основные: обычная рецептура и база комбинированного расчёта
MAIN_RECIPES = [r for r in RECIPES if r[0] == "Примеры"][:1] + \
               [r for r in RECIPES if r[1] == "Пример_комб_расчета"][:1]


def recipe_window(project, iteration, name, **kwargs):
    import recepture
    return h.show(recepture.ReceptureWindow(project, iteration, name, **kwargs))


def open_actions():
    """Действия окна рецептуры «открыть …» (окна расчётов, настройки, цвет, плёнки)."""
    import recepture
    return sorted(n for n in dir(recepture.ReceptureWindow)
                  if n.startswith("open_") and callable(getattr(recepture.ReceptureWindow, n)))


def test_examples_found():
    assert len(RECIPES) >= 3, RECIPES


@pytest.mark.parametrize("project,iteration,name", RECIPES, ids=["/".join(r) for r in RECIPES])
def test_open_recipe(ui_env, project, iteration, name):
    w = recipe_window(project, iteration, name)
    assert name in w.windowTitle()
    h.hover_all(w)
    for _ in h.tab_pages(w):
        w.grab()


# Параметры компонентов примеров, которых нет в reactives.db по умолчанию (там нули): типичные
# справочные значения — только чтобы расчёт рецептур-примеров проходил целиком.
SEED_UPDATE = {
    ("Solvents", "О-Ксилол"): {"density": "0,88"},
    ("pigments", "Диоксид титана (рутил)"): {"density": "4,1", "maslo": "18", "hiding": "40"},
    ("pigments", "Технический углерод"): {"density": "1,8", "maslo": "100", "hiding": "5"},
    ("Additives", "Диспергатор N01K"): {"density": "1,05"},
    ("Additives", "Attdry 69"): {"density": "1,0"},
    ("Films", "Акриловая смола A 077"): {"density": "1,0", "density_dry": "1,15", "suhoi": "0,6"},
}
SEED_INSERT = {  # наполнители примеров, которых нет в базе
    ("Fillers", "Мрамор"): {"density": "2,7", "maslo": "15"},
    ("Fillers", "Слюда мусковит"): {"density": "2,8", "maslo": "50"},
    ("Fillers", "Бентонит"): {"density": "2,4", "maslo": "60"},
}
# Опечатка в файле примера: «Технический углеродr» нет в базе (данные saves/, не ошибка приложения)
SAMPLE_TYPOS = {"Технический углеродr"}


@pytest.fixture
def seeded_db(ui_env):
    """Копия базы стенда с заполненными параметрами компонентов примеров; после теста — исходная."""
    import shutil
    import sqlite3
    from common.settings import get_database_path
    path = get_database_path()
    backup = path + ".orig"
    shutil.copyfile(path, backup)
    with sqlite3.connect(path) as conn:
        for (table, name), values in SEED_UPDATE.items():
            sets = ", ".join(f"{k} = ?" for k in values)
            cur = conn.execute(f"UPDATE {table} SET {sets} WHERE Name = ?", [*values.values(), name])
            assert cur.rowcount, f"нет {name} в {table}"
        for (table, name), values in SEED_INSERT.items():
            columns = ["Name", *values]
            conn.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                         [name, *values.values()])
    yield path
    shutil.move(backup, path)


@pytest.mark.parametrize("project,iteration,name", RECIPES, ids=["/".join(r) for r in RECIPES])
def test_recipe_calculates(seeded_db, recorder, project, iteration, name):
    """«Рассчитать» на рецептуре-примере (база с заполненными параметрами): все характеристики посчитаны,
    без модальных сообщений; баннер «не рассчитано» пуст."""
    w = recipe_window(project, iteration, name)
    buttons = [b for b in h.visible_buttons(w) if "рассчитать" in b.text().lower()]
    assert buttons, "нет кнопки «Рассчитать»"
    recorder.clear()
    buttons[0].click()
    h.process_events()
    data = w.recepture_data
    assert not [text for kind, text in recorder.calls if "ошибк" in text.lower()]
    assert not data.calc_errors, (data.calc_errors, data.problems)
    assert not data.problems, data.problems
    assert not data.failed_properties, data.failed_properties
    assert set(data.unresolved) <= SAMPLE_TYPOS, data.unresolved


def test_recipe_reports_missing_data(ui_env):
    """База по умолчанию (нулевые плотности): расчёт не падает, а перечисляет, каких данных не хватает (U-06)."""
    w = recipe_window(*MAIN_RECIPES[0])
    w.count_all()
    h.process_events()
    data = w.recepture_data
    assert data.calc_errors and data.problems
    assert "не указано" in w.problems_text()


def test_new_recipe(ui_env):
    w = recipe_window("Примеры", "Пример_итерации_1", "Новая рецептура", is_new=True)
    h.hover_all(w)
    h.click_all(w)


@pytest.mark.parametrize("project,iteration,name", MAIN_RECIPES, ids=["/".join(r) for r in MAIN_RECIPES])
def test_recipe_click_all(ui_env, project, iteration, name):
    """Все безопасные кнопки окна рецептуры (расчёт, сохранение, 2К, Word…) и открывшихся окон."""
    w = recipe_window(project, iteration, name)
    report = h.click_all(w)
    assert len(report.clicked) >= 3, report
    for window in report.opened:
        h.hover_all(window)
        h.click_all(window)


def test_recipe_open_actions_exist():
    names = open_actions()
    for expected in ("open_r_settings", "open_count_additives", "open_count_hardeners",
                     "open_recount_on_maslo", "open_count_recepture_const", "open_count_recepture_comb",
                     "open_philums", "open_choice_color"):
        assert expected in names, names


@pytest.mark.parametrize("action", [
    "open_r_settings", "open_count_additives", "open_count_hardeners", "open_recount_on_maslo",
    "open_count_recepture_const", "open_count_recepture_comb", "open_philums", "open_choice_color"])
@pytest.mark.parametrize("recipe", MAIN_RECIPES[:1], ids=lambda r: "/".join(r))
def test_recipe_tool_window(ui_env, recipe, action):
    """Окно расчёта открывается, наведение и все безопасные кнопки — без исключений."""
    w = recipe_window(*recipe)
    before = h.top_levels()
    getattr(w, action)()
    h.process_events()
    opened = h.new_windows(before)
    assert opened, f"{action} не открыл окно"
    for window in opened:
        h.hover_all(window)
        report = h.click_all(window)
        for extra in report.opened:
            h.hover_all(extra)


def test_recipe_tool_window_reopen(ui_env):
    """Повторное открытие окна расчёта после закрытия (C-26/C-31: окна «залипали» после close)."""
    w = recipe_window(*MAIN_RECIPES[0])
    for action in open_actions():
        before = h.top_levels()
        getattr(w, action)()
        h.process_events()
        first = h.new_windows(before)
        for window in first:
            window.close()
        h.process_events()
        before = h.top_levels()
        getattr(w, action)()
        h.process_events()
        again = h.new_windows(before)
        if first:
            assert again, f"{action}: окно не открывается повторно после закрытия"


def test_drag_component_row(ui_env, recorder):
    """Перетащить первую строку компонента на место второй: порядок строк меняется."""
    w = recipe_window(*MAIN_RECIPES[0])
    containers = h.drag_containers(w)
    assert containers, "в окне рецептуры нет перетаскиваемых строк"
    container = max(containers, key=lambda c: len(h.child_rows(c)))
    rows_before = h.child_rows(container)
    rows_after = h.drag_row(container, 0, 1, recorder)
    assert rows_after is not None, "перетаскивание не началось (QDrag.exec не вызван)"
    assert rows_after[:2] == [rows_before[1], rows_before[0]], "строки не поменялись местами"


def _component_names(window):
    """Названия компонентов в строках рецептуры (поля ввода внутри перетаскиваемых строк)."""
    names = []
    for container in h.drag_containers(window):
        for row in h.child_rows(container):
            edits = [e.text() for e in row.findChildren(QtWidgets.QLineEdit) if e.text().strip()]
            if edits:
                names.append(edits[0])
    return names


def test_recipe_drag_save_reopen(ui_env, recorder):
    """Поменять строки местами, сохранить, открыть заново — порядок сохранился, окно не «грязное»."""
    import main
    project, iteration, name = MAIN_RECIPES[0]
    w = recipe_window(project, iteration, name)
    container = max(h.drag_containers(w), key=lambda c: len(h.child_rows(c)))
    assert h.drag_row(container, 0, 1, recorder) is not None
    order = _component_names(w)
    assert len(order) >= 2, order
    save = [b for b in h.visible_buttons(w) if h.button_label(b).lower().startswith("сохранить")
            and "как" not in h.button_label(b).lower()]
    assert save, "нет кнопки «Сохранить»"
    save[0].click()
    h.process_events()
    assert not main.has_unsaved_changes(w)
    w.close()
    h.process_events()
    again = recipe_window(project, iteration, name)
    assert _component_names(again) == order
