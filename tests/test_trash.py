"""Корзина common/trash.py: перенос, восстановление, коллизии имён, ключи SqliteDict, очистка."""
import datetime as dt
import json
import unicodedata

import pytest
from sqlitedict import SqliteDict

from common import paths, trash


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "data"))
    root = paths.user_data_dir()
    (root / "saves").mkdir(parents=True)
    return root


def make_iteration(project, iteration, recipes):
    path = paths.saves_path(project, iteration)
    import os
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with SqliteDict(path) as db:
        for k, v in recipes.items():
            db[k] = v
        db.commit()
    return path


def test_project_folder_round_trip(data_dir):
    it = make_iteration("Эмали", "Итерация 1", {"Рецептура": [1, 2]})
    (data_dir / "saves" / "Эмали" / "params").write_text("x")
    item = trash.move_to_trash(paths.saves_path("Эмали"), trash.KIND_PROJECT, "Эмали")

    assert not (data_dir / "saves" / "Эмали").exists()
    assert item.is_dir and item.kind == "project"
    assert [i.id for i in trash.list_items()] == [item.id]
    assert trash.item_path(item).joinpath("params").read_text() == "x"

    restored = trash.restore(item)
    assert restored.original_path == item.original_path
    with SqliteDict(it) as db:
        assert db["Рецептура"] == [1, 2]
    assert trash.list_items() == []
    assert paths.list_projects() == ["Эмали"]  # папка trash не видна как проект


def test_iteration_file_with_sidecars(data_dir):
    it = make_iteration("П", "Итерация 1.2", {"a": 1})
    open(it + "-wal", "w").close()
    item = trash.move_to_trash(it, trash.KIND_ITERATION)
    assert item.sidecars == ["-wal"] and not item.is_dir
    import os
    assert not os.path.exists(it) and not os.path.exists(it + "-wal")
    assert paths.list_iterations("П") == []
    trash.restore(item.id)  # можно передать id
    assert os.path.exists(it) and os.path.exists(it + "-wal")


def test_restore_name_collision(data_dir):
    it = make_iteration("П", "Итерация 1.2", {"old": 1})
    first = trash.move_to_trash(it, trash.KIND_ITERATION)
    make_iteration("П", "Итерация 1.2", {"new": 2})
    second = trash.move_to_trash(it, trash.KIND_ITERATION)
    make_iteration("П", "Итерация 1.2", {"newest": 3})

    r1 = trash.restore(first)
    r2 = trash.restore(second)
    assert r1.original_path.endswith("Итерация 1.2 (восстановлено)")
    assert r2.original_path.endswith("Итерация 1.2 (восстановлено 2)")
    with SqliteDict(it) as db:
        assert list(db.keys()) == ["newest"]
    with SqliteDict(r1.original_path) as db:
        assert list(db.keys()) == ["old"]
    assert sorted(paths.list_iterations("П")) == sorted(
        ["Итерация 1.2", "Итерация 1.2 (восстановлено)", "Итерация 1.2 (восстановлено 2)"])


def test_restore_into_deleted_project(data_dir):
    it = make_iteration("П", "И", {"a": 1})
    item = trash.move_to_trash(it, trash.KIND_ITERATION)
    import shutil
    shutil.rmtree(paths.saves_path("П"))
    trash.restore(item)
    with SqliteDict(it) as db:
        assert db["a"] == 1


def test_delete_key_and_undo(data_dir):
    it = make_iteration("П", "И", {"Рецептура": {"mass": "1,5"}, "Другая": 2})
    item = trash.delete_key(it, "Рецептура", label="П / И / Рецептура")
    assert item.is_key and item.kind == trash.KIND_RECIPE and item.name == "Рецептура"
    with SqliteDict(it) as db:
        assert "Рецептура" not in db and db["Другая"] == 2

    restored = trash.restore(item)
    assert restored.key == "Рецептура"
    with SqliteDict(it) as db:
        assert db["Рецептура"] == {"mass": "1,5"}


def test_delete_key_collision_and_nfd(data_dir):
    nfd = unicodedata.normalize("NFD", "Рецептура й")
    it = make_iteration("П", "И", {nfd: 1})
    item = trash.delete_key(it, "Рецептура й")  # NFC-запрос находит NFD-ключ
    assert item.key == nfd
    with SqliteDict(it) as db:
        db[nfd] = 2
        db.commit()
    restored = trash.restore(item)
    assert restored.key == nfd + " (восстановлено)"
    with SqliteDict(it) as db:
        assert db[nfd] == 2 and db[restored.key] == 1


def test_delete_key_missing(data_dir):
    it = make_iteration("П", "И", {"a": 1})
    with pytest.raises(KeyError):
        trash.delete_key(it, "нет такого")
    assert trash.list_items() == []


def test_errors(data_dir):
    with pytest.raises(FileNotFoundError):
        trash.move_to_trash(data_dir / "нет")
    trash.trash_dir().mkdir()
    with pytest.raises(trash.TrashError):
        trash.move_to_trash(trash.trash_dir())
    with pytest.raises(trash.TrashError):
        trash.restore("нет-такого-id")


def test_labels_nfc_and_order(data_dir):
    a = data_dir / "a.txt"
    a.write_text("a")
    b = data_dir / "b.txt"
    b.write_text("b")
    ia = trash.move_to_trash(a, label=unicodedata.normalize("NFD", "й"))
    ib = trash.move_to_trash(b, kind=trash.KIND_COMPONENT)
    assert ia.label == "й"
    assert [i.id for i in trash.list_items()][0] in (ia.id, ib.id)
    assert [i.id for i in trash.list_items(kind=trash.KIND_COMPONENT)] == [ib.id]


def test_index_rebuilt_when_corrupt(data_dir):
    f = data_dir / "f.txt"
    f.write_text("1")
    item = trash.move_to_trash(f)
    (trash.trash_dir() / trash.INDEX_NAME).write_text("{не json")
    assert [i.id for i in trash.list_items()] == [item.id]
    index = json.loads((trash.trash_dir() / trash.INDEX_NAME).read_text(encoding="utf-8"))
    assert index["items"][0]["id"] == item.id


def test_purge(data_dir):
    old_f = data_dir / "old.txt"
    old_f.write_text("1")
    new_f = data_dir / "new.txt"
    new_f.write_text("2")
    old = trash.move_to_trash(old_f)
    new = trash.move_to_trash(new_f)
    # Состарить элемент: дату правим в item.json и индексе
    past = (dt.datetime.now().astimezone() - dt.timedelta(days=40)).isoformat(timespec="seconds")
    meta = trash.trash_dir() / old.id / trash.ITEM_META
    data = json.loads(meta.read_text(encoding="utf-8"))
    data["deleted_at"] = past
    meta.write_text(json.dumps(data), encoding="utf-8")
    (trash.trash_dir() / trash.INDEX_NAME).unlink()

    assert trash.purge(30) == 1
    assert [i.id for i in trash.list_items()] == [new.id]
    assert not (trash.trash_dir() / old.id).exists()
    assert trash.purge(0) == 1
    assert trash.list_items() == []


def test_delete_permanently(data_dir):
    f = data_dir / "x"
    f.write_text("1")
    item = trash.move_to_trash(f)
    trash.delete_permanently(item)
    assert trash.list_items() == []
    assert not (trash.trash_dir() / item.id).exists()
