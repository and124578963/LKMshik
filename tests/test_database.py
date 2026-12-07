"""database.DB на временной копии reactives.db: запросы, защита от SQL-инъекций, закрытие соединений."""
import shutil
import sqlite3
import urllib.request
from pathlib import Path
from unittest.mock import patch

import pytest

import database
from common import paths
from database import DB

REPO_DB = Path(__file__).resolve().parent.parent / "reactives.db"


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "data"))
    target = paths.user_data_dir() / paths.DATABASE_NAME
    target.parent.mkdir(parents=True)
    shutil.copy(REPO_DB, target)
    return target


@pytest.fixture
def db(db_path):
    return DB()


def count(db_path, table, where="1", args=()):
    with sqlite3.connect(db_path) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", args).fetchone()[0]


def test_load_and_search(db):
    names = [r[0] for r in db.load_reactives("Solvents", "name")]
    assert "О-Ксилол" in names
    assert "О-Ксилол" in db.search("ксилол")
    assert db.check_group_reactives("solvents", "о-ксилол") == [["О-Ксилол"]]  # регистр таблицы не важен
    info = db.get_info_reactive("Solvents", "О-Ксилол", "code, price, valuta")
    assert info[0][0] == "S001"


def test_search_records_where_forms(db):
    # формы условий, которые строят окна приложения
    assert db.search_records("email, site, manager, phone", "Producer", ("ЛКМщик (Примеры)",),
                             "provider = ?")[0][2] == "Первушин Андрей Александрович"
    request = "lower(code) like ? or lower(name) like ?"
    rows = db.search_records("code, name", "Solvents", ["%s001%", "%s001%"], request)
    assert rows == [["S001", "О-Ксилол"]]


@pytest.mark.parametrize("columns, table, where", [
    ("name FROM Solvents; DROP TABLE Solvents; --", "Solvents", "name = ?"),
    ("name", "Solvents; DROP TABLE Solvents", "name = ?"),
    ("name", "sqlite_master", "name = ?"),
    ("name", "Solvents", "name = ? OR 1=1"),
    ("name", "Solvents", "name = 'x'"),
    ("name", "Solvents", "name = ?; DELETE FROM Solvents"),
    ("name", "Solvents", "name = ? --"),
    ("name", "Solvents", "(name = ?"),
    ("nosuchcolumn", "Solvents", "name = ?"),
])
def test_injection_rejected(db, db_path, columns, table, where):
    before = count(db_path, "Solvents")
    with pytest.raises(ValueError):
        db.search_records(columns, table, ("x",), where)
    assert count(db_path, "Solvents") == before


def test_injection_in_values_is_data(db, db_path):
    evil = "x'); DROP TABLE Solvents; --"
    assert db.search(evil) == []
    assert db.check_group_reactives("Solvents", evil) == []
    assert count(db_path, "Solvents") > 0


def test_insert_update_delete(db, db_path):
    assert db.new_insert_data("Solvents", "code, name, price", ["T1", "Тест", "1,0"])
    assert not db.new_insert_data("Solvents", "code, name, price", ["t1", "Другое", "1,0"])  # шифр занят
    assert count(db_path, "Solvents", "name = ?", ("Тест",)) == 1

    assert db.new_update_record("Solvents", "code = ?, name = ?, price = ?", "Тест", ["T1", "Тест 2", "2,0"])
    assert db.get_info_reactive("Solvents", "Тест 2", "price") == [["2,0"]]
    assert not db.new_update_record("Solvents", "code = ?, name = ?", "Тест 2", ["S001", "Тест 2"])

    db.update_warehouse("Solvents", "Тест 2", "5")
    assert db.get_info_reactive("Solvents", "Тест 2", "warehouse") == [["5"]]

    with pytest.raises(ValueError):
        db.new_update_record("Solvents", "code = ?, name = ?, price = (SELECT 1)", "Тест 2", ["A", "B", "C"])

    db.delete_records("Solvents", "Тест 2")
    assert count(db_path, "Solvents", "name = ?", ("Тест 2",)) == 0


def test_import_rows_is_one_transaction(db, db_path):
    before = count(db_path, "Fillers")
    skipped = db.import_rows("Fillers", "code, name", [["F1", "Мел тест"], ["F1", "Дубль шифра"], ["F2", "Мел 2"]])
    assert skipped == [1]
    assert count(db_path, "Fillers") == before + 2
    # ошибка в середине откатывает весь импорт
    with pytest.raises(ValueError):
        db.import_rows("Fillers", "code, name", [["F3", "Мел 3"], ["F4", "Мел 4", "лишнее"]])
    assert count(db_path, "Fillers", "name = ?", ("Мел 3",)) == 0


def test_update_warehouses_all_or_nothing(db, db_path):
    db.update_warehouses([("Solvents", "о-ксилол", "7")])  # регистр не важен (C-03)
    assert db.get_info_reactive("Solvents", "О-Ксилол", "warehouse") == [["7"]]
    with pytest.raises(LookupError):
        db.update_warehouses([("Solvents", "О-Ксилол", "1"), ("Solvents", "Нет такого", "1")])
    assert db.get_info_reactive("Solvents", "О-Ксилол", "warehouse") == [["7"]]


def test_insert_data_glob_one_transaction(db, db_path, tmp_path):
    glob = Path(paths.global_database_path())
    with sqlite3.connect(glob) as conn:
        conn.execute("CREATE TABLE Solvents (name TEXT, provider TEXT, note TEXT)")
        conn.execute("CREATE TABLE Producer (provider TEXT, manager TEXT, phone TEXT, site TEXT, email TEXT,"
                     " note TEXT)")
        conn.execute("INSERT INTO Solvents VALUES ('Глоб', 'Новый пост', 'заметка'), ('О-Ксилол', 'Новый пост', '')")
        conn.execute("INSERT INTO Producer VALUES ('Новый пост', 'М', '', '', '', '')")
    producers = count(db_path, "Producer")
    # название занято → ни компонента, ни поставщика
    assert db.insert_data_glob("Solvents", "code, name", "О-Ксилол", ["G2", "О-Ксилол"]) is False
    assert count(db_path, "Producer") == producers
    assert db.insert_data_glob("Solvents", "code, name", "Глоб", ["G1", "Глоб"]) is True
    assert count(db_path, "Producer") == producers + 1
    assert db.get_info_reactive("Solvents", "Глоб", "note") == [["заметка"]]


def test_migration_fixes_typos_once(db_path):
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA user_version = 0")
        conn.execute("UPDATE Solvents SET type = 'Ароматическй' WHERE name = 'О-Ксилол'")
    DB().load_reactives("Solvents", "name")
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == database.SCHEMA_VERSION
        assert conn.execute("SELECT type FROM Solvents WHERE name = 'О-Ксилол'").fetchone() == ("Ароматический",)


def test_update_record_not_unique(db, db_path):
    assert not db.new_update_record("Solvents", "code=?, name=?", "www", ["S001", "www"])
    assert db.new_update_record("Solvents", "code=?, name=?", "www", ["qweq", "www2"])
    assert count(db_path, "Solvents", "name = ?", ("www2",)) == 1


def test_connections_closed_and_errors_propagate(db, monkeypatch):
    opened = []
    real_connect = db._connect

    def tracking(*a, **kw):
        conn = real_connect(*a, **kw)
        opened.append(conn)
        return conn

    monkeypatch.setattr(db, "_connect", tracking)
    db.load_reactives("Solvents", "name")
    with pytest.raises(ValueError):
        db.load_reactives("Solvents", "nope")
    with pytest.raises(LookupError):
        db.new_update_record("Solvents", "name = ?", "1 OR 1", ["x"])  # это значение, а не SQL: записи нет
    for conn in opened:
        with pytest.raises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")  # соединение закрыто


def test_missing_database_is_not_created(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "empty"))
    (tmp_path / "empty").mkdir()
    with pytest.raises(sqlite3.OperationalError):
        DB().load_reactives("Solvents", "name")
    assert not (tmp_path / "empty" / paths.DATABASE_NAME).exists()


def _make_global_export(path):
    conn = sqlite3.connect(path)
    for t in database._GLOBAL_OLD_TABLES:
        if t == "reactives_producer":
            conn.execute(f"CREATE TABLE {t} (id INTEGER, provider TEXT, active INTEGER)")
        else:
            conn.execute(f"CREATE TABLE {t} (id INTEGER, name TEXT, provider_id INTEGER)")
    conn.execute("INSERT INTO reactives_producer VALUES (1, 'Пост', 1), (2, 'Старый', 0)")
    conn.execute("INSERT INTO reactives_solvents VALUES (10, 'Глоб', 1)")
    conn.commit()
    conn.close()


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def read(self, n=-1):
        chunk, self.data = (self.data, b"") if n < 0 else (self.data[:n], self.data[n:])
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_update_reactives_base_mocked(db_path, tmp_path):
    export = tmp_path / "export.db"
    _make_global_export(export)
    calls = []

    def fake_urlopen(url, timeout=None):
        calls.append((url, timeout))
        if url.startswith("https://"):
            raise OSError("TLS недоступен")
        return FakeResponse(export.read_bytes())

    with patch.object(urllib.request, "urlopen", fake_urlopen):
        DB(global_check=True).update_reactives_base()
    assert [c[0].split(":")[0] for c in calls] == ["https", "http"]
    assert all(c[1] for c in calls)  # тайм-аут задан
    rows = DB(global_check=True).search_records("name, provider", "Solvents", ("Глоб",), "name = ?")
    assert rows == [("Глоб", "Пост")]
    assert DB(global_check=True).load_reactives("Producer", "provider") == [("Пост",)]


def test_update_reactives_base_rejects_garbage(db_path):
    target = Path(paths.global_database_path())
    target.write_bytes(b"old")
    with patch.object(urllib.request, "urlopen", lambda url, timeout=None: FakeResponse(b"<html>")):
        with pytest.raises(ConnectionError):
            DB(global_check=True).update_reactives_base()
    assert target.read_bytes() == b"old"  # текущая база не тронута
    assert [p.name for p in target.parent.iterdir() if p.name.endswith(".part")] == []


def test_update_reactives_base_never_touches_own_db(db_path, tmp_path):
    """C-47: преобразование идёт в скачанном файле, а не в базе, к которой подключён DB()."""
    export = tmp_path / "export.db"
    _make_global_export(export)
    DB().load_reactives("Solvents", "name")  # миграция своей базы уже выполнена
    before = db_path.read_bytes()
    with patch.object(urllib.request, "urlopen", lambda url, timeout=None: FakeResponse(export.read_bytes())):
        DB().update_reactives_base()
    assert db_path.read_bytes() == before
    assert DB(global_check=True).load_reactives("Solvents", "provider") == [("Пост",)]
