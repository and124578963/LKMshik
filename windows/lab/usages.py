"""В каких рецептурах используется компонент (C-36, без Qt).

Рецептуры ссылаются на компонент по названию: после переименования или удаления в лаборатории
строки рецептур получают «?» и выпадают из расчёта. Окна лаборатории вызывают ``find_usages`` перед
переименованием и удалением и предупреждают пользователя.
"""
from __future__ import annotations

import logging
from typing import Callable, Iterable, List, NamedTuple, Optional

from sqlitedict import SqliteDict

from common import paths


class Usage(NamedTuple):
    project: str
    iteration: str
    recipe: str

    def __str__(self) -> str:
        return f"{self.project} › {self.iteration} › {self.recipe}"


def _default_loader(project: str, iteration: str, recipe: str) -> List[str]:
    from recipe_model import ReceptureDataModel
    model = ReceptureDataModel(project, iteration, recipe)
    model.load_data()
    names = [name for name, _ in model.component_list]
    if model.flag_2k:
        names += [name for name, _ in model.component_list_2]
    return names


def _recipes(project: str, iteration: str) -> List[str]:
    with SqliteDict(paths.saves_path(project, iteration), flag="r") as data:
        return list(data.keys())


def _norm(name) -> str:
    return str(name or "").strip().lower()


def find_usages(names: Iterable[str],
                loader: Optional[Callable[[str, str, str], List[str]]] = None) -> List[Usage]:
    """Рецептуры, где встречается хотя бы одно из ``names`` (без учёта регистра и пробелов по краям).

    Нечитаемые проекты и рецептуры пропускаются (пишутся в лог).
    """
    wanted = {_norm(n) for n in names if _norm(n)}
    if not wanted:
        return []
    loader = loader or _default_loader
    result = []
    for project in paths.list_projects():
        for iteration in paths.list_iterations(project) or []:
            try:
                recipes = _recipes(project, iteration)
            except Exception:
                logging.warning("Не удалось прочитать итерацию %s/%s", project, iteration, exc_info=True)
                continue
            for recipe in recipes:
                try:
                    components = loader(project, iteration, recipe)
                except Exception:
                    logging.warning("Не удалось прочитать рецептуру %s/%s/%s", project, iteration, recipe,
                                    exc_info=True)
                    continue
                if any(_norm(c) in wanted for c in components):
                    result.append(Usage(project, iteration, recipe))
    return result


def plural(n: int, one: str, few: str, many: str) -> str:
    """Русская форма слова для числа: 1 компонент, 2 компонента, 5 компонентов."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def describe(usages: List[Usage], limit: int = 5) -> str:
    """Текст предупреждения для диалога: «Используется в 2 рецептурах: …»."""
    if not usages:
        return ""
    n = len(usages)
    lines = [f"Используется в {n} {plural(n, 'рецептуре', 'рецептурах', 'рецептурах')}:"]
    lines += [f"• {u}" for u in usages[:limit]]
    if n > limit:
        lines.append(f"… и ещё {n - limit}")
    return "\n".join(lines)
