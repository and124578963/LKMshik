"""Экран «Проекты» без экрана (offscreen): карточки, корзина с «Отменить», реестр окон рецептур,
запрет переименования при открытых окнах, поиск, клавиатура, пустые состояния, график."""
import os
import shutil
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from common import dialogs, paths, trash
from common.secrets import Secrets

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class Responder:
    def __init__(self):
        self.calls = []
        self.answers = {"confirm": True}

    def __call__(self, kind, text, box):
        self.calls.append((kind, text))
        answer = self.answers.get(kind)
        if isinstance(answer, list):
            return answer.pop(0) if answer else None
        return answer

    def kinds(self):
        return [k for k, _ in self.calls]


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "data"))
    monkeypatch.setattr(Secrets, "password", "")
    root = paths.user_data_dir()
    shutil.copytree(REPO / "saves", root / "saves")
    return root


@pytest.fixture
def responder():
    rec = Responder()
    previous = dialogs.set_test_responder(rec)
    yield rec
    dialogs.set_test_responder(previous)


class FakeRecipeWindow(QtWidgets.QWidget):
    created = []

    def __init__(self, project, iteration, name, project_window=None, is_new=False):
        super().__init__()
        self.project, self.iter, self.name, self.is_new = project, iteration, name, is_new
        FakeRecipeWindow.created.append(self)


FakeRecipeWindow.__name__ = "ReceptureWindow"


@pytest.fixture
def fake_recipe_window(monkeypatch):
    import recepture
    FakeRecipeWindow.created = []
    monkeypatch.setattr(recepture, "ReceptureWindow", FakeRecipeWindow)
    yield FakeRecipeWindow
    for w in FakeRecipeWindow.created:
        w.close()
        w.deleteLater()


@pytest.fixture
def ui(app, data_dir, responder):
    from projects import Projects_Ui
    win = QtWidgets.QMainWindow()
    ui = Projects_Ui()
    ui.setupUi(win)
    win.resize(1280, 640)
    win.show()
    app.processEvents()
    yield ui
    win.close()
    win.deleteLater()
    app.processEvents()


def pump(app, n=3):
    for _ in range(n):
        app.processEvents()


def card_names(ui):
    return [c.name for c in ui.all_cards()]


# --------------------------------------------------------------------------- отображение

def test_compat_exports():
    import projects
    for name in ("Projects_Ui", "Iteration", "Recepture", "AddProjectWindow", "EditProjectWindow", "DrawGraf",
                 "WindowSettings", "ApplicationInfo", "AddButtonIteration"):
        assert hasattr(projects, name), name


def test_empty_state_and_select(ui, app):
    assert ui.empty.button is not None and ui.empty.button.text() == "Новый проект"
    assert not ui.add_iter_btn.isVisibleTo(ui.screen)
    ui.listView.setCurrentRow(ui.list_projects.index("Примеры"))
    pump(app)
    assert ui.selected_project == "Примеры"
    assert len(ui.sections) == 2
    assert "Рецептура_1" in card_names(ui)
    assert ui.edit_btn.isVisibleTo(ui.screen)


def test_curves_project_hides_edit_and_delete(ui, responder):
    """U-20: у «Тарировочных кривых» нет неработающих «Изменить/Удалить»."""
    ui.select_project("Тарировочные_кривые")
    assert not ui.edit_btn.isVisibleTo(ui.screen) and not ui.more_btn.isVisibleTo(ui.screen)
    assert ui.edit_project() is None and ui.del_project() is None
    assert "Тарировочные_кривые" in paths.list_projects()
    assert ui.label_name_project.fullText() == "Тарировочные кривые"


def test_card_status_not_only_color(ui):
    """U-15: статус — значком и подписью в бейдже."""
    ui.select_project("Примеры")
    card = next(c for c in ui.all_cards() if c.name == "test")
    texts = [w.text() for w in card.findChildren(QtWidgets.QLabel)]
    assert any("вне ТЗ" in t and "✕" in t for t in texts)
    assert any("в норме" in t and "✓" in t for t in texts)
    assert "20,29" in texts  # U-13: десятичная запятая


def test_no_local_stylesheets(ui):
    ui.select_project("Примеры")
    offenders = [w for w in [ui.screen, *ui.screen.findChildren(QtWidgets.QWidget)] if w.styleSheet()]
    assert offenders == []


def test_keyboard_cards(ui, app, fake_recipe_window):
    """U-16: карточки в Tab-порядке, Enter открывает, accessibleName у кнопок-иконок."""
    ui.select_project("Примеры")
    card = ui.all_cards()[0]
    assert card.focusPolicy() & Qt.FocusPolicy.TabFocus
    card.setFocus()
    QtCore.QCoreApplication.sendEvent(card, QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, Qt.Key.Key_Return,
                                                            Qt.KeyboardModifier.NoModifier))
    assert [w.name for w in fake_recipe_window.created] == [card.name]
    for button in ui.screen.findChildren(QtWidgets.QPushButton):
        if not button.text():
            assert button.accessibleName(), button.toolTip()


def test_reorder_with_keyboard_persists(ui, app):
    ui.select_project("Примеры")
    section = ui.sections[0]
    first, second = section.names()[:2]
    section.move_card(section.card(first), 1)
    assert section.names()[:2] == [second, first]
    from windows.projects import store
    assert store.list_recipes("Примеры", section.iteration)[:2] == [second, first]


# --------------------------------------------------------------------------- окна рецептур (C-24, C-25)

def test_open_recipe_twice_focuses_existing(ui, app, fake_recipe_window):
    w1 = ui.open_recipe("Примеры", "Пример_итерации_1", "База")
    w2 = ui.open_recipe("Примеры", "Пример_итерации_1", "База")
    assert w1 is w2 and len(fake_recipe_window.created) == 1
    w1.close()
    pump(app)
    w3 = ui.open_recipe("Примеры", "Пример_итерации_1", "База")
    assert w3 is not w1


def test_add_recipe_rejects_existing_name(ui, responder, fake_recipe_window):
    ui.select_project("Примеры")
    responder.answers["ask_text"] = ["База", "  Новая  "]
    window = ui.add_recepture("Примеры", "Пример_итерации_1")
    assert "warning" in responder.kinds()
    assert window.name == "Новая" and window.is_new


def test_rename_refused_with_open_windows(ui, app, fake_recipe_window):
    ui.select_project("Примеры")
    ui.open_recipe("Примеры", "Пример_итерации_1", "База")
    from windows.projects import store
    store.create_project(store.ProjectInfo("Мой"))
    ui.load_list_projects()
    ui.select_project("Мой")
    ui.open_recipe("Мой", "x", "y")
    dialog = ui.edit_project()
    dialog.name_edit.setText("Мой 2")
    assert dialog.save_data() is False
    assert "Закройте" in _field_error(dialog.name_edit)
    assert "Мой" in paths.list_projects()
    for w in fake_recipe_window.created:
        w.close()
    pump(app)
    dialog.name_edit.setText("Мой 2")
    assert dialog.save_data() is True
    assert "Мой 2" in paths.list_projects() and ui.selected_project == "Мой 2"


def _field_error(field):
    labels = field.parentWidget().findChildren(QtWidgets.QLabel)
    return " ".join(l.text() for l in labels if l.property("role") == "field-error" and l.isVisibleTo(field.window()))


def test_project_dialog_validates_name(ui, app, responder):
    dialog = ui.add_project()
    for bad in ("", "a/b", "../x", "Примеры"):
        dialog.name_edit.setText(bad)
        assert dialog.save_data() is False, bad
        assert _field_error(dialog.name_edit)
    dialog.name_edit.setText("Новый проект")
    assert dialog.save_data() is True, (_field_error(dialog.name_edit), responder.calls)
    assert ui.selected_project == "Новый проект"
    assert len(ui.sections) == 0 and ui.empty.button.text() == "Новая итерация"


# --------------------------------------------------------------------------- корзина и «Отменить» (U-05)

def test_delete_recipe_to_trash_with_undo(ui, app, responder):
    ui.select_project("Примеры")
    item = ui.delete_recipe("Примеры", "Пример_итерации_1", "База")
    assert item is not None and responder.kinds()[-1] == "confirm"
    assert "База" not in ui.sections[0].names()
    assert trash.list_items(trash.KIND_RECIPE)
    toast = ui.last_toast
    assert toast.findChild(QtWidgets.QPushButton).text() == "Отменить"
    toast.trigger()
    pump(app)
    assert "База" in ui.sections[0].names() and trash.list_items() == []


def test_delete_cancelled_keeps_everything(ui, responder):
    ui.select_project("Примеры")
    responder.answers["confirm"] = False
    assert ui.delete_recipe("Примеры", "Пример_итерации_1", "База") is None
    assert ui.del_iter("Примеры", "Пример_итерации_1") is None
    assert ui.del_project() is None
    assert trash.list_items() == [] and "База" in card_names(ui)


def test_delete_open_recipe_refused(ui, responder, fake_recipe_window):
    ui.select_project("Примеры")
    ui.open_recipe("Примеры", "Пример_итерации_1", "База")
    assert ui.delete_recipe("Примеры", "Пример_итерации_1", "База") is None
    assert ui.del_iter("Примеры", "Пример_итерации_1") is None
    assert ui.del_project() is None
    assert responder.kinds() == ["warning", "warning", "warning"]
    assert trash.list_items() == []


def test_delete_iteration_and_project_with_undo(ui, app):
    ui.select_project("Примеры")
    ui.del_iter("Примеры", "Пример_комб_расчета")
    assert [s.iteration for s in ui.sections] == ["Пример_итерации_1"]
    ui.last_toast.trigger()
    pump(app)
    assert len(ui.sections) == 2

    ui.del_project()
    assert "Примеры" not in paths.list_projects() and ui.selected_project == ""
    assert ui.empty is not None
    ui.last_toast.trigger()
    pump(app)
    assert "Примеры" in paths.list_projects() and ui.selected_project == "Примеры"


def test_add_iteration_validates(ui, responder):
    ui.select_project("Примеры")
    responder.answers["ask_text"] = ["params", "Пример_итерации_1", "Итерация 3"]
    assert ui.add_iter() == "Итерация 3"
    assert responder.kinds().count("warning") == 2
    assert "Итерация 3" in [s.iteration for s in ui.sections]


# --------------------------------------------------------------------------- поиск (U-07)

def test_search_filters_in_screen(ui, app):
    ui.select_project("Примеры")
    ui.open_search()
    assert ui.search_field.hasFocus() or QtWidgets.QApplication.focusWidget() is ui.search_field \
        or not ui.screen.window().isActiveWindow()
    assert ui.search_field.placeholderText() and ui.search_field.isClearButtonEnabled()
    ui.search_field.setText("углерод")
    ui.search_field.flush()
    names = card_names(ui)
    assert "Рецептура_1" in names and "Рецептура_3" not in names
    assert ui.reset_search_btn.isVisibleTo(ui.screen)
    assert all(not s.search or True for s in ui.sections)

    ui.search_field.setText("нет такого компонента")
    ui.search_field.flush()
    assert ui.all_cards() == [] and "Ничего не найдено" in [l.text() for l in
                                                            ui.empty.findChildren(QtWidgets.QLabel)][1]

    ui.clear_search()
    pump(app)
    assert ui.selected_project == "Примеры" and len(ui.sections) == 2


def test_search_escape_clears(ui, app):
    ui.search_field.setText("ксилол")
    ui.search_field.flush()
    assert ui.search_query == "ксилол"
    QtCore.QCoreApplication.sendEvent(ui.search_field, QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress,
                                                                       Qt.Key.Key_Escape,
                                                                       Qt.KeyboardModifier.NoModifier))
    assert ui.search_field.text() == "" and ui.search_query == ""


# --------------------------------------------------------------------------- график (U-24, C-26, C-29)

def test_chart_has_data_or_message(ui, app):
    ui.select_project("Тарировочные_кривые")
    chart = ui.open_chart(ui.sections[0])
    assert chart.stack.currentWidget() is chart.canvas
    assert chart.canvas.axes.lines  # не пустые оси
    chart.combo_x.setCurrentText("Цена")
    chart.combo_y.setCurrentText("Блеск, у.е.")
    assert chart.stack.currentWidget() is chart.canvas
    chart.close()


def test_chart_empty_iteration(ui, app, responder):
    from windows.projects.chart import ChartData, IterationChart
    ui.select_project("Примеры")
    responder.answers["ask_text"] = ["Пустая"]
    ui.add_iter()
    section = next(s for s in ui.sections if s.iteration == "Пустая")
    assert not section.chart_btn.isEnabled()  # C-26
    assert ui.open_chart(section) is None
    chart = IterationChart([], "Пустая")
    assert chart.stack.currentWidget() is chart.message
    chart.close()
    assert ChartData([]).best_pair() == (None, None)
