"""Операции окна рецептуры без Qt: пересчёт масс (C-09), растворитель, имя файла (C-08), формат чисел (U-13),
списание со склада (C-03), экспорт в Word (C-07), проверки calc.tools (C-13), каталог компонентов (C-11/C-14)."""
import sqlite3
from decimal import Decimal as D

import pytest

from calc import tools
from component_loader import ComponentCatalog
from database import DB
from tests import fakes
from windows.recipe import ops, warehouse


# --- формат и пересчёт масс

def test_fmt_uses_comma_and_dash():
    assert ops.fmt(D("1234.5")) == "1234,50"
    assert ops.fmt(None) == "—"
    assert ops.fmt("2,5") == "2,50"
    assert ops.fmt_mass(D("19.4140")) == "19,414"
    assert ops.fmt_mass(D("5.000")) == "5"
    assert ops.fmt_mass(D("0")) == "0"


def test_parse_number():
    assert ops.parse_number("1,5") == D("1.5")
    assert ops.parse_number(" ") is None
    with pytest.raises(ValueError):
        ops.parse_number("≈5")
    with pytest.raises(ValueError):
        ops.parse_number(",")


def test_rescale_proportional_and_skips_empty():
    result = ops.rescale(["10", "", "30", "abc"], 200)
    assert result == [D(50), None, D(150), None]


def test_rescale_zero_sum_is_error():
    with pytest.raises(ValueError, match="равна 0"):
        ops.rescale(["0", "", "0"], 100)
    with pytest.raises(ValueError):
        ops.rescale(["1"], 0)


def test_add_solvent_proportional():
    rows = [("TiO2", "20", "Pigments"), ("Ксилол", "10", "Solvents"), None, ("Уайт-спирит", "30", "Solvents"),
            ("Алкид", "40", "Films")]
    result = ops.add_solvent(rows, 100)
    assert result[1] + result[3] == 40
    assert result[1] == 10 and result[3] == 30
    assert result[0] is None and result[2] is None


def test_add_solvent_empty_solvents_split_equally_and_errors():
    rows = [("TiO2", "20", "Pigments"), ("Ксилол", "", "Solvents"), ("Уайт-спирит", "", "Solvents")]
    assert ops.add_solvent(rows, 100)[1:] == [D(40), D(40)]
    with pytest.raises(ValueError, match="нет растворителей"):
        ops.add_solvent([("TiO2", "20", "Pigments")], 100)
    with pytest.raises(ValueError, match="больше"):
        ops.add_solvent(rows, 10)


@pytest.mark.parametrize("name, expected", [
    ("A/B", "A_B"), ("../../x", "_.._x"), ("Эмаль: белая", "Эмаль__белая"), ("", "Рецептура"),
])
def test_safe_filename(name, expected):
    result = ops.safe_filename(name)
    assert "/" not in result and "\\" not in result and ":" not in result
    assert result == expected


# --- склад

class TempDB(DB):
    def __init__(self, path):
        super().__init__()
        self.path = path

    def _db_path(self):
        return str(self.path)


@pytest.fixture
def stock_db(tmp_path):
    path = tmp_path / "r.db"
    conn = sqlite3.connect(path)
    for table in ("Solvents", "Pigments"):
        conn.execute(f"CREATE TABLE {table} (ID INTEGER PRIMARY KEY, Name TEXT, warehouse TEXT)")
    conn.execute("INSERT INTO Solvents (Name, warehouse) VALUES ('Ксилол', '100,5'), ('Ксилол_2', '7')")
    conn.execute("INSERT INTO Pigments (Name, warehouse) VALUES ('Диоксид титана (рутил)', '50'), "
                 "('Сажа', '≈5'), ('%', '1')")
    conn.commit()
    conn.close()
    return TempDB(path)


def stock(db, table, name):
    conn = sqlite3.connect(db.path)
    try:
        return conn.execute(f"SELECT warehouse FROM {table} WHERE Name=?", (name,)).fetchone()[0]
    finally:
        conn.close()


def test_write_off_case_insensitive_and_undo(stock_db):
    """C-03: регистр названия в рецептуре другой — списывается та же запись, что найдена."""
    lines = [("Pigments", "диоксид ТИТАНА (рутил)", "10"), ("Solvents", "Ксилол", "0,5"),
             ("Solvents", "КСИЛОЛ", "1")]
    plan = warehouse.plan_write_off(lines, stock_db)
    assert plan.ok and len(plan.changes) == 2
    undo = warehouse.apply(plan, stock_db)
    assert stock(stock_db, "Pigments", "Диоксид титана (рутил)") == "40,00"
    assert stock(stock_db, "Solvents", "Ксилол") == "99,00"
    assert stock(stock_db, "Solvents", "Ксилол_2") == "7"      # «_» — не шаблон (C-14)
    warehouse.undo(undo, stock_db)
    assert stock(stock_db, "Pigments", "Диоксид титана (рутил)") == "50"
    assert stock(stock_db, "Solvents", "Ксилол") == "100,5"


def test_write_off_errors_change_nothing(stock_db):
    plan = warehouse.plan_write_off([("Pigments", "Сажа", "1"), ("Pigments", "Нет такого", "1"),
                                     ("Solvents", "Ксилол", "500")], stock_db)
    assert not plan.ok
    assert any("Сажа" in e for e in plan.errors) and any("Нет такого" in e for e in plan.errors)
    assert plan.shortages and "Ксилол" in plan.shortages[0]
    with pytest.raises(ValueError):
        warehouse.apply(plan, stock_db)
    assert stock(stock_db, "Solvents", "Ксилол") == "100,5"


# --- каталог компонентов

def test_catalog_exact_case_insensitive_lookup():
    names = {"Solvents": ["Ксилол"], "Pigments": ["TiO2_A", "TiO2-A"], "Fillers": ["Мел", "ксилол"]}
    catalog = ComponentCatalog(loader=lambda category: names.get(category, []))
    assert catalog.lookup(" КСИЛОЛ ") == ("Solvents", "Ксилол")    # первая категория по порядку
    assert catalog.category("tio2_a") == "Pigments"
    assert catalog.category("TiO2%") == ""
    assert catalog.lookup("") is None
    assert catalog.by_category["Pigments"] == ["TiO2_A", "TiO2-A"]


# --- экспорт в Word

def test_word_export_does_not_mutate_model(make_model, tmp_path):
    from windows.recipe.word_export import build_docx, component_rows
    model = make_model([("TiO2", 20), ("Эпоксид", 70)], rows_2=[("Аминный", 10)])
    model.component_list.append("комментарий")
    model.category_list.append("")
    before = list(model.component_list)
    rows = component_rows(model, code_lookup=lambda category, name: "КОД-" + name if name == "TiO2" else None)
    assert rows[0] == ("КОД-TiO2", "20") and ("комментарий", "") in rows and rows[-1] == ("Аминный", "10")
    assert model.component_list == before                       # C-07
    model.experiment_list = [("Блеск", "60", "55", 1)]
    path = build_docx(model, str(tmp_path / "out.docx"))
    import docx
    document = docx.Document(path)
    assert document.tables[1].cell(1, 0).text == "TiO2"
    assert model.component_list == before


def test_word_export_empty_recipe(make_model, tmp_path):
    """C-08: пустая рецептура не падает (раньше UnboundLocalError)."""
    from windows.recipe.word_export import build_docx
    model = make_model([], count=False)
    model.component_list = []
    model.category_list = []
    build_docx(model, str(tmp_path / "empty.docx"))


# --- calc.tools: понятные ошибки вместо деления на 0 (C-13)

def test_combined_recipe_equal_filler_oil_absorption_is_value_error():
    components = fakes.recipe(("TiO2", 20), ("Мел", 10), ("Мел", 10), ("Алкид", 60))
    with pytest.raises(ValueError, match="одинаковая маслоёмкость"):
        tools.combined_recipe(components, D(40), D(60), D(120), D("0.5"), D(20))


def test_curve_recipe_without_binders_is_value_error():
    with pytest.raises(ValueError, match="плёнкообразователей"):
        tools.curve_recipe(fakes.recipe(("TiO2", 20), ("Ксилол", 80)), D(20), D(20), D("0.5"), D(20))


def test_curve_recipe_without_pigments_is_value_error():
    with pytest.raises(ValueError, match="пигментов"):
        tools.curve_recipe(fakes.recipe(("Алкид", 60), ("Ксилол", 40)), D(36), D(20), D("0.5"), D(20))


def test_combined_recipe_pigments_without_oil_is_value_error():
    with pytest.raises(ValueError, match="маслоёмкость"):
        tools.combined_recipe(fakes.recipe(("Пигмент без данных", 5), ("Алкид", 60)), D(40), D(60), D(120),
                              D("0.5"), D(20))
