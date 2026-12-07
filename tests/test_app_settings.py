"""windows/app_settings.py — окно «Настройки» (offscreen) и его связь с главным окном."""
import os
import shutil
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

from common import dialogs, paths, theme, trash  # noqa: E402

REPO_DB = Path(__file__).resolve().parent.parent / "reactives.db"


@pytest.fixture(scope="module")
def app():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    theme.apply_theme(app, "light")
    return app


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    (d / "saves").mkdir(parents=True)
    shutil.copy(REPO_DB, d / paths.DATABASE_NAME)
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(d))
    return d


@pytest.fixture
def answers():
    """Ответы на модальные окна: confirm → значение из списка; записывает вопросы."""
    log = []
    replies = {"confirm": True}

    def responder(kind, text, box):
        log.append((kind, text))
        return replies.get(kind)

    previous = dialogs.set_test_responder(responder)
    yield log, replies
    dialogs.set_test_responder(previous)


@pytest.fixture
def dialog(app, data_dir, answers):
    from windows.app_settings import AppSettingsDialog
    opened = []
    d = AppSettingsDialog()
    d.open_url = lambda url: opened.append(url) or True
    d.opened_urls = opened
    yield d
    d.close()
    theme.set_mode("light")


def make_project(data_dir, name):
    p = data_dir / "saves" / name
    p.mkdir()
    (p / "params").write_text("x")
    return p


def test_pages_and_size(dialog):
    from windows.app_settings import PAGES
    assert dialog.sidebar.count() == len(PAGES)
    for key, _ in PAGES:
        dialog.show_page(key)
        assert dialog.current_page() == key
    dialog.show()
    QtWidgets.QApplication.processEvents()
    hint = dialog.minimumSizeHint()
    assert dialog.minimumWidth() <= 1280 and dialog.minimumHeight() <= 640
    assert hint.width() <= 1280 and hint.height() <= 640
    assert dialog.width() <= 1280 and dialog.height() <= 640
    # без локальных стилей — только свойства темы
    for w in [dialog, *dialog.findChildren(QtWidgets.QWidget)]:
        assert not w.styleSheet(), w


def test_theme_radio_sets_mode_and_syncs(dialog):
    dialog.theme_buttons["dark"].setChecked(True)
    assert theme.current_mode() == "dark" and theme.is_dark()
    theme.set_mode("system")  # например, из меню «Вид → Тема»
    assert dialog.theme_buttons["system"].isChecked()


def test_data_paths_and_open(dialog, data_dir):
    assert dialog.data_dir_label.text() == str(paths.user_data_dir())
    assert dialog.database_label.text() == str(paths.user_data_dir() / paths.DATABASE_NAME)
    assert not dialog.default_db_btn.isEnabled()
    dialog.open_data_btn.click()
    assert dialog.opened_urls[-1].toLocalFile().rstrip("/") == str(paths.user_data_dir())


def test_change_and_reset_database(dialog, data_dir, tmp_path, answers):
    from common.settings import get_database_path
    log, _ = answers
    other = tmp_path / "other.db"
    shutil.copy(REPO_DB, other)
    dialog.choose_file = lambda: str(other)
    dialog.change_database()
    assert get_database_path() == str(other)
    assert dialog.database_label.text() == str(other) and dialog.default_db_btn.isEnabled()

    junk = tmp_path / "junk.db"
    junk.write_text("not a db")
    dialog.choose_file = lambda: str(junk)
    dialog.change_database()
    assert get_database_path() == str(other)  # не сменилась
    assert log[-1][0] == "warning"

    dialog.reset_database()
    assert get_database_path() == str(paths.user_data_dir() / paths.DATABASE_NAME)


def test_backup_now(dialog, data_dir):
    dialog.backup_btn.click()
    assert any(p.name.startswith("reactives_") for p in (data_dir / "backup").iterdir())
    assert "Последняя" in dialog.backup_label.text()


def test_trash_restore_delete_purge(dialog, data_dir, answers):
    log, replies = answers
    item_a = trash.move_to_trash(make_project(data_dir, "Эмали"), kind=trash.KIND_PROJECT, label="Эмали")
    trash.move_to_trash(make_project(data_dir, "Грунты"), kind=trash.KIND_PROJECT, label="Грунты")
    restored = []
    dialog.dataRestored.connect(lambda: restored.append(True))
    dialog.refresh_trash()
    tree = dialog.trash_tree
    assert tree.topLevelItemCount() == 2
    assert not dialog.restore_btn.isEnabled()

    def select(label):
        tree.clearSelection()
        for i in range(tree.topLevelItemCount()):
            if tree.topLevelItem(i).text(1) == label:
                tree.topLevelItem(i).setSelected(True)

    select("Эмали")
    assert dialog.restore_btn.isEnabled()
    dialog.restore_btn.click()
    assert (data_dir / "saves" / "Эмали" / "params").exists() and restored == [True]
    assert [i.id for i in trash.list_items()] != [item_a.id] and tree.topLevelItemCount() == 1

    # «Удалить навсегда»: отмена ничего не удаляет
    select("Грунты")
    replies["confirm"] = False
    dialog.delete_btn.click()
    assert len(trash.list_items()) == 1 and log[-1][0] == "confirm"
    replies["confirm"] = True
    select("Грунты")
    dialog.delete_btn.click()
    assert trash.list_items() == [] and not tree.isVisible()

    # «Очистить старше 30 дней» не трогает свежие элементы
    trash.move_to_trash(make_project(data_dir, "Лаки"), kind=trash.KIND_PROJECT, label="Лаки")
    dialog.refresh_trash()
    dialog.purge_btn.click()
    assert len(trash.list_items()) == 1


def test_privacy_consents(dialog, data_dir):
    import activation
    assert not dialog.consent_stats_cb.isChecked() and not dialog.consent_device_cb.isEnabled()
    assert dialog.stats_details_label.text() == activation.STATS_DETAILS_TEXT
    dialog.consent_stats_cb.setChecked(True)
    dialog.consent_device_cb.setChecked(True)
    assert activation.login_stats_consent() == (True, True)
    dialog.consent_stats_cb.setChecked(False)
    assert activation.login_stats_consent() == (False, False)
    assert not dialog.consent_device_cb.isChecked() and not dialog.consent_device_cb.isEnabled()


def test_profile_saved_on_close(app, data_dir, answers):
    from common.settings import get_config_param, update_config_param
    from windows.app_settings import AppSettingsDialog
    update_config_param("name", "Иван")
    d = AppSettingsDialog()
    assert d.profile_edits["name"].text() == "Иван"
    d.profile_edits["company"].setText("ООО Краски")
    d.close()
    assert get_config_param("company") == "ООО Краски" and get_config_param("name") == "Иван"


def test_about_page(dialog):
    from common.settings import get_app_version
    assert dialog.version_label.text() == get_app_version()


def test_main_window_opens_single_dialog(app, data_dir, answers):
    import main
    win = main.MainWindow()
    try:
        assert win.settings_action.menuRole() == QtGui.QAction.MenuRole.PreferencesRole
        assert win.settings_action.isEnabled()  # доступно и до входа
        first = win.open_app_settings()
        assert win.open_app_settings("about") is first and first.current_page() == "about"
        first.theme_buttons["dark"].setChecked(True)
        assert win.theme_actions["dark"].isChecked()
        first.close()
        QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        assert win.settings_dialog is None
        assert win.open_app_settings() is not first
        win.settings_dialog.close()
    finally:
        theme.set_mode("light")
        win.deleteLater()


def test_no_chdir_and_rotating_log(data_dir, monkeypatch):
    import logging.handlers
    import main
    cwd = os.getcwd()
    root = logging.getLogger()
    saved = root.handlers[:]
    try:
        main.prepare_environment()
        assert os.getcwd() == cwd
        assert any(isinstance(h, logging.handlers.RotatingFileHandler) for h in root.handlers)
    finally:
        for h in root.handlers[:]:
            root.removeHandler(h)
            h.close()
        for h in saved:
            root.addHandler(h)
