"""Окно рецептуры без экрана: флаг изменений (C-02, U-04), закрытие, удаление (C-01), автопересчёт (U-11),
горячие клавиши (U-22), окна инструментов (U-27, U-01), настройки (C-10), цвет (C-05), перетаскивание (C-16)."""
import os
import shutil

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
import shiboken6  # noqa: F401
from PySide6 import QtCore, QtGui, QtWidgets
from sqlitedict import SqliteDict

from common import dialogs, paths, trash

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT, ITERATION, RECIPE = "Примеры", "Пример_итерации_1", "Рецептура_1"


@pytest.fixture(scope="module")
def app():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from common import theme
    theme.apply_theme(app, "light")
    return app


@pytest.fixture
def data_dir(tmp_path, monkeypatch, app):
    root = tmp_path / "data"
    root.mkdir()
    shutil.copytree(os.path.join(ROOT, "saves"), root / "saves")
    shutil.copy(os.path.join(ROOT, "reactives.db"), root / "reactives.db")
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(root))
    return root


class Answers:
    def __init__(self):
        self.calls = []
        self.answers = {"confirm": True, "ask_save": "discard", "ask_text": None}

    def __call__(self, kind, text, box):
        self.calls.append((kind, text))
        answer = self.answers.get(kind)
        return answer(text) if callable(answer) else answer


@pytest.fixture
def answers(app):
    responder = Answers()
    previous = dialogs.set_test_responder(responder)
    yield responder
    dialogs.set_test_responder(previous)


def pump(app, ms=0):
    deadline = QtCore.QDeadlineTimer(ms)
    while True:
        app.processEvents()
        if deadline.hasExpired():
            break
        QtCore.QThread.msleep(10)


@pytest.fixture
def window(data_dir, answers, app):
    from recepture import ReceptureWindow
    w = ReceptureWindow(PROJECT, ITERATION, RECIPE)
    w.show()
    pump(app, 50)
    yield w
    import shiboken6
    if shiboken6.isValid(w) and not w.isHidden():
        w.setWindowModified(False)
        w.close()
    pump(app)


def stored(name=RECIPE):
    with SqliteDict(paths.saves_path(PROJECT, ITERATION)) as d:
        return d.get(name)


def test_opens_clean_with_properties_and_fits_screen(window, app):
    assert not window.isWindowModified()
    assert "[*]" in window.windowTitle()
    assert window.properties.values["price"].text() not in ("", "—")
    assert window.minimumWidth() <= 1280 and window.minimumHeight() <= 640
    assert window.recepture_data.calc_errors is not None
    assert "Пересчитано" in window.properties.status.text()


def test_mass_edit_marks_modified_and_recalculates(window, app):
    row = window.component_one.rows()[0]
    row.mass_edit.setText("30")
    assert window.isWindowModified()
    assert window.recalc_timer.isActive()
    pump(app, 400)
    assert not window.recalc_timer.isActive()
    assert window.amount_all_value.text().startswith("72,57")


def test_delete_row_marks_modified_and_updates_total(window, app):
    before = window.amount_all_value.text()
    window.component_one.remove_row(window.component_one.rows()[0])
    assert window.isWindowModified()
    assert window.amount_all_value.text() != before


def test_move_row_marks_modified_and_keeps_order(window):
    first = window.component_one.rows()[0].get_data()
    window.component_one.move_row(window.component_one.rows()[0], 2)
    assert window.isWindowModified()
    window.collect_rows_data()
    assert window.recepture_data.component_list[2] == first


@pytest.mark.parametrize("change", ["2k", "notes", "experiment", "comment"])
def test_other_changes_mark_modified(window, change):
    if change == "2k":
        window.show_2k()
    elif change == "notes":
        window.description.setPlainText("новая заметка")
    elif change == "experiment":
        edit = next(e for _n, _v, e, _c in window.experiment.rows if e is not None)
        edit.setText("42")
    else:
        window.component_one.rows()[1].toggle_comment()
    assert window.isWindowModified()


def test_settings_dialog_opening_does_not_modify(window, app):
    dialog = window.open_r_settings()
    assert dialog.parent() is window
    assert not window.isWindowModified()
    dialog.density_e.setText("abc")
    dialog.save()
    assert dialog.isVisible() and dialog.density_e.property("state") == "error"
    dialog.density_e.setText("")
    dialog.price_k_e.setText("")
    dialog.save()
    assert window.recepture_data.price_K == 1.0 and window.recepture_data.accurate_density == 0.0


def test_close_cancel_keeps_window(window, answers, app):
    window.component_one.rows()[0].mass_edit.setText("1")
    answers.answers["ask_save"] = "cancel"
    assert not window.close()
    assert window.isVisible()
    answers.answers["ask_save"] = "discard"
    original = stored()[1][0]
    assert window.close()
    assert stored()[1][0] == original


def test_close_save_writes_file(window, answers, app):
    window.component_one.rows()[0].mass_edit.setText("33,3")
    answers.answers["ask_save"] = "save"
    assert window.close()
    assert stored()[1][0] == "33,3"


def test_save_shortcut_and_position_kept(window, app):
    assert QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Save) in window.save_action.shortcuts()
    assert QtGui.QKeySequence("Ctrl+Return") in window.calc_action.shortcuts()
    position = stored()[9]["position"]
    window.component_one.rows()[0].mass_edit.setText("20")
    window.save_action.trigger()
    assert not window.isWindowModified()
    assert stored()[1][0] == "20"
    assert stored()[9]["position"] == position     # C-04


def test_delete_moves_to_trash_without_writing_back(window, answers, app):
    """C-01: правки + удаление → рецептура не восстанавливается сохранением."""
    window.component_one.rows()[0].mass_edit.setText("1")
    window.delete()
    pump(app)
    assert stored() is None
    assert "ask_save" not in [kind for kind, _ in answers.calls]
    items = trash.list_items(trash.KIND_RECIPE)
    assert items and items[0].key == RECIPE
    trash.restore(items[0])
    assert stored() is not None


def test_tool_windows_are_children_and_fit(window, app):
    for opener in ("open_count_additives", "open_count_hardeners", "open_recount_on_maslo",
                   "open_count_recepture_const", "open_count_recepture_comb", "open_philums",
                   "open_choice_color", "open_r_settings"):
        tool = getattr(window, opener)()
        assert tool is not None, opener
        assert tool.parent() is window, opener
        assert tool.minimumSizeHint().width() <= 1280 and tool.minimumSizeHint().height() <= 640, opener
        tool.close()
        pump(app)
    assert not window.isWindowModified()


def test_curve_click_without_curve_explains(window, answers, app):
    tool = window.open_count_recepture_const()
    tool.onclick(type("E", (), {"xdata": 0.5})())
    assert answers.calls[-1][0] == "info" and "кривую" in answers.calls[-1][1]
    tool.select_curve(paths.list_curves()[0])
    assert tool.curve is not None and len(tool.curve.points) >= 5


def test_color_none_is_ignored(window):
    color = window.recepture_data.recepture_color
    window.set_selected_color(None)
    assert window.recepture_data.recepture_color == color and not window.isWindowModified()
    dialog = window.open_choice_color()
    assert not dialog.button.isEnabled()
    window.set_selected_color("#ff102030")
    assert window.isWindowModified() and window.recepture_data.recepture_color == "#ff102030"


def test_drag_from_outside_is_ignored(window):
    editor = window.component_one
    mime = QtCore.QMimeData()
    mime.setImageData(QtGui.QImage(4, 4, QtGui.QImage.Format.Format_ARGB32))
    fake = type("E", (), {"mimeData": lambda self: mime, "source": lambda self: None})()
    assert not editor._accepts(fake)
    row = editor.rows()[0]
    mime2 = QtCore.QMimeData()
    mime2.setData("application/x-lkmshik-recipe-row", QtCore.QByteArray(b"1"))
    other_row = window.component_two.rows()[0]
    assert editor._accepts(type("E", (), {"mimeData": lambda self: mime2, "source": lambda self: row})())
    assert not editor._accepts(type("E", (), {"mimeData": lambda self: mime2, "source": lambda self: other_row})())


def test_recount_mass_and_word_export(window, answers, app, tmp_path, monkeypatch):
    answers.answers["ask_text"] = "100"
    window.recount_mass()
    window.collect_rows_data()
    assert window.recepture_data.count_mass(all=True) == pytest.approx(100, abs=0.01)
    assert window.isWindowModified()

    target = str(tmp_path / "out.docx")
    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (target, "")))
    monkeypatch.setattr(QtGui.QDesktopServices, "openUrl", staticmethod(lambda *a: True))
    # экспортировать, даже если часть характеристик не рассчитана; шифры не подставлять
    answers.answers["confirm"] = lambda text: "шифры" not in text
    model = window.recepture_data
    before = list(model.component_list)
    window.save_word()
    assert os.path.exists(target)
    assert model.component_list == before


def test_new_recipe_unsaved_delete(data_dir, answers, app):
    from recepture import ReceptureWindow
    w = ReceptureWindow(PROJECT, ITERATION, "Новая", is_new=True)
    w.show()
    pump(app, 20)
    assert not w.isWindowModified()
    w.delete()          # C-18: удаление несохранённой рецептуры без ошибки
    pump(app)
    assert stored("Новая") is None
