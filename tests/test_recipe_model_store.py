"""Хранение рецептуры (recipe_model): шифрование по содержимому (C-22), position (C-04),
старый формат (C-17), удаление (C-18, корзина), понятные ошибки расчёта (U-06)."""
import os
from decimal import Decimal

import pytest
from sqlitedict import SqliteDict

import recipe_model
from common import paths, trash
from common.secrets import Secrets
from recipe_model import ReceptureDataModel, encryption_mode
from tests import fakes


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "data"))
    root = paths.user_data_dir()
    (root / "saves").mkdir(parents=True)
    monkeypatch.setattr(Secrets, "password", "пароль")
    monkeypatch.setattr(ReceptureDataModel, "load_component",
                        staticmethod(lambda category, name, mass: fakes.make(name, mass)))
    return root


def make_project(name, params=None, encrypted=None, enc_values=False):
    os.makedirs(paths.saves_path(name), exist_ok=True)
    params = params if params is not None else ["Блеск, у.е."]
    values = ["60" for _ in params]
    if enc_values:
        params = [Secrets().symmetric_encrypt(p.encode(), Secrets.password) for p in params]
        values = [Secrets().symmetric_encrypt(v.encode(), Secrets.password) for v in values]
    with SqliteDict(paths.project_params_path(name)) as d:
        d["params"] = params
        d["params_value"] = values
        if encrypted is not None:
            d["encrypted"] = encrypted
        d.commit()


def raw(project, iteration, name):
    with SqliteDict(paths.saves_path(project, iteration)) as d:
        return d[name]


def new_model(project, rows=(("TiO2", "20"), ("Алкид", "60"), ("Ксилол", "20")), name="Р1"):
    model = ReceptureDataModel(project, "И1", name)
    model.load_data()
    model.component_list = list(rows) + ["комментарий"]
    model.category_list = ["Pigments", "Films", "Solvents", ""][:len(rows)] + [""]
    model.notes = "заметка"
    return model


def test_plain_project_round_trip_keeps_position(data_dir):
    make_project("Примеры")
    model = new_model("Примеры")
    model.save()
    with SqliteDict(paths.saves_path("Примеры", "И1")) as d:
        record = d["Р1"]
        record[9]["position"] = 5
        d["Р1"] = record
        d.commit()
    assert all(isinstance(v, str) for v in raw("Примеры", "И1", "Р1")[0])

    loaded = ReceptureDataModel("Примеры", "И1", "Р1")
    loaded.load_data()
    assert loaded.component_list[:3] == [("TiO2", "20"), ("Алкид", "60"), ("Ксилол", "20")]
    assert loaded.list_comments[3] == "комментарий"
    assert loaded.notes == "заметка"
    loaded.save()
    assert raw("Примеры", "И1", "Р1")[9]["position"] == 5      # C-04


def test_encrypted_project_by_flag(data_dir):
    make_project("Мой проект", encrypted=True)
    new_model("Мой проект").save()
    record = raw("Мой проект", "И1", "Р1")
    assert all(isinstance(v, bytes) for v in record[0])
    assert record[9]["encrypted"] is True
    loaded = ReceptureDataModel("Мой проект", "И1", "Р1")
    loaded.load_data()
    assert loaded.component_list[0] == ("TiO2", "20")
    assert loaded.project_params == ["Блеск, у.е."]


def test_encryption_detected_by_content_not_name(data_dir):
    # Проект с зашифрованными params, но «служебным» именем — шифруется
    make_project("Примеры", enc_values=True)
    assert recipe_model.project_is_encrypted("Примеры") is True
    # Открытые params и обычное имя — не шифруется
    make_project("Мой проект")
    assert recipe_model.project_is_encrypted("Мой проект") is False
    # Пустые params — прежнее правило по имени
    assert encryption_mode({}, "Примеры") is False
    assert encryption_mode({}, "Новый") is True
    assert encryption_mode({"encrypted": False, "params": [b"x"]}, "Новый") is False


def test_renamed_project_still_readable_and_migrates_on_save(data_dir):
    """C-22: «Мой проект» (зашифрован) → «Примеры»: читается; после сохранения — в режиме params."""
    make_project("Мой проект", encrypted=True)
    new_model("Мой проект").save()
    os.rename(paths.saves_path("Мой проект"), paths.saves_path("Примеры"))
    with SqliteDict(paths.project_params_path("Примеры")) as d:
        d["encrypted"] = False
        d.commit()
    loaded = ReceptureDataModel("Примеры", "И1", "Р1")
    loaded.load_data()
    assert loaded.component_list[1] == ("Алкид", "60")
    loaded.save()
    record = raw("Примеры", "И1", "Р1")
    assert record[0][1] == "Алкид" and record[9]["encrypted"] is False

    # И обратно: открытый → зашифрованный проект
    os.rename(paths.saves_path("Примеры"), paths.saves_path("Другой"))
    with SqliteDict(paths.project_params_path("Другой")) as d:
        d["encrypted"] = True
        d.commit()
    loaded = ReceptureDataModel("Другой", "И1", "Р1")
    loaded.load_data()
    loaded.save()
    assert isinstance(raw("Другой", "И1", "Р1")[0][1], bytes)


def test_old_format_without_configs_keeps_component_b_rows(data_dir):
    """C-17: в файле без [9] строк Б больше, чем строк А."""
    make_project("Примеры")
    with SqliteDict(paths.saves_path("Примеры", "И1")) as d:
        d["Старая"] = [["TiO2"], ["10"], ["Блеск, у.е."], ["50"], ["заметки"], ["60"],
                       ["1"] * 12, ["Аминный", "Эпоксид", "Ксилол"], ["1", "2", "3"]]
        d.commit()
    model = ReceptureDataModel("Примеры", "И1", "Старая")
    model.load_data()
    assert len(model.list_comments_2) == 3
    assert model.flag_2k
    model.save()
    assert raw("Примеры", "И1", "Старая")[7] == ["Аминный", "Эпоксид", "Ксилол"]


def test_delete_unsaved_and_to_trash(data_dir):
    make_project("Примеры")
    unsaved = ReceptureDataModel("Примеры", "И1", "Новая")
    unsaved.load_data()
    unsaved.delete()                       # C-18: без KeyError
    assert unsaved.delete_to_trash() is None

    model = new_model("Примеры")
    model.save()
    item = model.delete_to_trash()
    with SqliteDict(paths.saves_path("Примеры", "И1")) as d:
        assert "Р1" not in d
    trash.restore(item)
    with SqliteDict(paths.saves_path("Примеры", "И1")) as d:
        assert "Р1" in d


def test_save_as_drops_position(data_dir):
    make_project("Примеры")
    model = new_model("Примеры")
    model.configs["position"] = 3
    model.save(save_as=("И2", "Копия"))
    assert "position" not in raw("Примеры", "И2", "Копия")[9]


def test_error_text_names_component_and_parameter(make_model):
    model = make_model([("TiO2", 20), ("Пигмент без данных", 5), ("Алкид", 75)], count=False)
    model.on_calc_error = None
    model.component_list.append(("Мрамор", "3"))
    model.category_list.append("")
    text = model.all_count()
    assert "«Пигмент без данных» — плотность" in text
    assert "density" in model.failed_properties
    assert model.problems["Пигмент без данных"][0] == "density"
    assert model.unresolved == ["Мрамор"] and "«Мрамор»" in text


def test_missing_params_and_price():
    pigment = fakes.make("TiO2", "10")
    assert recipe_model.missing_params(pigment) == []
    pigment.price_missing = True
    assert recipe_model.missing_params(pigment) == ["price"]
    film = fakes.make("Алкид", "10")
    film.density_dry = Decimal(0)
    assert recipe_model.missing_params(film) == ["density_dry"]
