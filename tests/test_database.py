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


def test_insert_data_adds_note(db, db_path):
    assert db.insert_data("Fillers", "code, name", ["F1", "Мел тест"])
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT note FROM Fillers WHERE name='Мел тест'").fetchone() == (" ",)
    with pytest.raises(ValueError):
        db.insert_data("Fillers", "code, name", ["F2", "Мел 2", "лишнее"])


def test_update_record_not_unique_raises(db, db_path):
    with sqlite3.connect(db_path) as conn:
        row_id = conn.execute("SELECT id FROM Solvents WHERE name='www'").fetchone()[0]
    with pytest.raises(ValueError):
        db.update_record("Solvents", "code=?, name=?", row_id, ["S001", "www"])
    db.update_record("Solvents", "code=?, name=?", row_id, ["qweq", "www2"])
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
    with pytest.raises(IndexError):
        db.default_data("Solvents", "name", "1 OR 1")  # это значение, а не SQL: записи нет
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
