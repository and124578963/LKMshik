"""Экспорт рецептуры в Word по шаблону files/forma.docx.

:func:`build_docx` — без диалогов и без изменения модели (C-07): строки компонентов А и Б
собираются в новый список. Окно перед экспортом пересчитывает характеристики (C-06), имя файла
очищается (C-08), путь выбирается через ``QFileDialog.getSaveFileName`` с родителем (U-27).
"""
import logging
import os
from decimal import Decimal
from textwrap import wrap
from typing import Callable, List, Optional, Tuple

import docx

from common import paths
from windows.recipe.ops import fmt, safe_filename

CodeLookup = Callable[[str, str], Optional[str]]


def component_rows(model, code_lookup: Optional[CodeLookup] = None) -> List[Tuple[str, str]]:
    """(название или шифр, масса) строк рецептуры; комментарии — (текст, "")."""
    rows = [*model.component_list, *(model.component_list_2 if model.flag_2k else [])]
    categories = [*model.category_list, *(model.category_list_2 if model.flag_2k else [])]
    categories += [""] * (len(rows) - len(categories))
    result = []
    for row, category in zip(rows, categories):
        if isinstance(row, str):
            result.append((row, ""))
            continue
        name, mass = row
        if code_lookup is not None and category:
            name = code_lookup(category, name) or name
        result.append((str(name), str(mass)))
    return result


def db_code_lookup(category: str, name: str) -> Optional[str]:
    from component_loader import find_rows
    try:
        rows = find_rows(category, name, ["code"])
    except Exception:   # noqa: BLE001 — без шифра выводим название
        logging.error("Не удалось прочитать шифр «%s»", name, exc_info=True)
        return None
    code = rows[0][0] if rows else None
    return str(code).strip() if code not in (None, "") and str(code).strip() else None


def build_docx(model, path: str, code_lookup: Optional[CodeLookup] = None) -> str:
    """Записать .docx и вернуть путь. Модель не меняется."""
    components = component_rows(model, code_lookup)
    experiment = list(model.experiment_list)
    count_dict = model.get_count_dict()
    count_names = sorted(count_dict)

    doc = docx.Document(paths.resource_path('files', 'forma.docx'))
    for table, rows in ((doc.tables[1], len(components) + 1), (doc.tables[2], len(experiment)),
                        (doc.tables[3], len(count_names))):
        for _ in range(rows):
            table.add_row()
    doc.paragraphs[0].add_run(model.name.strip())
    tables = doc.tables

    for i, (name, mass) in enumerate(components):
        tables[1].cell(i + 1, 0).text = name or ""
        tables[1].cell(i + 1, 1).text = mass or ""
    last = len(components) + 1
    tables[1].cell(last, 0).text = "Итого:"
    tables[1].cell(last, 1).text = fmt(model.mass)

    for i, (name, needed, value, _status) in enumerate(experiment):
        tables[2].cell(i + 1, 0).text = str(name or "")
        tables[2].cell(i + 1, 2).text = str(needed or "")
        tables[2].cell(i + 1, 1).text = str(value or "")

    for i, name in enumerate(count_names):
        tables[3].cell(i + 1, 0).text = name
        value = fmt(count_dict[name]) if isinstance(count_dict[name], (Decimal, int, float, str)) else ""
        tables[3].cell(i + 1, 1).text = value + " : 1" if name == "Степень пигментирования" else value

    note = '\n'.join(wrap(model.notes or "", 25))
    tables[0].cell(0, 0).text = 'Заметки:\n' + note
    doc.save(path)
    return path


def default_path(folder: str, name: str) -> str:
    return os.path.join(folder, safe_filename(name) + ".docx")


class WordExport:
    """Совместимость со старым вызовом ``WordExport(model)``: спрашивает шифры и путь, сохраняет, открывает."""

    def __init__(self, data_model, parent=None):
        from PySide6 import QtCore, QtGui, QtWidgets
        from common import dialogs

        self.data_model = data_model
        self.path = None
        use_codes = dialogs.confirm(parent, "Заменить названия компонентов на шифры?",
                                    ok_text="Заменить на шифры", cancel_text="Оставить названия",
                                    informative="Шифры берутся из «Моей лаборатории»; если шифра нет, "
                                                "останется название.")
        folder = QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.DocumentsLocation)
        path, _ = QtWidgets.QFileDialog.getSaveFileName(parent, "Экспорт в Word",
                                                        default_path(folder, data_model.name),
                                                        "Документ Word (*.docx)")
        if not path:
            return
        if not path.lower().endswith(".docx"):
            path += ".docx"
        try:
            self.path = build_docx(data_model, path, db_code_lookup if use_codes else None)
        except Exception as e:   # noqa: BLE001
            logging.error("Экспорт в Word", exc_info=True)
            dialogs.error(parent, "Не удалось сохранить документ Word.", details=str(e))
            return
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.path))
        if parent is not None:
            dialogs.toast(parent, f"Сохранено: {os.path.basename(self.path)}")
