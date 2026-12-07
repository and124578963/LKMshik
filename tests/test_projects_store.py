"""windows/projects/store.py: имена (C-27), параметры и переименование (C-22, C-25), порядок (C-23),
корзина с отменой (U-05), поиск (C-28)."""
import os
import shutil
import unicodedata
from pathlib import Path

import pytest
from sqlitedict import SqliteDict

from common import paths, trash
from common.secrets import Secrets
from windows.projects import store

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "data"))
    monkeypatch.setattr(Secrets, "password", "пароль")
    root = paths.user_data_dir()
    shutil.copytree(REPO / "saves", root / "saves")
    return root


# --------------------------------------------------------------------------- имена

@pytest.mark.parametrize("name", ["", "   ", "a/b", "a\\b", "x:y", "что?", "a*b", 'a"b', "a<b", "a>b", "a|b",
                                  "..", "../x", "a..b", ".скрытый", "точка.", "CON", "nul.txt", "x-journal",
                                  "a" * 101, "таб\tуляция"])
def test_invalid_project_names(name):
    assert store.name_error(name) is not None
    with pytest.raises(store.InvalidName):
        store.check_name(name)


@pytest.mark.parametrize("name", ["Эмаль ПФ-115 серая", "Грунт ГФ-021 (v2)", "Итерация 1.2", "a" * 100])
def test_valid_names(name):
    assert store.name_error(name) is None
    assert store.check_name(f"  {name} ") == name


def test_name_nfc_and_duplicates_case_insensitive():
    nfd = unicodedata.normalize("NFD", "Йод")
    assert store.check_name(nfd) == unicodedata.normalize("NFC", "Йод")
    assert "уже есть" in store.name_error("эмаль", existing=["Эмаль"])
    assert store.name_error("Эмаль", existing=["Эмаль"], current="Эмаль") is None  # своё имя не занято


def test_reserved_and_service_names():
    assert "зарезервировано" in store.name_error("Примеры")
    assert "зарезервировано" in store.name_error("тарировочные_кривые")
    assert "params" in store.name_error("params", store.KIND_ITERATION)
    assert store.name_error("params", store.KIND_RECIPE) is None
    assert store.name_error("Примеры", store.KIND_ITERATION) is None


def test_child_path_never_escapes_saves(data_dir):
    for bad in ("", ".", "..", "../x", "a/b"):
        with pytest.raises(store.InvalidName):
            store.project_dir(bad)
    assert store.project_dir("Примеры") == paths.saves_path("Примеры")


def test_display_name():
    assert store.display_name("Пример_итерации_1") == "Пример итерации 1"


# --------------------------------------------------------------------------- проекты

def test_create_project_encrypted_and_load(data_dir):
    info = store.create_project(store.ProjectInfo(" Эмаль ", ["Блеск, у.е."], ["50"], "описание", "#ff112233"))
    assert info.name == "Эмаль" and info.encrypted
    with SqliteDict(paths.project_params_path("Эмаль")) as db:
        assert isinstance(db["params"][0], bytes) and db[store.ENCRYPTED_KEY] is True
    loaded = store.load_project("Эмаль")
    assert loaded.params == ["Блеск, у.е."] and loaded.values == ["50"]
    assert loaded.description == "описание" and loaded.color == "#ff112233"
    with pytest.raises(store.InvalidName):
        store.create_project(store.ProjectInfo("эмаль"))
    with pytest.raises(store.InvalidName):
        store.create_project(store.ProjectInfo("../вне"))
    assert not (data_dir / "вне").exists()


def test_examples_are_plain_text(data_dir):
    info = store.load_project("Примеры")
    assert not info.encrypted and info.params[0] == "Стоимость, руб/кг"
    assert info.requirements()[0] == ("Стоимость, руб/кг", "250")


def test_missing_params_is_empty(data_dir):
    os.makedirs(paths.saves_path("Без параметров"))
    info = store.load_project("Без параметров")
    assert info.params == [] and info.description == ""


def test_rename_keeps_iterations_and_encryption(data_dir):
    store.create_project(store.ProjectInfo("Старое", ["Блеск"], ["1"]))
    store.create_iteration("Старое", "Итерация 1")
    with SqliteDict(paths.saves_path("Старое", "Итерация 1")) as db:
        db["Рецептура"] = ["данные"]
        db.commit()
    assert store.rename_project("Старое", "Новое") == "Новое"
    assert "Старое" not in paths.list_projects()
    with SqliteDict(paths.saves_path("Новое", "Итерация 1")) as db:
        assert db["Рецептура"] == ["данные"]
    info = store.load_project("Новое")
    assert info.encrypted and info.params == ["Блеск"]


def test_rename_case_only(data_dir):
    store.create_project(store.ProjectInfo("эмаль"))
    assert store.rename_project("эмаль", "Эмаль") == "Эмаль"
    assert "Эмаль" in paths.list_projects()


def test_rename_reserved_refused(data_dir):
    """C-22: из «Примеры» и в «Примеры» — нельзя, иначе рецептуры станут нечитаемыми."""
    store.create_project(store.ProjectInfo("Мой"))
    with pytest.raises(store.InvalidName):
        store.rename_project("Примеры", "Мои примеры")
    shutil.move(paths.saves_path("Примеры"), str(data_dir / "Примеры.bak"))
    with pytest.raises(store.InvalidName):
        store.rename_project("Мой", "Примеры")
    with pytest.raises(store.InvalidName):
        store.rename_project("Мой", "a/b")


def test_update_project_rename_and_params(data_dir):
    store.create_project(store.ProjectInfo("П1", ["a"], ["1"]))
    info = store.ProjectInfo("П2", ["b"], ["2"], "новое описание")
    result = store.update_project(info, old_name="П1")
    assert result.name == "П2"
    loaded = store.load_project("П2")
    assert loaded.params == ["b"] and loaded.description == "новое описание" and loaded.encrypted


# --------------------------------------------------------------------------- итерации, порядок

def test_create_iteration_validates(data_dir):
    assert store.create_iteration("Примеры", " Новая ") == "Новая"
    for bad in ("params", "Новая", "x/y", ""):
        with pytest.raises(store.InvalidName):
            store.create_iteration("Примеры", bad)


def test_order_round_trip_and_old_format(data_dir):
    project, it = "Примеры", "Пример_комб_расчета"
    with SqliteDict(paths.saves_path(project, it)) as db:  # рецептура старого формата (9 элементов)
        value = db["test"]
        db["test"] = value[:9]
        db.commit()
    names = store.list_recipes(project, it)
    new_order = store.move_in_order(names, "test", 0)
    store.save_order(project, it, new_order)  # C-23: не падает на 9 элементах
    assert store.list_recipes(project, it) == new_order
    with SqliteDict(paths.saves_path(project, it)) as db:
        assert db["test"][9] == {"position": 0}


def test_move_in_order():
    assert store.move_in_order(["a", "b", "c"], "a", 2) == ["b", "c", "a"]
    assert store.move_in_order(["a", "b", "c"], "c", -5) == ["c", "a", "b"]
    assert store.move_in_order(["a"], "x", 0) == ["a"]


# --------------------------------------------------------------------------- корзина и отмена (U-05)

def test_delete_recipe_and_undo(data_dir):
    before = store.list_recipes("Примеры", "Пример_итерации_1")
    item = store.delete_recipe("Примеры", "Пример_итерации_1", "База")
    assert "База" not in store.list_recipes("Примеры", "Пример_итерации_1")
    assert [i.id for i in trash.list_items(trash.KIND_RECIPE)] == [item.id]
    store.restore(item)
    assert sorted(store.list_recipes("Примеры", "Пример_итерации_1")) == sorted(before)


def test_delete_iteration_and_project_go_to_trash(data_dir):
    item = store.delete_iteration("Примеры", "Пример_комб_расчета")
    assert "Пример_комб_расчета" not in paths.list_iterations("Примеры")
    store.restore(item)
    assert "Пример_комб_расчета" in paths.list_iterations("Примеры")

    item = store.delete_project("Примеры")
    assert "Примеры" not in paths.list_projects()
    assert trash.item_path(item).joinpath("params").exists()
    store.restore(item)
    assert "Примеры" in paths.list_projects()


def test_delete_refuses_bad_paths(data_dir):
    with pytest.raises(store.InvalidName):
        store.delete_project("")  # раньше rmtree(saves/) удалил бы все проекты
    with pytest.raises(store.InvalidName):
        store.delete_project("..")
    with pytest.raises(store.InvalidName):
        store.delete_iteration("Примеры", "params")
    assert set(paths.list_projects()) == {"Примеры", "Тарировочные_кривые"}


# --------------------------------------------------------------------------- сводка и поиск

def test_format_number_and_mass():
    assert store.format_number("271.66") == "271,66"
    assert store.format_number("Серый") == "Серый"
    assert store.format_number("") == ""
    from decimal import Decimal
    assert store.normalize_mass(Decimal("61.98")) == "61,98"
    assert store.normalize_mass(Decimal("100.00")) == "100"


def test_summary_statuses(data_dir):
    summary = store.load_summary("Примеры", "Пример_итерации_1", "test")
    assert summary.error is None
    assert summary.components[0] == ("О-Ксилол", "20,29")
    assert summary.count(store.STATUS_BAD) == 3 and summary.count(store.STATUS_OK) == 5
    broken = store.load_summary("Примеры", "Пример_итерации_1", "нет такой")
    assert broken.components == []


def test_summary_error_does_not_raise(data_dir):
    class Broken:
        def __init__(self, *a):
            pass

        def load_data(self):
            raise TypeError("повреждено")

    summary = store.load_summary("П", "И", "Р", model_factory=Broken)
    assert summary.error == "повреждено"


def test_search_by_component_and_name(data_dir):
    hits = store.search("УГЛЕРОД")
    keys = {(h.project, h.iteration, h.recipe) for h in hits}
    assert ("Примеры", "Пример_итерации_1", "Рецептура_1") in keys
    assert ("Примеры", "Пример_итерации_1", "Рецептура_3") not in keys
    assert all(isinstance(h, store.SearchHit) for h in hits)
    by_name = store.search("рецептура_3")
    assert [(h.recipe, h.matched) for h in by_name] == [("Рецептура_3", "Рецептура_3")]
    assert store.search("ё") == [] and store.search(" ") == []  # C-28: короткий запрос — ничего


def test_search_no_concatenation_collisions(data_dir):
    """C-28: проект «A» + итерация «BC» не совпадает с проектом «AB» + итерацией «C»."""
    for project, it in (("A", "BC"), ("AB", "C")):
        store.create_project(store.ProjectInfo(project))
        store.create_iteration(project, it)
    calls = []

    def loader(project, iteration, name):
        calls.append((project, iteration, name))
        return store.RecipeSummary(project, iteration, name, components=[("Мел", "1")])

    with SqliteDict(paths.saves_path("A", "BC")) as db:
        db["R"] = ["x"]
        db.commit()
    hits = store.search("мел", projects=["A", "AB"], summary_loader=loader)
    assert [(h.project, h.iteration, h.recipe) for h in hits] == [("A", "BC", "R")]


def test_search_skips_broken_recipe(data_dir):
    def loader(project, iteration, name):
        if name == "База":
            return store.RecipeSummary(project, iteration, name, error="битая")
        return store.load_summary(project, iteration, name)

    hits = store.search("ксилол", summary_loader=loader)
    assert hits and all(h.recipe != "База" for h in hits)
