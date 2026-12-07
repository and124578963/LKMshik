"""«Моя лаборатория» и карточка компонента (offscreen, временная копия reactives.db и saves/)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shutil
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6 import QtWidgets
from PySide6.QtCore import Qt

from common import dialogs, paths

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    target = tmp_path / "data"
    target.mkdir()
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(target))
    shutil.copy(ROOT / "reactives.db", paths.user_data_dir() / paths.DATABASE_NAME)
    shutil.copytree(ROOT / "saves", target / "saves")
    return target


@pytest.fixture
def db_file(data_dir):
    return paths.user_data_dir() / paths.DATABASE_NAME


class Responder:
    def __init__(self, **answers):
        self.answers = {"confirm": True, "ask_save": "discard", "ask_text": None, **answers}
        self.calls = []

    def __call__(self, kind, text, box):
        self.calls.append((kind, text, box))
        answer = self.answers.get(kind)
        return answer(text) if callable(answer) else answer

    def kinds(self):
        return [c[0] for c in self.calls]


@pytest.fixture
def responder():
    rec = Responder()
    previous = dialogs.set_test_responder(rec)
    yield rec
    dialogs.set_test_responder(previous)


@pytest.fixture
def window(app, data_dir, responder):
    from newReactives import MyComponentsUi
    w = MyComponentsUi()
    w.resize(1280, 640)
    w.show()
    app.processEvents()
    yield w
    for card in list(w.dialogs):
        try:
            card._mark_saved()
        except (AttributeError, RuntimeError):
            pass
    w.close()
    w.deleteLater()
    app.processEvents()


def rows(db_file, sql, args=()):
    with sqlite3.connect(db_file) as conn:
        return conn.execute(sql, args).fetchall()


def names(db_file, table):
    return sorted(r[0] for r in rows(db_file, f"SELECT name FROM {table}"))


def displayed_names(w):
    proxy = w.proxyModel
    col = w.model.name_index
    return [proxy.index(r, col).data() for r in range(proxy.rowCount())]


# --------------------------------------------------------------------------- совместимость

def test_compat_imports(app):
    import component_card
    import newReactives
    for name in ("MyComponentsUi", "DarkBtn_Ui", "InfoWindow", "SettingsWindow", "choose_database_file",
                 "CustomTable", "CastomInput"):
        assert hasattr(newReactives, name)
    for name in ("ComponentCard", "EditComponentCard", "CustomEntry", "CustomCombobox"):
        assert hasattr(component_card, name)


def test_dark_button_variants(app):
    from newReactives import DarkBtn_Ui
    parent = QtWidgets.QWidget()
    assert DarkBtn_Ui(parent, "add").property("variant") == "primary"
    assert DarkBtn_Ui(parent, "del").property("variant") == "danger"
    assert DarkBtn_Ui(parent, "warehouse").text() == "Моя лаборатория"
    assert not DarkBtn_Ui(parent, "calc").styleSheet()


# --------------------------------------------------------------------------- store

def test_delete_and_restore_by_id(data_dir, db_file):
    from windows.lab import store
    before = rows(db_file, "SELECT * FROM Pigments ORDER BY ID")
    loaded = store.load_rows("Pigments")
    target = next(r for r in loaded if r.values[1] == "Диоксид титана (рутил)")
    snapshot = store.delete_rows("Pigments", [target.id])
    assert len(snapshot) == 1
    assert "Диоксид титана (рутил)" not in names(db_file, "Pigments")
    assert store.restore_rows(snapshot) == [target.id]
    assert rows(db_file, "SELECT * FROM Pigments ORDER BY ID") == before


def test_producer_deleted_by_id_not_by_manager(data_dir, db_file):
    """C-32: поставщики с одинаковым (пустым) менеджером удаляются по одному."""
    from windows.lab import store
    with sqlite3.connect(db_file) as conn:
        conn.execute("INSERT INTO Producer (provider, manager) VALUES ('A1', '')")
        conn.execute("INSERT INTO Producer (provider, manager) VALUES ('B1', '')")
    a1 = next(r.id for r in store.load_rows("Producer") if r.values[0] == "A1")
    store.delete_rows("Producer", [a1])
    providers = [r[0] for r in rows(db_file, "SELECT provider FROM Producer")]
    assert "A1" not in providers and "B1" in providers


def test_null_values_are_empty_strings(data_dir, db_file):
    """C-39: NULL из базы не роняет таблицу."""
    from windows.lab import store
    with sqlite3.connect(db_file) as conn:
        conn.execute("INSERT INTO Producer (provider, manager, phone, email, site) VALUES ('N', NULL, NULL, NULL, NULL)")
    row = next(r for r in store.load_rows("Producer") if r.values[0] == "N")
    assert row.values[1:] == ["", "", "", ""]


def test_update_row_checks_uniqueness(data_dir, db_file):
    from windows.lab import store
    rows_ = store.load_rows("Pigments")
    first = next(r for r in rows_ if r.values[1] == "Технический углерод")
    other = next(r for r in rows_ if r.values[1] == "Диоксид титана (рутил)")
    assert not store.update_row("Pigments", first.id, ["code", "name"], ["", other.values[1]])
    assert store.update_row("Pigments", first.id, ["code", "name"], ["", "Углерод ПМ-15"])
    assert "Углерод ПМ-15" in names(db_file, "Pigments")
    with pytest.raises(LookupError):
        store.update_row("Pigments", 999999, ["code", "name"], ["", "Нет такого"])


# --------------------------------------------------------------------------- C-31: сортировка и поиск

def test_delete_after_sort_removes_displayed_row(window, db_file, responder):
    """C-31: после сортировки удаляется та строка, что выделена на экране, и в вопросе её имя."""
    w = window
    w.select_category("Pigments")
    w.table.sortByColumn(w.model.name_index, Qt.SortOrder.DescendingOrder)
    shown = displayed_names(w)
    assert shown == sorted(shown, key=str.casefold, reverse=True)
    w.table.selectRow(0)
    target = shown[0]
    assert w.model.row_name(w.selected_source_rows()[0]) == target
    assert w.delete_selected()
    kind, text, _box = responder.calls[-1]
    assert kind == "confirm" and target in text
    assert target not in names(db_file, "Pigments")
    assert len(names(db_file, "Pigments")) == len(shown) - 1
    assert displayed_names(w) == [n for n in shown if n != target]  # сортировка сохранилась


def test_edit_after_sort_opens_displayed_row(window, app):
    w = window
    w.select_category("Pigments")
    w.table.sortByColumn(w.model.name_index, Qt.SortOrder.DescendingOrder)
    w.table.selectRow(1)
    expected = displayed_names(w)[1]
    card = w.edit_component_card()
    assert card.fields["name"].text() == expected
    assert card.record_id == w.model.row_id(w.selected_source_rows()[0])
    card.close()


def test_search_keeps_sort_and_proxy(window):
    """U-07: поиск — фильтр того же прокси, сортировка не сбрасывается."""
    w = window
    w.select_category("Pigments")
    w.table.sortByColumn(w.model.name_index, Qt.SortOrder.DescendingOrder)
    proxy = w.table.model()
    w.search_lineEdit.setText("углерод")
    assert w.table.model() is proxy
    shown = displayed_names(w)
    assert shown and all("углерод" in n.lower() for n in shown)
    assert shown == sorted(shown, key=str.casefold, reverse=True)
    assert w.found_label.isVisible() or not w.isVisible()
    w.table.selectRow(0)
    assert w.model.row_name(w.selected_source_rows()[0]) == shown[0]
    w.search_lineEdit.setText("нет такого компонента")
    assert w.proxyModel.rowCount() == 0 and w.stack.currentIndex() == 1
    assert w.empty_btn.text() == "Сбросить поиск"
    w.empty_btn.click()
    assert w.search_lineEdit.text() == "" and w.stack.currentIndex() == 0


def test_search_shortcut_and_placeholder(window, app):
    w = window
    assert w.search_lineEdit.placeholderText()
    assert w.search_lineEdit.isClearButtonEnabled()
    w.table.setFocus()
    w.focus_search()
    assert w.search_lineEdit.hasFocus() or not w.isActiveWindow()
    from PySide6.QtGui import QKeySequence, QShortcut
    keys = [s.key() for s in w.findChildren(QShortcut)]
    assert QKeySequence(QKeySequence.StandardKey.Find) in keys


def test_empty_category_has_no_fake_row(window, db_file):
    """C-33: пустая категория — 0 строк и пустое состояние, а не строка из ''."""
    with sqlite3.connect(db_file) as conn:
        conn.execute("DELETE FROM Hardener")
    window.select_category("Hardener")
    assert window.model.rowCount() == 0
    assert window.stack.currentIndex() == 1
    assert window.edit_component_card() is None
    assert window.delete_selected() is False


def test_delete_undo(window, db_file, responder):
    w = window
    w.select_category("Solvents")
    before = names(db_file, "Solvents")
    w.table.selectRow(0)
    target = w.model.row_name(w.selected_source_rows()[0])
    assert w.delete_selected()
    toasts = [t for t in w.findChildren(dialogs.Toast) if not t._closing]
    assert toasts and toasts[-1].button.text() == "Отменить"
    toasts[-1].trigger()
    assert names(db_file, "Solvents") == before
    assert target in displayed_names(w)


def test_delete_cancelled(window, db_file, responder):
    responder.answers["confirm"] = False
    window.select_category("Solvents")
    before = names(db_file, "Solvents")
    window.table.selectRow(0)
    assert window.delete_selected() is False
    assert names(db_file, "Solvents") == before


def test_delete_warns_about_usages(window, responder):
    window.select_category("Solvents")
    with patch("windows.lab.window.find_usages",
               return_value=[__import__("windows.lab.usages", fromlist=["Usage"]).Usage("П", "И", "Р")]):
        responder.answers["confirm"] = False
        window.table.selectRow(0)
        window.delete_selected()
    box = responder.calls[-1][2]
    assert "Используется в 1 рецептуре" in box.informativeText()


def test_load_error_clears_table(window, responder, monkeypatch):
    """C-37: ошибка хранилища не оставляет данные прошлой категории."""
    from windows.lab import store
    window.select_category("Pigments")
    assert window.model.rowCount()
    responder.answers["confirm"] = False
    monkeypatch.setattr(store, "load_rows", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("bad db")))
    window.select_category("Solvents")
    assert window.model.rowCount() == 0
    assert window.stack.currentIndex() == 1
    assert responder.calls[-1][0] == "confirm"


def test_window_fits_small_screen(window):
    assert window.minimumWidth() <= 1280 and window.minimumHeight() <= 640


# --------------------------------------------------------------------------- карточка

def test_card_fits_and_positions(window, app):
    card = window.open_component_card()
    assert card.minimumWidth() <= 1280 and card.minimumHeight() <= 640
    area = card.screen().availableGeometry()
    assert card.width() <= area.width() and card.height() <= area.height()
    assert area.contains(card.frameGeometry().topLeft())
    assert all(isinstance(card.tabWidget.widget(i), (QtWidgets.QScrollArea, QtWidgets.QWidget))
               for i in range(card.tabWidget.count()))
    card.close()


def test_card_inline_errors(window, db_file, responder):
    window.select_category("Pigments")
    card = window.open_component_card()
    count = len(names(db_file, "Pigments"))
    assert card.save_data() is False
    name = card.fields["name"].widget
    assert name.property("state") == "error"
    card.fields["name"].set_text("Новый пигмент")
    card.fields["density"].set_text("1,2,3")
    assert card.save_data() is False
    assert card.fields["density"].widget.property("state") == "error"
    assert name.property("state") != "error"
    assert len(names(db_file, "Pigments")) == count
    assert "info" not in responder.kinds() and "warning" not in responder.kinds()


def test_card_duplicate_name_inline(window, db_file):
    window.select_category("Pigments")
    card = window.open_component_card()
    card.fields["name"].set_text("диоксид титана (рутил)")
    assert card.save_data() is False
    assert card.fields["name"].widget.property("state") == "error"
    assert card.isVisible() or not window.isVisible()


def test_card_save_new_and_select(window, db_file, app):
    window.select_category("Pigments")
    card = window.open_component_card()
    saved = []
    card.saved.connect(lambda c, i: saved.append((c, i)))
    card.fields["name"].set_text("Пигмент Б3")
    card.fields["density"].set_text("4.1")
    assert card.save_data() is True
    app.processEvents()
    assert "Пигмент Б3" in names(db_file, "Pigments")
    assert rows(db_file, "SELECT density FROM Pigments WHERE name='Пигмент Б3'")[0][0] == "4,1"
    category, record_id = saved[0]
    assert category == "Pigments" and record_id > 0
    assert window.selected_ids() == [record_id]


def test_card_ask_save_on_close(window, responder, app):
    window.select_category("Solvents")
    card = window.open_component_card()
    assert card.close()  # без изменений — без вопроса
    assert "ask_save" not in responder.kinds()
    card = window.open_component_card()
    card.fields["name"].set_text("Черновик")
    assert card.isWindowModified()
    responder.answers["ask_save"] = "cancel"
    assert card.close() is False
    assert responder.kinds()[-1] == "ask_save"
    responder.answers["ask_save"] = "discard"
    assert card.close() is True


def test_card_ask_save_saves(window, responder, db_file, app):
    window.select_category("Solvents")
    card = window.open_component_card()
    card.fields["name"].set_text("Сохранить при закрытии")
    responder.answers["ask_save"] = "save"
    assert card.close() is True
    assert "Сохранить при закрытии" in names(db_file, "Solvents")


def test_window_close_asks_about_open_cards(window, responder, app):
    card = window.open_component_card()
    card.fields["name"].set_text("Черновик")
    responder.answers["ask_save"] = "cancel"
    assert window.close() is False
    responder.answers["ask_save"] = "discard"
    assert window.close() is True


def test_edit_card_by_id_and_rename_warning(window, db_file, responder):
    from windows.lab import usages
    window.select_category("Solvents")
    row = next(i for i in range(window.model.rowCount()) if window.model.row_name(i) == "О-Ксилол")
    window.table.selectRow(window.proxyModel.mapFromSource(window.model.index(row, 0)).row())
    card = window.edit_component_card()
    assert card.fields["name"].text() == "О-Ксилол" and not card.isWindowModified()
    card.fields["name"].set_text("о-Ксилол чистый")
    responder.answers["confirm"] = False
    with patch("windows.lab.component_card.find_usages", return_value=[usages.Usage("П", "И", "Р")]):
        assert card.save_data() is False
    assert responder.calls[-1][0] == "confirm"
    assert "О-Ксилол" in names(db_file, "Solvents")
    responder.answers["confirm"] = True
    with patch("windows.lab.component_card.find_usages", return_value=[usages.Usage("П", "И", "Р")]):
        assert card.save_data() is True
    assert "о-Ксилол чистый" in names(db_file, "Solvents")


def test_contact_buttons_connected_once(window):
    """C-34: смена поставщика не добавляет обработчики «Сайт»/«E-mail»."""
    window.select_category("Solvents")
    card = window.open_component_card()
    provider = card.provider_entry
    for text in ("ЛКМщик", "ЛКМщик (Примеры)", "", "ЛКМщик (Примеры)"):
        provider.setEditText(text)
    assert card.www_btn.isEnabled() and card.email_btn.isEnabled()
    with patch("windows.lab.component_card.open_url") as opened:
        card.www_btn.click()
        card.email_btn.click()
    assert opened.call_count == 2
    assert opened.call_args_list[0].args[1] == "site"
    assert "Менеджер" in card.contacts_label.text()
    card._mark_saved()
    card.close()


def test_card_labels_and_units(window):
    window.select_category("Pigments")
    card = window.open_component_card()
    labels = [w.text() for w in card.findChildren(QtWidgets.QLabel)]
    assert any("г/см³" in t for t in labels)
    assert "Маслоёмкость I рода, г/100 г" in labels
    assert not any("г/мл" in t or "мг/м3" in t for t in labels)
    assert not card.styleSheet()
    card.close()


def test_no_local_stylesheets(window):
    offenders = [w for w in window.findChildren(QtWidgets.QWidget) if w.styleSheet()]
    assert not offenders


# --------------------------------------------------------------------------- ссылки, импорт, использования

@pytest.mark.parametrize("text,kind,ok", [
    ("https://site.ru/tds.pdf", "link", True),
    ("http://example.com", "site", True),
    ("example.com", "site", True),
    ("/Applications/Calculator.app", "link", False),
    ("/tmp/run.command", "link", False),
    ("file:///bin/sh", "link", False),
    ("javascript:alert(1)", "link", False),
    ("info@example.ru", "email", True),
    ("not an email", "email", False),
    ("", "link", False),
])
def test_safe_url(app, text, kind, ok):
    from windows.lab.links import safe_url
    assert (safe_url(text, kind) is not None) is ok


def test_safe_url_local_document(app, tmp_path):
    from windows.lab.links import safe_url
    doc = tmp_path / "tds.pdf"
    doc.write_bytes(b"%PDF")
    assert safe_url(str(doc)) is not None
    exe = tmp_path / "tds.sh"
    exe.write_text("echo")
    assert safe_url(str(exe)) is None


def test_import_helpers():
    from windows.lab import import_excel as ie
    assert ie.category_for_sheet("Пленкообразователи") == "Films"
    assert ie.category_for_sheet("  функц.  добавки ") == "Additives"
    assert ie.category_for_sheet("Solvents") == "Solvents"
    assert ie.category_for_sheet("Лист1") is None
    assert ie.normalize_number("0.880") == "0,88"
    assert ie.normalize_number("5.0") == "5"
    assert ie.normalize_number("abc") == "abc"


def test_import_by_sheet_name_and_numeric_columns(data_dir, db_file):
    from windows.lab import import_excel as ie
    solvent_headers = [c[0] for c in ie.expected_columns("Solvents")][:11]
    solvent_headers[:2] = ["Шифр", "Название"]
    row = ["007", "Растворитель Б3", "1.5", "", "", "", "12.50", "Руб", "", "", "0.87"]
    workbook = {
        "Поставщики": (["Поставщик", "Менеджер"], [["Б3-Поставщик", "Иванов"]]),
        "Растворители": (solvent_headers, [row, ["", "О-Ксилол", "", "", "", "", "", "", "", "", ""]]),
        "Лист1": (["x"], [["y"]]),
        "Пигменты": (["Название", "Шифр"], [["a", "b"]]),
    }
    report = ie.import_rows(workbook)
    assert report.added == {"Поставщики": 1, "Растворители": 1}
    assert any("Лист1" in e for e in report.sheet_errors)
    assert any("Пигменты" in e for e in report.sheet_errors)
    assert any("О-Ксилол" in s for s in report.skipped)
    code, warehouse, price, density = rows(
        db_file, "SELECT code, warehouse, price, density FROM Solvents WHERE name='Растворитель Б3'")[0]
    assert (code, warehouse, price, density) == ("007", "1,5", "12,5", "0,87")
    assert rows(db_file, "SELECT manager FROM Producer WHERE provider='Б3-Поставщик'") == [("Иванов",)]
    assert "Добавлено компонентов: 2" in report.text()


def test_import_template_file(data_dir, db_file):
    from windows.lab import import_excel as ie
    report = ie.import_file(str(ROOT / "import.xlsx"))
    assert not report.sheet_errors


def test_find_usages(data_dir):
    from windows.lab import usages
    calls = []

    def loader(project, iteration, recipe):
        calls.append((project, iteration, recipe))
        return ["О-Ксилол", "Диоксид титана (рутил)"] if len(calls) == 1 else ["Другое"]

    found = usages.find_usages([" о-ксилол "], loader=loader)
    assert len(found) == 1 and calls
    assert usages.find_usages([""], loader=loader) == []
    assert "Используется в 1 рецептуре" in usages.describe(found)
    assert usages.plural(21, "a", "b", "c") == "a" and usages.plural(12, "a", "b", "c") == "c"


def test_find_usages_real_examples(data_dir):
    from windows.lab import usages
    found = usages.find_usages(["О-Ксилол"])
    assert all(u.project for u in found)
