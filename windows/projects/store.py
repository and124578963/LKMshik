"""Данные экрана «Проекты» без Qt: имена, параметры проекта, итерации, порядок, удаление, поиск.

Окна экрана не трогают файлы напрямую — только через этот модуль (docs/code-audit.md, раздел 11).

* Имена проектов, итераций и рецептур становятся путями и ключами, поэтому проверяются
  :func:`name_error` / :func:`check_name` (C-27): без ``/ \\ : * ? " < > |``, ``..``, ведущей точки,
  пустых, слишком длинных, служебных имён SQLite и Windows; приводятся к NFC.
* Удаление — только в корзину (:mod:`common.trash`, U-05), путь проверяется: он лежит внутри ``saves/``.
* Признак шифрования параметров хранится в ``params`` проекта (ключ ``encrypted``, C-22), а не выводится
  из имени при каждом чтении. Значения читаются по типу: ``bytes`` — зашифровано, ``str`` — открытый текст.
  Переименование в зарезервированные имена («Примеры», «Тарировочные_кривые») и из них запрещено,
  пока окно рецептуры решает о шифровании по имени проекта.
"""
from __future__ import annotations

import logging
import os
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable, Iterable, List, Optional, Sequence, Tuple

from sqlitedict import SqliteDict

from calc.numbers import to_decimal
from common import paths, trash
from common.secrets import Secrets

_log = logging.getLogger(__name__)

# Проекты, которые исторически хранятся без шифрования и имена которых нельзя занимать.
CURVES_PROJECT = paths.CURVES_PROJECT
EXAMPLES_PROJECT = paths.EXAMPLES_PROJECT
RESERVED_PROJECTS = (EXAMPLES_PROJECT, CURVES_PROJECT, "Тарировочные кривые")

MAX_NAME_LENGTH = 100
FORBIDDEN_CHARS = '/\\:*?"<>|'
_SQLITE_SUFFIXES = ("-journal", "-wal", "-shm")
_WINDOWS_DEVICES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                    *(f"LPT{i}" for i in range(1, 10))}
# Ключ в params: зашифрованы ли параметры и рецептуры проекта.
ENCRYPTED_KEY = "encrypted"
DEFAULT_COLOR = "#00ffffff"
NO_POSITION = 99999

KIND_PROJECT = "project"
KIND_ITERATION = "iteration"
KIND_RECIPE = "recipe"

_KIND_TEXT = {
    KIND_PROJECT: ("Проект", "проекта"),
    KIND_ITERATION: ("Итерация", "итерации"),
    KIND_RECIPE: ("Рецептура", "рецептуры"),
}


class InvalidName(ValueError):
    """Имя нельзя использовать; текст исключения — сообщение для пользователя."""


# --------------------------------------------------------------------------- имена

def normalize_name(name) -> str:
    """Имя из поля ввода: NFC и без пробелов по краям."""
    return unicodedata.normalize("NFC", str(name or "")).strip()


def display_name(name: str) -> str:
    """Имя для показа: «Пример_итерации_1» → «Пример итерации 1» (U-31). Файлы не переименовываются."""
    return name.replace("_", " ")


def name_error(name, kind: str = KIND_PROJECT, existing: Iterable[str] = (),
               current: Optional[str] = None) -> Optional[str]:
    """Почему ``name`` нельзя использовать (текст для пользователя) или ``None``, если можно.

    ``existing`` — занятые имена (сравнение без учёта регистра: так работают ФС macOS и Windows);
    ``current`` — прежнее имя при переименовании (оно не считается занятым).
    """
    noun, genitive = _KIND_TEXT.get(kind, _KIND_TEXT[KIND_PROJECT])
    name = normalize_name(name)
    if not name:
        return f"Введите название {genitive}."
    if len(name) > MAX_NAME_LENGTH:
        return f"Название длиннее {MAX_NAME_LENGTH} символов."
    bad = sorted({ch for ch in name if ch in FORBIDDEN_CHARS or ord(ch) < 32})
    if bad:
        shown = " ".join(ch if ord(ch) >= 32 else "\\x%02x" % ord(ch) for ch in bad)
        return f"Название не может содержать символы {shown}"
    if ".." in name:
        return "Название не может содержать «..»."
    if name.startswith("."):
        return "Название не может начинаться с точки."
    if name.endswith("."):
        return "Название не может заканчиваться точкой."
    if name.split(".")[0].upper() in _WINDOWS_DEVICES:
        return f"Название «{name}» зарезервировано в Windows."
    if kind != KIND_RECIPE and name.endswith(_SQLITE_SUFFIXES):
        return "Название не может заканчиваться на -journal, -wal или -shm."
    if kind == KIND_ITERATION and name.casefold() == paths.PARAMS_NAME:
        return "Название «params» занято служебным файлом проекта."
    if kind == KIND_PROJECT and name.casefold() in {r.casefold() for r in RESERVED_PROJECTS}:
        if current is None or normalize_name(current).casefold() != name.casefold():
            return f"Название «{name}» зарезервировано для встроенного проекта."
    folded = name.casefold()
    current_folded = normalize_name(current).casefold() if current is not None else None
    for other in existing:
        other_folded = normalize_name(other).casefold()
        if other_folded == folded and other_folded != current_folded:
            return f"{noun} с названием «{name}» уже есть."
    return None


def check_name(name, kind: str = KIND_PROJECT, existing: Iterable[str] = (),
               current: Optional[str] = None) -> str:
    """Нормализованное имя или :class:`InvalidName` с текстом для пользователя."""
    error = name_error(name, kind, existing, current)
    if error:
        raise InvalidName(error)
    return normalize_name(name)


def is_reserved(project: str) -> bool:
    return normalize_name(project).casefold() in {r.casefold() for r in RESERVED_PROJECTS}


def _child_path(base: str, name: str) -> str:
    """``base/name``, если это прямой потомок ``base`` (защита от «..», абсолютных путей, пустого имени)."""
    if not name or name in (".", "..") or any(sep in name for sep in ("/", "\\")):
        raise InvalidName(f"Недопустимое имя: «{name}»")
    path = os.path.join(base, name)
    if os.path.dirname(os.path.realpath(path)) != os.path.realpath(base):
        raise InvalidName(f"Путь вне папки данных: «{name}»")
    return path


def project_dir(project: str) -> str:
    return _child_path(paths.saves_dir(), project)


def iteration_path(project: str, iteration: str) -> str:
    return _child_path(project_dir(project), iteration)


# --------------------------------------------------------------------------- шифрование

def _password() -> str:
    return Secrets.password if Secrets.password is not None else ""


def encrypt_text(text: str) -> bytes:
    return Secrets().symmetric_encrypt(str(text).encode(), _password())


def decrypt_value(value) -> str:
    """bytes → расшифрованная строка; строка — как есть (открытый текст); ``None`` → ``""``."""
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray)):
        return Secrets().symmetric_decrypt(bytes(value), _password()).decode()
    return str(value)


# --------------------------------------------------------------------------- проект

@dataclass
class ProjectInfo:
    name: str
    params: List[str] = field(default_factory=list)
    values: List[str] = field(default_factory=list)
    description: str = ""
    color: str = DEFAULT_COLOR
    encrypted: bool = True

    def requirements(self) -> List[Tuple[str, str]]:
        """Непустые требования ТЗ: (характеристика, значение)."""
        return [(p, v) for p, v in zip(self.params, self.values) if str(p).strip()]


def default_encrypted(project: str) -> bool:
    """Шифровать ли проект, у которого нет признака ``encrypted`` (старые данные): по имени."""
    return not is_reserved(project)


def load_project(project: str) -> ProjectInfo:
    """Параметры проекта. Нет файла params или ключей (C-25) — пустые значения."""
    info = ProjectInfo(name=project, encrypted=default_encrypted(project))
    path = paths.project_params_path(project)
    if not os.path.isfile(path):
        return info
    with SqliteDict(path) as db:
        raw = dict(db)
    # Тот же порядок, что и в recipe_model.encryption_mode: флаг → тип значений → имя (C-22)
    from recipe_model import encryption_mode
    info.encrypted = encryption_mode(raw, project)
    info.params = [decrypt_value(v) for v in raw.get("params", []) or []]
    info.values = [decrypt_value(v) for v in raw.get("params_value", []) or []]
    length = max(len(info.params), len(info.values))
    info.params += [""] * (length - len(info.params))
    info.values += [""] * (length - len(info.values))
    info.description = decrypt_value(raw.get("description"))
    info.color = raw.get("project_color") or DEFAULT_COLOR
    return info


def save_project_params(info: ProjectInfo) -> None:
    """Записать params проекта (папка проекта должна существовать)."""
    enc = encrypt_text if info.encrypted else str
    with SqliteDict(paths.project_params_path(info.name)) as db:
        db["params"] = [enc(p) for p in info.params]
        db["params_value"] = [enc(v) for v in info.values]
        db["description"] = enc(info.description or "")
        db["project_color"] = info.color or DEFAULT_COLOR
        db[ENCRYPTED_KEY] = bool(info.encrypted)
        db.commit()


def create_project(info: ProjectInfo) -> ProjectInfo:
    """Создать папку и params проекта. Имя проверяется; шифрование включено для всех новых проектов."""
    info.name = check_name(info.name, KIND_PROJECT, paths.list_projects())
    info.encrypted = default_encrypted(info.name)
    os.makedirs(project_dir(info.name))
    save_project_params(info)
    return info


def rename_project(old: str, new: str) -> str:
    """Переименовать папку проекта. Рецептуры не перешифровываются — признак шифрования сохраняется."""
    new = check_name(new, KIND_PROJECT, paths.list_projects(), current=old)
    if new == old:
        return new
    if is_reserved(old):
        raise InvalidName(f"Встроенный проект «{old}» нельзя переименовать.")
    src, dst = project_dir(old), project_dir(new)
    if not os.path.isdir(src):
        raise FileNotFoundError(src)
    info = load_project(old)  # признак encrypted — до переименования, пока он выводится из старого имени
    if old.casefold() == new.casefold():
        # Только регистр: на нечувствительной к регистру ФС нужен промежуточный шаг
        tmp = _child_path(paths.saves_dir(), f"{new}.renaming")
        os.rename(src, tmp)
        os.rename(tmp, dst)
    else:
        if os.path.exists(dst):
            raise InvalidName(f"Проект с названием «{new}» уже есть.")
        os.rename(src, dst)
    trash.relocate(src, dst)  # удалённое из проекта восстанавливается в проект с новым именем
    info.name = new
    save_project_params(info)
    return new


def update_project(info: ProjectInfo, old_name: Optional[str] = None) -> ProjectInfo:
    """Сохранить изменения проекта; если имя другое — сначала переименовать (C-22, C-27)."""
    old_name = old_name or info.name
    new_name = normalize_name(info.name)
    if new_name != old_name:
        new_name = rename_project(old_name, new_name)
    encrypted = load_project(new_name).encrypted
    info.name, info.encrypted = new_name, encrypted
    save_project_params(info)
    return info


def project_counts(project: str) -> Tuple[int, int]:
    """(итераций, рецептур) проекта."""
    iterations = paths.list_iterations(project)
    recipes = 0
    for it in iterations:
        try:
            with SqliteDict(paths.saves_path(project, it), flag="r") as db:
                recipes += len(db)
        except Exception:  # noqa: BLE001 — повреждённый файл не должен ломать список
            _log.warning("Не удалось прочитать итерацию %s / %s", project, it, exc_info=True)
    return len(iterations), recipes


# --------------------------------------------------------------------------- итерации и рецептуры

def create_iteration(project: str, name: str) -> str:
    name = check_name(name, KIND_ITERATION, paths.list_iterations(project))
    path = iteration_path(project, name)
    with SqliteDict(path) as db:
        db.commit()
    return name


def list_recipes(project: str, iteration: str) -> List[str]:
    """Имена рецептур итерации в порядке показа (поле ``position`` в словаре ``[9]``, затем по имени)."""
    with SqliteDict(paths.saves_path(project, iteration), flag="r") as db:
        data = dict(db)
    named = []
    for name in sorted(data):
        value = data[name]
        position = NO_POSITION
        if isinstance(value, list) and len(value) > 9 and isinstance(value[9], dict):
            pos = value[9].get("position")
            if isinstance(pos, int):
                position = pos
        named.append((name, position))
    named.sort(key=lambda item: item[1])
    ordered, pos = [], 0
    for name, position in named:
        if position == NO_POSITION:
            position = pos
            pos += 1
        else:
            pos = position + 1
        ordered.append((position, name))
    ordered.sort(key=lambda item: item[0])  # стабильная сортировка сохраняет порядок равных
    return [name for _, name in ordered]


def recipe_names(project: str, iteration: str) -> List[str]:
    with SqliteDict(paths.saves_path(project, iteration), flag="r") as db:
        return list(db.keys())


def save_order(project: str, iteration: str, names: Sequence[str]) -> None:
    """Записать порядок рецептур итерации: ``position`` = индекс в ``names``.

    Рецептуры старого формата (9 элементов) дополняются словарём настроек (C-23).
    """
    with SqliteDict(paths.saves_path(project, iteration)) as db:
        for index, name in enumerate(names):
            if name not in db:
                continue
            value = db[name]
            if not isinstance(value, list) or len(value) < 9:
                continue
            if len(value) == 9:
                value.append({})
            if not isinstance(value[9], dict):
                value[9] = {}
            value[9]["position"] = index
            db[name] = value
        db.commit()


def move_in_order(names: Sequence[str], name: str, target_index: int) -> List[str]:
    """Новый порядок после переноса ``name`` на место ``target_index``."""
    order = list(names)
    if name not in order:
        return order
    order.remove(name)
    target_index = max(0, min(target_index, len(order)))
    order.insert(target_index, name)
    return order


# --------------------------------------------------------------------------- удаление (в корзину)

def delete_project(project: str) -> trash.TrashItem:
    path = project_dir(project)
    if not os.path.isdir(path):
        raise FileNotFoundError(path)
    return trash.move_to_trash(path, kind=trash.KIND_PROJECT, label=project)


def delete_iteration(project: str, iteration: str) -> trash.TrashItem:
    if normalize_name(iteration).casefold() == paths.PARAMS_NAME:
        raise InvalidName("Служебный файл params нельзя удалить как итерацию.")
    path = iteration_path(project, iteration)
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    return trash.move_to_trash(path, kind=trash.KIND_ITERATION, label=f"{project} / {iteration}")


def delete_recipe(project: str, iteration: str, name: str) -> trash.TrashItem:
    path = iteration_path(project, iteration)
    return trash.delete_key(path, name, kind=trash.KIND_RECIPE, label=f"{project} / {iteration} / {name}")


def restore(item: trash.TrashItem) -> trash.TrashItem:
    return trash.restore(item)


# --------------------------------------------------------------------------- сводка рецептуры для карточки

_NUMBER_RE = re.compile(r"^\s*[-+]?\d+(?:[.,]\d+)?\s*$")

STATUS_OK = "ok"
STATUS_BAD = "bad"
STATUS_NONE = "none"      # не измерено
STATUS_NEUTRAL = "neutral"  # измерено, оценки нет


def format_number(text) -> str:
    """Число для показа с десятичной запятой (U-13): «271.66» → «271,66». Текст — как есть."""
    if isinstance(text, Decimal):
        text = format(text.normalize(), "f")
    text = "" if text is None else str(text)
    if _NUMBER_RE.match(text):
        return text.strip().replace(".", ",")
    return text


def normalize_mass(value: Decimal) -> str:
    """Масса для показа: до двух знаков, без лишних нулей («61,98», «10»)."""
    value = Decimal(value).quantize(Decimal("0.01"))
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


@dataclass
class Property:
    name: str
    required: str
    value: str
    status: str


@dataclass
class RecipeSummary:
    project: str
    iteration: str
    name: str
    color: str = DEFAULT_COLOR
    components: List[Tuple[str, str]] = field(default_factory=list)
    total_mass: Decimal = Decimal(0)
    properties: List[Property] = field(default_factory=list)
    error: Optional[str] = None
    model: object = None

    def count(self, status: str) -> int:
        return sum(1 for p in self.properties if p.status == status)


def _status(value: str, status) -> str:
    if not str(value).strip():
        return STATUS_NONE
    try:
        status = int(status)
    except (TypeError, ValueError):
        status = 0
    return {1: STATUS_OK, -1: STATUS_BAD}.get(status, STATUS_NEUTRAL)


def summarize(model) -> RecipeSummary:
    """Сводка для карточки из загруженной ``ReceptureDataModel``."""
    summary = RecipeSummary(model.project, model.iteration, model.name, model=model)
    color = getattr(model, "recepture_color", None)
    summary.color = color if isinstance(color, str) and color.startswith("#") else DEFAULT_COLOR
    rows = list(model.component_list)
    if getattr(model, "flag_2k", False):
        rows += list(model.component_list_2)
    for row in rows:
        if isinstance(row, (list, tuple)) and len(row) >= 2 and str(row[0]).strip():
            summary.components.append((str(row[0]).strip(), format_number(row[1])))
            summary.total_mass += to_decimal(row[1])
    for row in model.experiment_list:
        name, required, value, status = (list(row) + ["", "", "", 0])[:4]
        if str(name).strip():
            summary.properties.append(Property(str(name), format_number(required), format_number(value),
                                               _status(value, status)))
    return summary


def load_summary(project: str, iteration: str, name: str,
                 model_factory: Optional[Callable] = None) -> RecipeSummary:
    """Загрузить рецептуру и собрать сводку; ошибка чтения не роняет экран, а попадает в ``error``."""
    if model_factory is None:
        from recipe_model import ReceptureDataModel as model_factory
    try:
        model = model_factory(project, iteration, name)
        model.load_data()
        return summarize(model)
    except Exception as error:  # noqa: BLE001 — одна повреждённая рецептура не должна ломать проект
        _log.warning("Не удалось прочитать рецептуру %s / %s / %s", project, iteration, name, exc_info=True)
        return RecipeSummary(project, iteration, name, error=str(error) or error.__class__.__name__)


# --------------------------------------------------------------------------- поиск

MIN_QUERY = 2


@dataclass(frozen=True)
class SearchHit:
    project: str
    iteration: str
    recipe: str
    matched: str  # что совпало: название рецептуры или компонента


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", str(text)).casefold().replace("ё", "е").strip()


def search(query: str, projects: Optional[Iterable[str]] = None,
           summary_loader: Callable[[str, str, str], RecipeSummary] = load_summary) -> List[SearchHit]:
    """Рецептуры, у которых название или компонент содержит ``query`` (без учёта регистра и «ё»).

    Короче :data:`MIN_QUERY` символов — пустой результат (C-28). Ошибка в одной рецептуре пропускается.
    Результат — кортежи (проект, итерация, рецептура), без склейки строк.
    """
    needle = _fold(query)
    if len(needle) < MIN_QUERY:
        return []
    hits: List[SearchHit] = []
    for project in (paths.list_projects() if projects is None else projects):
        for iteration in paths.list_iterations(project):
            try:
                names = list_recipes(project, iteration)
            except Exception:  # noqa: BLE001
                _log.warning("Поиск: не удалось прочитать %s / %s", project, iteration, exc_info=True)
                continue
            for name in names:
                if needle in _fold(name):
                    hits.append(SearchHit(project, iteration, name, name))
                    continue
                summary = summary_loader(project, iteration, name)
                if summary.error:
                    continue
                for component, _ in summary.components:
                    if needle in _fold(component):
                        hits.append(SearchHit(project, iteration, name, component))
                        break
    return hits
