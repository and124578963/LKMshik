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
    before = h.top_levels()
    for bar in menu_bars:
        for action in bar.actions():
            if action.menu() is not None:
                h.trigger_menu(action.menu(), report,
                               lambda a: a.text().replace("&", "") in SKIP_ACTIONS)
    names = " ".join(report.clicked)
    for expected in ("Моя лаборатория", "Найти", "Настройки", "О программе"):
        assert expected in names, f"нет пункта меню «{expected}»: {names}"
    # «Настройки…» и «О программе» открывают диалог настроек приложения (страницы «Профиль»/«О программе»)
    assert any(type(x).__name__ == "AppSettingsDialog" for x in h.new_windows(before))
    assert any(kind == "openUrl" for kind, _ in recorder.calls)


def _app_settings(page: str = "appearance"):
    from windows.app_settings import AppSettingsDialog
    return h.show(AppSettingsDialog(None, page))


def test_app_settings_pages_and_buttons(ui_env, recorder):
    """Настройки приложения (бывшие WindowSettings/ApplicationInfo): все разделы сайдбара, наведение,
    безопасные кнопки (без «Закрыть», очистки корзины и сброса пути к базе)."""
    w = _app_settings()
    pages = []
    for owner in h.tab_pages(w):
        if owner is not None:
            pages.append(w.current_page())
            h.hover_all(w)
    assert {"appearance", "data", "privacy", "profile", "about"} <= set(pages), pages
    skip = ("закрыть", "очист", "по умолчанию")
    report = h.click_all(w, skip=lambda b: any(s in h.button_label(b).lower() for s in skip))
    labels = " ".join(report.clicked)
    assert "Создать сейчас" in labels and "Открыть" in labels, report
    assert any(kind == "openUrl" for kind, _ in recorder.calls)


def test_app_settings_theme_radio(ui_env):
    """Радиокнопки темы в «Внешнем виде» переключают тему, и наоборот — смена темы отмечает кнопку."""
    from common import theme
    w = _app_settings("appearance")
    w.theme_buttons["dark"].click()
    h.process_events()
    assert theme.current_mode() == "dark"
    theme.set_mode("light")
    h.process_events()
    assert w.theme_buttons["light"].isChecked()
