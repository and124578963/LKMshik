"""Регрессии по итогам независимого ревью ветки redesign."""
import os
import shutil
from pathlib import Path

import pytest
from sqlitedict import SqliteDict

from common import paths, trash
from common.secrets import Secrets
from recipe_model import ReceptureDataModel
from windows.projects import store

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "data"))
    monkeypatch.setattr(Secrets, "password", "пароль")
    root = paths.user_data_dir()
    shutil.copytree(REPO / "saves", root / "saves")
    return root


def _new_project(name):
    os.makedirs(store.project_dir(name))
    store.save_project_params(store.ProjectInfo(name=name, encrypted=True))


def test_restore_after_project_rename_goes_to_new_name(data_dir):
    store.create_project(store.ProjectInfo(name="Бета"))
    store.create_iteration("Бета", "Итерация")
    with SqliteDict(paths.saves_path("Бета", "Итерация")) as db:
        db["Р"] = ["x"]
        db.commit()
    item = store.delete_recipe("Бета", "Итерация", "Р")
    store.rename_project("Бета", "Гамма")
    store.restore(item)
    assert "Бета" not in paths.list_projects()
    with SqliteDict(paths.saves_path("Гамма", "Итерация")) as db:
        assert "Р" in db


def test_relocate_only_touches_items_inside_folder(data_dir):
    store.create_project(store.ProjectInfo(name="А"))
    store.create_project(store.ProjectInfo(name="АБ"))
    store.create_iteration("А", "И")
    store.create_iteration("АБ", "И")
    store.delete_iteration("А", "И")
    store.delete_iteration("АБ", "И")
    assert trash.relocate(store.project_dir("А"), store.project_dir("В")) == 1
    paths_after = sorted(Path(i.original_path).parent.name for i in trash.list_items())
    assert paths_after == ["АБ", "В"]


def test_save_keeps_card_order_changed_while_window_open(data_dir):
    project, iteration = "Примеры", "Пример_итерации_1"
    names = store.list_recipes(project, iteration)
    model = ReceptureDataModel(project, iteration, names[0])
    model.load_data()
    reordered = names[1:] + names[:1]
    store.save_order(project, iteration, reordered)   # перетаскивание на экране проектов
    model.save()
    assert store.list_recipes(project, iteration) == reordered


def test_project_encryption_follows_value_types_not_case_of_name(data_dir):
    os.makedirs(store.project_dir("примеры-старые"))
    with SqliteDict(paths.project_params_path("примеры-старые")) as db:
        db["params"] = [store.encrypt_text("Вязкость")]
        db["params_value"] = [store.encrypt_text("60")]
        db.commit()
    assert store.load_project("примеры-старые").encrypted is True


def test_edit_old_project_with_now_forbidden_name(data_dir, qapp):
    from windows.projects.project_dialogs import ProjectDialog
    old = "Эмаль «серая»?"
    os.makedirs(os.path.join(paths.saves_dir(), old))
    dialog = ProjectDialog(project=old)
    assert dialog.validate() is None


def test_settings_locked_before_login(data_dir, qapp):
    from windows.app_settings import AppSettingsDialog
    dialog = AppSettingsDialog(page="data", locked=True)
    assert dialog.current_page() == "appearance"
    dialog.set_locked(False)
    dialog.show_page("data")
    assert dialog.current_page() == "data"
