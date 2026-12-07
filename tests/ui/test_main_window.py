"""Главное окно: регистрация → вход → «Мои проекты», меню, кнопки, наведение."""
from __future__ import annotations

import pytest
from PySide6 import QtWidgets

from tests.ui import helpers as h


def _line_edits(window):
    return [e for e in window.findChildren(QtWidgets.QLineEdit) if e.isVisibleTo(window)]


def _button(window, word):
    buttons = [b for b in h.visible_buttons(window) if word.lower() in b.text().lower()]
    assert buttons, f"нет кнопки «{word}» в {[b.text() for b in h.visible_buttons(window)]}"
    return buttons[0]


@pytest.fixture
def unregistered(ui_env):
    """Временно «удалить» пользователя (пароль), чтобы MainWindow показал регистрацию."""
    from common.secrets import DEFAULT_KEY, Secrets
    from common.settings import _config, update_config_param
    with _config() as config:
        saved = config.get("password")
        if "password" in config:
            del config["password"]
            config.commit()
    yield
    if saved is not None:
        with _config() as config:
            config["password"] = saved
            config.commit()
    else:
        update_config_param("password", DEFAULT_KEY, password="")
    Secrets.password = ""


def test_register_entry_main(unregistered):
    """Регистрация с пустым паролем → экран входа → вход → проекты."""
    import main
    w = h.show(main.MainWindow())
    assert "Создание пользователя" in w.windowTitle()
    h.hover_all(w)
    edits = _line_edits(w)
    assert len(edits) >= 5  # имя, e-mail, компания, пароль ×2
    edits[0].setText("Тест")
    _button(w, "Создать").click()
    h.process_events()
    assert "Вход" in w.windowTitle()

    password = [e for e in _line_edits(w) if e.echoMode() == QtWidgets.QLineEdit.EchoMode.Password]
    assert password
    password[0].setText("неверный")
    _button(w, "Войти").click()
    h.process_events()
    assert "Вход" in w.windowTitle(), "неверный пароль не должен пускать"

    password = [e for e in _line_edits(w) if e.echoMode() == QtWidgets.QLineEdit.EchoMode.Password]
    password[0].setText("")
    _button(w, "Войти").click()
    h.process_events()
    assert "проекты" in w.windowTitle().lower()


def test_register_password_mismatch(unregistered):
    import main
    w = h.show(main.MainWindow())
    edits = [e for e in _line_edits(w) if e.echoMode() == QtWidgets.QLineEdit.EchoMode.Password]
    edits[0].setText("a")
    edits[1].setText("b")
    _button(w, "Создать").click()
    h.process_events()
    assert "Создание пользователя" in w.windowTitle()


def test_entry_state(ui_env):
    import main
    w = h.show(main.MainWindow())
    assert "Вход" in w.windowTitle()
    h.hover_all(w)
    assert not h.size_problems(w)


def test_main_state_buttons_and_hover(main_window):
    w = main_window
    h.hover_all(w)
    report = h.click_all(w)
    assert report.clicked, "на экране проектов не нашлось ни одной кнопки"
    for window in report.opened:
        h.hover_all(window)
        h.click_all(window)


SKIP_ACTIONS = ("Выход", "Закрыть окно", "Полноэкранный режим", "Свернуть", "Увеличить")


def test_main_menu_actions(main_window, recorder):
    """Все пункты главного меню (кроме выхода/закрытия/режимов окна) срабатывают без ошибок."""
    w = main_window
    menu_bars = [m for m in QtWidgets.QApplication.topLevelWidgets() if isinstance(m, QtWidgets.QMenuBar)]
    menu_bars += w.findChildren(QtWidgets.QMenuBar)
    assert menu_bars, "нет строки меню"
    report = h.ClickReport()
    for bar in menu_bars:
        for action in bar.actions():
            if action.menu() is not None:
                h.trigger_menu(action.menu(), report,
                               lambda a: a.text().replace("&", "") in SKIP_ACTIONS)
    names = " ".join(report.clicked)
    for expected in ("Моя лаборатория", "Найти", "Настройки", "О программе"):
        assert expected in names, f"нет пункта меню «{expected}»: {names}"
    assert any(kind.startswith("QMessageBox.about") for kind, _ in recorder.calls)
    assert any(kind == "openUrl" for kind, _ in recorder.calls)
