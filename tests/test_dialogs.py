"""common/dialogs.py и совместимость InfoWindow (offscreen, ответы — через тестовый ответчик)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6 import QtCore, QtWidgets
from PySide6.QtWidgets import QMessageBox

from common import dialogs


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(app):
    w = QtWidgets.QWidget()
    w.resize(800, 500)
    w.show()
    yield w
    w.close()
    w.deleteLater()


class Recorder:
    """Ответчик, запоминающий вызовы и (опционально) нажимающий кнопку в настоящем окне."""

    def __init__(self, answer=None):
        self.answer = answer
        self.calls = []

    def __call__(self, kind, text, box):
        self.calls.append((kind, text, box))
        return self.answer(box) if callable(self.answer) else self.answer


@pytest.fixture
def responder():
    rec = Recorder()
    previous = dialogs.set_test_responder(rec)
    yield rec
    dialogs.set_test_responder(previous)


def buttons(box):
    return {box.buttonRole(b): b.text() for b in box.buttons()}


# --------------------------------------------------------------------------- сообщения

@pytest.mark.parametrize("func,kind,icon", [
    (dialogs.info, "info", QMessageBox.Icon.Information),
    (dialogs.warning, "warning", QMessageBox.Icon.Warning),
])
def test_info_warning(window, responder, func, kind, icon):
    assert func(window, "Остатки изменены", title="Склад") is None
    (k, text, box), = responder.calls
    assert (k, text) == (kind, "Остатки изменены")
    assert box.parentWidget() is window
    assert box.property("title") == "Склад" and box.icon() == icon
    assert [b.text() for b in box.buttons()] == ["ОК"]


def test_error_details(window, responder):
    dialogs.error(window, "Не удалось рассчитать плотность", details="Traceback: ...")
    (kind, _, box), = responder.calls
    assert kind == "error" and box.property("title") == "Ошибка"
    assert box.icon() == QMessageBox.Icon.Critical
    assert box.detailedText() == "Traceback: ..."


def test_default_parent_is_active_window(app, responder):
    dialogs.info(None, "Без родителя")
    (_, _, box), = responder.calls
    assert box.parentWidget() is QtWidgets.QApplication.activeWindow()


@pytest.mark.parametrize("answer", [True, False])
def test_confirm(window, responder, answer):
    responder.answer = answer
    assert dialogs.confirm(window, "Удалить проект «Примеры»?", ok_text="Удалить", destructive=True) is answer
    (kind, text, box), = responder.calls
    assert kind == "confirm" and text == "Удалить проект «Примеры»?"
    roles = buttons(box)
    assert roles[QMessageBox.ButtonRole.AcceptRole] == "Удалить"
    assert roles[QMessageBox.ButtonRole.RejectRole] == "Отмена"
    assert box.defaultButton().text() == "Отмена"  # Enter не удаляет
    assert box.escapeButton().text() == "Отмена"


def test_confirm_not_destructive_default_ok(window, responder):
    responder.answer = True
    dialogs.confirm(window, "Вычесть массы со склада?", ok_text="Вычесть")
    box = responder.calls[0][2]
    assert box.defaultButton().text() == "Вычесть"


@pytest.mark.parametrize("answer", ["save", "discard", "cancel"])
def test_ask_save(window, responder, answer):
    responder.answer = answer
    assert dialogs.ask_save(window, "База") == answer
    box = responder.calls[0][2]
    roles = buttons(box)
    assert roles == {QMessageBox.ButtonRole.AcceptRole: "Сохранить",
                     QMessageBox.ButtonRole.DestructiveRole: "Не сохранять",
                     QMessageBox.ButtonRole.RejectRole: "Отмена"}
    assert "База" in box.text()


def test_ask_save_rejects_bad_answer(window, responder):
    responder.answer = True
    with pytest.raises(ValueError):
        dialogs.ask_save(window, "База")


@pytest.mark.parametrize("answer,expected", [("  Итерация 2 ", "Итерация 2"), (None, None)])
def test_ask_text(window, responder, answer, expected):
    responder.answer = answer
    assert dialogs.ask_text(window, "Новая итерация", "Название:", "Итерация") == expected
    kind, text, box = responder.calls[0]
    assert kind == "ask_text" and text == "Название:"
    assert box.textValue() == "Итерация" and box.windowTitle() == "Новая итерация"


def test_real_buttons_without_responder(window):
    """Без ответчика окно реально показывается: нажимаем кнопки таймером."""
    def click(text):
        def press():
            box = QtWidgets.QApplication.activeModalWidget()
            for b in box.findChildren(QtWidgets.QAbstractButton):
                if b.text() == text:
                    b.click()
        QtCore.QTimer.singleShot(0, press)

    click("Не сохранять")
    assert dialogs.ask_save(window, "База") == "discard"
    click("Удалить")
    assert dialogs.confirm(window, "Удалить?", ok_text="Удалить", destructive=True) is True
    click("Отмена")
    assert dialogs.confirm(window, "Удалить?", ok_text="Удалить", destructive=True) is False


def test_safe_responder(window):
    with dialogs.test_responder(dialogs.safe_responder):
        assert dialogs.confirm(window, "Удалить?") is False
        assert dialogs.ask_save(window, "База") == "cancel"
        assert dialogs.ask_text(window, "Имя", "Имя:") is None
        dialogs.info(window, "ok")


# --------------------------------------------------------------------------- toast

def test_toast_action_fires(window, app):
    fired = []
    t = dialogs.toast(window, "Рецептура удалена", action_text="Отменить", action=lambda: fired.append(1))
    app.processEvents()
    assert t.parentWidget() is window and t.isVisible()
    assert t.geometry().bottom() <= window.height() and t.y() > window.height() // 2
    assert t.button.text() == "Отменить"
    t.button.click()
    assert fired == [1]
    assert not dialogs._toasts(window)


def test_toast_timeout_and_queue(window, app):
    toasts = [dialogs.toast(window, f"Сообщение {i}", timeout_ms=0) for i in range(4)]
    assert len(dialogs._toasts(window)) == 3  # самый старый закрыт
    assert toasts[0]._closing
    ys = [t.y() for t in toasts[1:]]
    assert ys == sorted(ys)  # новые ниже
    for t in toasts[1:]:
        t.dismiss()

    short = dialogs.toast(window, "Коротко", timeout_ms=10)
    QtCore.QTimer.singleShot(50, app.quit)
    app.exec()
    assert short._closing and not dialogs._toasts(window)


def test_toast_does_not_take_focus(window, app):
    edit = QtWidgets.QLineEdit(window)
    edit.show()
    edit.setFocus()
    t = dialogs.toast(window, "Сохранено", action_text="Отменить", action=lambda: None)
    app.processEvents()
    assert window.focusWidget() is edit
    t.dismiss()


# --------------------------------------------------------------------------- inline-ошибки

def test_field_error_in_layout(window, app):
    form = QtWidgets.QWidget(window)
    layout = QtWidgets.QVBoxLayout(form)
    edit = QtWidgets.QLineEdit(form)
    layout.addWidget(edit)
    layout.addWidget(QtWidgets.QPushButton("Сохранить", form))
    form.show()

    dialogs.set_field_error(edit, "Укажите плотность")
    assert edit.property("state") == "error"
    label = layout.itemAt(1).widget()
    assert isinstance(label, QtWidgets.QLabel) and label.text() == "Укажите плотность"
    assert label.property("role") == "field-error" and not label.isHidden()

    edit.textEdited.emit("1,2")  # пользователь исправляет — ошибка снимается
    assert edit.property("state") == "" and label.isHidden()

    dialogs.set_field_error(edit, "Снова")
    assert layout.itemAt(1).widget() is label and label.text() == "Снова"  # подпись не дублируется
    dialogs.set_field_error(edit, None)
    assert label.isHidden()


def test_field_error_form_layout_and_tooltip(window):
    form = QtWidgets.QWidget(window)
    layout = QtWidgets.QFormLayout(form)
    name = QtWidgets.QLineEdit(form)
    layout.addRow("Название", name)
    dialogs.set_field_error(name, "Укажите название")
    assert layout.rowCount() == 2
    assert layout.itemAt(1, QtWidgets.QFormLayout.ItemRole.FieldRole).widget().text() == "Укажите название"

    loose = QtWidgets.QLineEdit(window)  # без layout → подсказка
    loose.setToolTip("исходная")
    dialogs.set_field_error(loose, "Неверный формат")
    assert loose.toolTip() == "Неверный формат" and loose.property("state") == "error"
    dialogs.set_field_error(loose, None)
    assert loose.toolTip() == "исходная"


def test_field_errors_collector(window):
    form = QtWidgets.QWidget(window)
    layout = QtWidgets.QVBoxLayout(form)
    a, b = QtWidgets.QLineEdit(form), QtWidgets.QLineEdit(form)
    layout.addWidget(a)
    layout.addWidget(b)
    form.show()
    window.activateWindow()
    errors = dialogs.FieldErrors()
    assert not errors
    errors.add(b, "Ошибка Б")
    errors.add(a, "Ошибка А")
    assert len(errors) == 2 and errors.fields == [b, a]
    assert window.focusWidget() is b  # фокус — в первое ошибочное поле
    errors.clear()
    assert not errors and a.property("state") == "" and b.property("state") == ""


# --------------------------------------------------------------------------- InfoWindow

@pytest.fixture
def info_window(app):
    from newReactives import InfoWindow
    return InfoWindow


@pytest.mark.parametrize("answer,expected", [(True, 1), (False, 0)])
def test_infowindow_question(info_window, responder, answer, expected):
    """InfoWindow(text).exec() — вопрос ОК/Отмена (recepture.py:476, 754, 2485; projects.py:242, 481)."""
    responder.answer = answer
    assert info_window("Вычесть массы компонентов со склада?").exec() == expected
    kind, text, box = responder.calls[0]
    assert kind == "confirm" and text == "Вычесть массы компонентов со склада?"
    roles = buttons(box)
    assert roles[QMessageBox.ButtonRole.AcceptRole] == "ОК"
    assert roles[QMessageBox.ButtonRole.RejectRole] == "Отмена"
    assert box.property("title") == "Подтверждение"


def test_infowindow_delete_question(info_window, responder):
    responder.answer = True
    assert info_window("Вы уверены, что хотите удалить \nрецептуру: База").exec() == 1
    box = responder.calls[0][2]
    assert buttons(box)[QMessageBox.ButtonRole.AcceptRole] == "Удалить"
    assert box.defaultButton().text() == "Отмена"


@pytest.mark.parametrize("text", ["Остатки реактивов изменены.", ValueError("деление на ноль")])
def test_infowindow_message(info_window, responder, text):
    """InfoWindow(text, cancel_f=False).exec() — сообщение; результат truthy (newReactives.py:211)."""
    responder.answer = None
    w = info_window(text, cancel_f=False)
    assert w.exec() == 1
    kind, shown, box = responder.calls[0]
    assert kind == "info" and shown == str(text)
    assert [b.text() for b in box.buttons()] == ["ОК"]
    assert w.windowOpacity() == 1.0 and not w.styleSheet()


def test_infowindow_real_click(info_window, window):
    for label, expected in (("ОК", 1), ("Отмена", 0)):
        w = info_window("Сохранить?")
        QtCore.QTimer.singleShot(0, lambda l=label: [b.click() for b in w.buttons() if b.text() == l])
        assert w.exec() == expected
    w = info_window("Ничего не нашлось", cancel_f=False)
    QtCore.QTimer.singleShot(0, lambda: w.buttons()[0].click())
    assert w.exec_() == 1


def test_infowindow_has_parent(info_window, window, responder):
    window.activateWindow()
    w = info_window("x", cancel_f=False)
    assert w.parentWidget() is QtWidgets.QApplication.activeWindow()
    w2 = info_window("x", parent=window)
    assert w2.parentWidget() is window
