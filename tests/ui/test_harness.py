"""Проверка самого стенда: исключения в слотах ловятся, модальные окна не блокируют, экран нужного размера."""
from __future__ import annotations

from PySide6 import QtGui, QtWidgets

from tests.ui import helpers as h


def test_slot_exception_is_collected(slot_errors):
    button = QtWidgets.QPushButton("boom")

    def boom():
        raise RuntimeError("исключение в слоте")

    button.clicked.connect(boom)
    button.click()
    h.process_events()
    assert len(slot_errors) == 1 and "исключение в слоте" in slot_errors[0]
    slot_errors.clear()  # иначе тест упадёт — это и проверяется


def test_modal_dialogs_do_not_block(recorder):
    from common import dialogs
    assert dialogs.confirm(None, "Удалить всё?", destructive=True) is False
    assert dialogs.ask_save(None, "Документ") == "discard"
    assert QtWidgets.QDialog().exec() == 0
    assert QtWidgets.QFileDialog.getOpenFileName()[0] == ""
    assert not QtWidgets.QColorDialog.getColor().isValid()
    assert QtGui.QDesktopServices.openUrl("https://example.org")
    kinds = [k for k, _ in recorder.calls]
    assert kinds[:2] == ["confirm", "ask_save"]


def test_destructive_buttons_detected():
    from common import theme
    danger = theme.set_variant(QtWidgets.QPushButton("Готово"), "danger")
    assert h.is_destructive(danger)
    assert h.is_destructive(QtWidgets.QPushButton("  Удалить"))
    assert h.is_destructive(QtWidgets.QPushButton("Списать компоненты"))
    assert not h.is_destructive(QtWidgets.QPushButton("Сохранить"))


def test_screen_profile():
    screen = QtWidgets.QApplication.primaryScreen().geometry()
    assert (screen.width(), screen.height()) == h.SCREEN


def test_network_disabled():
    import pytest
    import requests
    with pytest.raises(requests.exceptions.ConnectionError):
        requests.get("https://лкмщик.рф/", timeout=1)
