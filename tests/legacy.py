"""Загрузка расчётного кода из legacy-модулей без PyQt5 / win32com / БД.

recepture.py нельзя импортировать в тестах: он тянет PyQt5, win32com (только Windows),
skimage, сеть и SQLite-базу реактивов. Поэтому мы вытаскиваем нужные классы и методы
из исходника через `ast` и исполняем их в подготовленном пространстве имён,
где всё внешнее заменено заглушками.

Это временная обвязка для характеризационных тестов. После рефакторинга
(вынос расчётов в чистый модуль) тесты должны импортировать его напрямую.
"""
import ast
import logging
import traceback
from collections import Counter
from decimal import Decimal
from functools import reduce
from pathlib import Path
from types import SimpleNamespace
from typing import List, Tuple

ROOT = Path(__file__).resolve().parents[1]


def _parse(relpath: str) -> ast.Module:
    return ast.parse((ROOT / relpath).read_text(encoding="utf-8"))


_RECEPTURE = _parse("recepture.py")
_UI_ELEMENTS = _parse("common/ui_elements.py")


def _find(nodes, cls, name):
    for node in nodes:
        if isinstance(node, cls) and node.name == name:
            return node
    raise LookupError(name)


def _exec(node: ast.stmt, namespace: dict, filename: str):
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(module, filename, "exec"), namespace)
    return namespace[node.name]


def base_namespace(**overrides) -> dict:
    ns = {
        "Decimal": Decimal,
        "reduce": reduce,
        "logging": logging,
        "traceback": traceback,
        "Counter": Counter,
        "List": List,
        "Tuple": Tuple,
        "normalize_number": load_normalize_number(),
        "volume_averaged_density": load_function("volume_averaged_density"),
        "LINSEED_OIL_DENSITY_X100": load_constant("LINSEED_OIL_DENSITY_X100"),
        "Secrets": SimpleNamespace(password="test"),
        "get_suhoi_type": lambda: "1",
    }
    ns.update(overrides)
    return ns


def load_normalize_number():
    node = _find(_UI_ELEMENTS.body, ast.FunctionDef, "normalize_number")
    return _exec(node, {"Decimal": Decimal}, "common/ui_elements.py")


def load_function(name: str):
    """Модульная функция recepture.py без внешних зависимостей (только Decimal)."""
    node = _find(_RECEPTURE.body, ast.FunctionDef, name)
    return _exec(node, {"Decimal": Decimal}, "recepture.py")


def load_constant(name: str):
    """Константа уровня модуля recepture.py (выражение на Decimal)."""
    for node in _RECEPTURE.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return eval(compile(ast.Expression(node.value), "recepture.py", "eval"), {"Decimal": Decimal})
    raise LookupError(name)


def load_class(name: str, namespace: dict):
    """Исполнить определение класса без базовых классов (для ReceptureDataModel и т.п.)."""
    node = _find(_RECEPTURE.body, ast.ClassDef, name)
    node.bases = []
    return _exec(node, namespace, "recepture.py")


def load_method(class_name: str, method_name: str, namespace: dict):
    """Достать метод класса как обычную функцию; `self` передаётся явно (фейковый объект)."""
    cls = _find(_RECEPTURE.body, ast.ClassDef, class_name)
    node = _find(cls.body, ast.FunctionDef, method_name)
    return _exec(node, namespace, "recepture.py")
